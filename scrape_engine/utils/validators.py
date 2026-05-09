"""Data cleaning and validation helpers."""

from __future__ import annotations

import re


def clean_phone(raw: str | None) -> str | None:
    """Normalize a US phone number to (XXX) XXX-XXXX format."""
    if not raw:
        return None
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits.startswith("1"):
        digits = digits[1:]
    if len(digits) != 10:
        return raw.strip() if raw.strip() else None
    return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"


def clean_zip(raw: str | None) -> str | None:
    """Extract 5 or 9-digit zip code."""
    if not raw:
        return None
    match = re.search(r"\b(\d{5}(?:-\d{4})?)\b", raw)
    return match.group(1) if match else raw.strip() or None


def clean_url(raw: str | None) -> str | None:
    """Ensure URL has a scheme."""
    if not raw:
        return None
    raw = raw.strip()
    if not raw:
        return None
    if not raw.startswith(("http://", "https://")):
        raw = "https://" + raw
    return raw


def is_valid_email(email: str) -> bool:
    """Basic email validation."""
    return bool(re.match(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$", email))


def clean_state(raw: str | None) -> str | None:
    """Normalize US state to 2-letter abbreviation."""
    if not raw:
        return None
    raw = raw.strip().upper()
    if len(raw) == 2:
        return raw
    states = {
        "ILLINOIS": "IL", "INDIANA": "IN", "IOWA": "IA", "MICHIGAN": "MI",
        "MINNESOTA": "MN", "MISSOURI": "MO", "OHIO": "OH", "WISCONSIN": "WI",
    }
    return states.get(raw, raw)
