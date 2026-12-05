"""ICD-10 code helpers: normalize, shape check, prefix match."""

from __future__ import annotations

import re

# ICD-10-CM shape: a letter (not U), two digits, then up to four more letters or digits.
SHAPE = re.compile(r"^[A-TV-Z][0-9][0-9A-Z][0-9A-Z]{0,4}$")


def normalize_dx(raw: str) -> str:
    """Upper-case, drop dots and spaces: ' i21.09 ' -> 'I2109'."""
    return re.sub(r"[\s.]", "", raw or "").upper()


def is_valid_shape(code: str) -> bool:
    """True if a normalized code has the shape of an ICD-10-CM code (not that it exists)."""
    return bool(SHAPE.match(code))


def matches_any(code: str, prefixes: tuple[str, ...] | list[str]) -> bool:
    return bool(code) and any(code.startswith(p) for p in prefixes if p)


def first_match(code: str, mapping: dict[str, tuple[str, ...]]) -> str | None:
    """Name of the first group (in mapping order) with a prefix that matches the code."""
    for name, prefixes in mapping.items():
        if matches_any(code, prefixes):
            return name
    return None
