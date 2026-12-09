"""Two-step sign-in with an authenticator app (TOTP, RFC 6238) and recovery codes (ADR 0020).

Blueprint 22: "MFA option for organisation owners/admins and internal staff". The TOTP maths is
the standard RFC 6238 algorithm (HMAC-SHA1, 6 digits, 30-second steps, one step of clock
drift either side) and is tested against the RFC's published test vectors. Secrets are stored
encrypted (Fernet, key derived from SECRET_KEY with HKDF); recovery codes are stored hashed.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from urllib.parse import quote, urlencode

import segno
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

STEP_SECONDS = 30
DIGITS = 6
DRIFT_STEPS = 1
RECOVERY_CODE_COUNT = 10
CHALLENGE_SECONDS = 300
ISSUER = "Azra SolarOps"
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i


# ---- RFC 6238 -------------------------------------------------------------------------------


def new_secret() -> str:
    """A random 160-bit secret in base32 (the format authenticator apps expect)."""
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret_b32: str) -> bytes:
    padded = secret_b32.upper() + "=" * (-len(secret_b32) % 8)
    return base64.b32decode(padded)


def hotp(key: bytes, counter: int, digits: int = DIGITS) -> str:
    """RFC 4226 HOTP value for ``counter``."""
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    code = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(code % 10**digits).zfill(digits)


def time_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP_SECONDS)


def matching_step(secret_b32: str, code: str, now: float | None = None) -> int | None:
    """The time step that ``code`` belongs to (within the allowed drift), else None."""
    cleaned = code.replace(" ", "").strip()
    if len(cleaned) != DIGITS or not cleaned.isdigit():
        return None
    key = _key(secret_b32)
    current = time_step(now)
    for step in range(current - DRIFT_STEPS, current + DRIFT_STEPS + 1):
        if hmac.compare_digest(hotp(key, step), cleaned):
            return step
    return None


def otpauth_uri(secret_b32: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}")
    query = urlencode(
        {"secret": secret_b32, "issuer": ISSUER, "digits": DIGITS, "period": STEP_SECONDS}
    )
    return f"otpauth://totp/{label}?{query}"


def qr_data_uri(text: str) -> str:
    """The text as a QR code, an SVG data URI that an <img> can show (no inline script)."""
    # svg_inline() leaves out the SVG namespace, which a browser needs to show the file as an image.
    uri: str = segno.make(text, error="m").svg_data_uri(scale=4, border=2)
    return uri


# ---- Encryption of the stored secret --------------------------------------------------------


def _fernet(secret_key: str) -> Fernet:
    derived = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=b"azra-solarops mfa secret v1"
    ).derive(secret_key.encode())
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt_secret(secret_key: str, secret_b32: str) -> str:
    return _fernet(secret_key).encrypt(secret_b32.encode()).decode()


def decrypt_secret(secret_key: str, token: str) -> str | None:
    try:
        return _fernet(secret_key).decrypt(token.encode()).decode()
    except InvalidToken:
        return None


# ---- Recovery codes -------------------------------------------------------------------------


def new_recovery_codes() -> list[str]:
    def one() -> str:
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        return f"{raw[:5]}-{raw[5:]}"

    return [one() for _ in range(RECOVERY_CODE_COUNT)]


def normalise_recovery_code(code: str) -> str:
    return code.strip().lower().replace(" ", "").replace("-", "")


def hash_recovery_code(code: str) -> str:
    # 50 random bits from a 31-letter alphabet per code, single use, rate-limited attempts:
    # a fast hash is enough and keeps verification constant-time friendly.
    return hashlib.sha256(normalise_recovery_code(code).encode()).hexdigest()


# ---- Sign-in challenge ----------------------------------------------------------------------


def _sign(secret_key: str, payload: str) -> str:
    return hmac.new(secret_key.encode(), payload.encode(), hashlib.sha256).hexdigest()


def issue_challenge(secret_key: str, user_id: uuid.UUID, now: float | None = None) -> str:
    """A short-lived token proving the password was right; the code completes sign-in."""
    expires = int((time.time() if now is None else now) + CHALLENGE_SECONDS)
    payload = f"mfa1.{user_id}.{expires}.{secrets.token_hex(8)}"
    return f"{payload}.{_sign(secret_key, payload)}"


def read_challenge(secret_key: str, token: str, now: float | None = None) -> uuid.UUID | None:
    payload, _, signature = token.rpartition(".")
    if not payload or not hmac.compare_digest(_sign(secret_key, payload), signature):
        return None
    parts = payload.split(".")
    if len(parts) != 4 or parts[0] != "mfa1":
        return None
    try:
        user_id, expires = uuid.UUID(parts[1]), int(parts[2])
    except ValueError:
        return None
    if (time.time() if now is None else now) > expires:
        return None
    return user_id
