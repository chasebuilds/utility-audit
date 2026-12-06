"""Degree days from daily mean temperatures: per billing period and for a normal year.

Heating degree days for one day are max(0, base - mean temperature) and cooling degree days
max(0, mean temperature - base), in whole degrees Fahrenheit, so every sum is an integer.
"""

from __future__ import annotations

from datetime import date, timedelta
from fractions import Fraction

DAYS_IN_MONTH = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def hdd(temp: int, base: int) -> int:
    return max(0, base - temp)


def cdd(temp: int, base: int) -> int:
    return max(0, temp - base)


def period_days(start: date, end: date) -> list[date]:
    return [start + timedelta(i) for i in range((end - start).days + 1)]


def period_temps(weather: dict[date, int], start: date, end: date) -> list[int] | None:
    """Daily temperatures for every day of the period, or None if any day is missing."""
    out = []
    for d in period_days(start, end):
        t = weather.get(d)
        if t is None:
            return None
        out.append(t)
    return out


def degree_days(temps: list[int], base: int, heating: bool) -> int:
    return sum(hdd(t, base) if heating else cdd(t, base) for t in temps)


def normal_month_dd(weather: dict[date, int], base: int, heating: bool
                    ) -> dict[int, Fraction]:
    """Average degree days per day for each calendar month over every day in the file: the
    'normal year' used for normalized annual use."""
    tot: dict[int, int] = {}
    cnt: dict[int, int] = {}
    for d, t in weather.items():
        tot[d.month] = tot.get(d.month, 0) + (hdd(t, base) if heating else cdd(t, base))
        cnt[d.month] = cnt.get(d.month, 0) + 1
    return {m: Fraction(tot[m], cnt[m]) for m in sorted(cnt)}
