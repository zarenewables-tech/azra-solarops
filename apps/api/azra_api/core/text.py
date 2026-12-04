"""Small text helpers."""

from __future__ import annotations


def escape_like(value: str) -> str:
    """Escape LIKE/ILIKE wildcards so user search text matches literally (use escape='\\')."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
