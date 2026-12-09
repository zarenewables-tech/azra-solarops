"""Malware scanning of uploads with ClamAV's clamd daemon (ADR 0021, security review F-1).

The client speaks clamd's documented INSTREAM command over TCP: ``zINSTREAM\\0``, then chunks
each prefixed with a 4-byte big-endian length, then a zero-length chunk. clamd answers
``stream: OK``, ``stream: <signature> FOUND`` or ``... ERROR``.

Scanning fails closed: if the scanner is switched on but cannot give an answer, the upload is
refused rather than stored unscanned.
"""

from __future__ import annotations

import socket
import struct
from dataclasses import dataclass
from typing import BinaryIO, Literal

CHUNK = 64 * 1024


class ScannerUnavailableError(Exception):
    """clamd could not be reached or did not give a usable answer."""


@dataclass(frozen=True)
class ScanResult:
    verdict: Literal["clean", "infected"]
    signature: str | None = None


def _read_reply(sock: socket.socket) -> str:
    data = b""
    while not data.endswith(b"\0"):
        part = sock.recv(4096)
        if not part:
            break
        data += part
        if len(data) > 4096:
            break
    return data.rstrip(b"\0").decode("utf-8", "replace").strip()


def parse_reply(reply: str) -> ScanResult:
    """Turn clamd's answer into a verdict; anything unexpected is "unavailable", never clean."""
    if reply == "stream: OK":
        return ScanResult("clean")
    if reply.startswith("stream: ") and reply.endswith(" FOUND"):
        signature = reply[len("stream: ") : -len(" FOUND")].strip()
        return ScanResult("infected", signature or "unknown")
    # Includes "INSTREAM size limit exceeded. ERROR" and empty replies.
    raise ScannerUnavailableError(reply[:200] or "empty reply")


def scan(source: BinaryIO, host: str, port: int, timeout_seconds: float) -> ScanResult:
    """Stream the file to clamd and return its verdict. Leaves ``source`` rewound."""
    source.seek(0)
    try:
        with socket.create_connection((host, port), timeout=timeout_seconds) as sock:
            sock.sendall(b"zINSTREAM\0")
            while chunk := source.read(CHUNK):
                sock.sendall(struct.pack(">I", len(chunk)) + chunk)
            sock.sendall(struct.pack(">I", 0))
            reply = _read_reply(sock)
    except OSError as exc:
        raise ScannerUnavailableError(type(exc).__name__) from exc
    finally:
        source.seek(0)
    return parse_reply(reply)


def ping(host: str, port: int, timeout_seconds: float) -> None:
    """Raise unless clamd answers PONG (used by the readiness check)."""
    try:
        with socket.create_connection((host, port), timeout=timeout_seconds) as sock:
            sock.sendall(b"zPING\0")
            reply = _read_reply(sock)
    except OSError as exc:
        raise ScannerUnavailableError(type(exc).__name__) from exc
    if reply != "PONG":
        raise ScannerUnavailableError(reply[:200] or "empty reply")
