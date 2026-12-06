"""Exact percentages, rounding, medians and money on integers and fractions."""

from __future__ import annotations

from fractions import Fraction


def pct(part: int | Fraction, whole: int | Fraction) -> Fraction:
    return Fraction(100) * part / whole if whole else Fraction(0)


def show(f: Fraction | int, places: int = 2) -> str:
    """Round half away from zero to places decimals, exactly, and drop trailing zeros."""
    f = Fraction(f)
    scale = 10 ** places
    n = abs(f) * scale
    q = int(n) + (1 if n - int(n) >= Fraction(1, 2) else 0)
    sign = "-" if f < 0 and q else ""
    whole, frac = divmod(q, scale)
    tail = f".{frac:0{places}d}".rstrip("0") if frac else ""
    return f"{sign}{whole}{tail}"


def money(cents: int | Fraction) -> str:
    """Dollars with thousands separators; cents only when there are any. Fractions of a cent
    round half away from zero."""
    c = Fraction(cents)
    n = int(abs(c)) + (1 if abs(c) - int(abs(c)) >= Fraction(1, 2) else 0)
    sign = "-" if c < 0 and n else ""
    dollars, rest = divmod(n, 100)
    return f"{sign}${dollars:,}" + (f".{rest:02d}" if rest else "")


def median(values: list[int]) -> Fraction:
    if not values:
        return Fraction(0)
    s = sorted(values)
    mid = len(s) // 2
    return Fraction(s[mid]) if len(s) % 2 else Fraction(s[mid - 1] + s[mid], 2)
