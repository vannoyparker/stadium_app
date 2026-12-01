"""Checking typed numbers. Wrong values get a message and are never silently changed."""

import re

_NUMBER = re.compile(r"^[+-]?(\d+(\.\d*)?|\.\d+)$")


def _fmt(v):
    if float(v).is_integer():
        return f"{int(v):,}"
    return f"{v:,}"


def parse_number(text, lo, hi, whole=False, unit=""):
    """Return (value, None) if text is a valid number in [lo, hi], else (None, message).

    Rejects: blank, anything not plain digits (so "1,000" and "3ft" are rejected),
    a decimal where a whole number is required, and anything outside the range.
    """
    s = (text or "").strip()
    unit_txt = f" {unit}" if unit else ""
    if not s:
        return None, "Enter a number."
    if not _NUMBER.match(s):
        return None, "Not a number. Use digits only (no commas, units, or letters)."
    value = float(s)
    if whole and not value.is_integer():
        return None, "Must be a whole number."
    if value < lo or value > hi:
        return None, f"Must be between {_fmt(lo)} and {_fmt(hi)}{unit_txt}."
    return (int(value) if whole else value), None


def parse_text(text, max_len=30, allow_blank=True):
    s = (text or "").strip()
    if not s and not allow_blank:
        return None, "Enter a name."
    if len(s) > max_len:
        return None, f"Keep it to {max_len} characters or fewer."
    return s, None
