"""Organisation logo: validated, re-encoded and size-limited before it is stored (Sprint 8).

The logo is tenant branding. It is drawn in the consultancy box of generated title blocks. Only
PNG and JPEG are accepted; the image is decoded and re-encoded as PNG so nothing but pixels is
kept (no metadata, no embedded payloads), and it is scaled down to at most 800 px.
"""

from __future__ import annotations

import io

from fastapi import HTTPException, status
from PIL import Image, UnidentifiedImageError

MAX_SIDE = 800
MAX_SOURCE_PIXELS = 40_000_000


def normalise_logo(data: bytes) -> bytes:
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.format not in ("PNG", "JPEG"):
                raise HTTPException(
                    status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "The logo must be a PNG or JPEG image."
                )
            if probe.width * probe.height > MAX_SOURCE_PIXELS:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    "The logo image is too large. Use an image under 40 megapixels.",
                )
            probe.load()
            image = probe.convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "The logo must be a PNG or JPEG image."
        ) from exc
    image.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()
