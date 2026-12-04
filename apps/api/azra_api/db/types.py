"""Shared column types."""

from __future__ import annotations

from enum import StrEnum

from sqlalchemy import Enum


def string_enum(enum_cls: type[StrEnum], name: str, length: int = 40) -> Enum:
    """A VARCHAR + CHECK constraint enum. Adding a value is a migration, not a type rebuild."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=length,
        values_callable=lambda members: [m.value for m in members],
    )
