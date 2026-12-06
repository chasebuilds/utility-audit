"""Exact rounding, percentages, money and square roots on integers and fractions."""

from __future__ import annotations

from fractions import Fraction
from math import isqrt


def round_half_up(f: Fraction | int) -> int:
    """Round to the nearest integer, halves away from zero."""
    f = Fraction(f)
    n = abs(f)
    q = int(n) + (1 if n - int(n) >= Fraction(1, 2) else 0)
    return -q if f < 0 else q


def pct(part: int | Fraction, whole: int | Fraction) -> Fraction:
    return Fraction(100) * part / whole if whole else Fraction(0)


def show(f: Fraction | int, places: int = 2) -> str:
    """Round half away from zero to places decimals, exactly, and drop trailing zeros."""
    f = Fraction(f)
    scale = 10 ** places
    q = round_half_up(abs(f) * scale)
    sign = "-" if f < 0 and q else ""
    whole, frac = divmod(q, scale)
    tail = f".{frac:0{places}d}".rstrip("0") if frac else ""
    return f"{sign}{whole:,}{tail}"


def money(cents: int | Fraction) -> str:
    """Dollars with thousands separators; cents only when there are any."""
    n = round_half_up(cents)
    sign = "-" if n < 0 else ""
    dollars, rest = divmod(abs(n), 100)
    return f"{sign}${dollars:,}" + (f".{rest:02d}" if rest else "")


def sqrt_fraction(f: Fraction, places: int = 4) -> Fraction:
    """The square root of a non-negative fraction, truncated to places decimals, with integer
    arithmetic only (math.isqrt), so it is the same on every platform."""
    if f < 0:
        raise ValueError("square root of a negative number")
    scale = 10 ** places
    return Fraction(isqrt(f.numerator * scale * scale // f.denominator), scale)
