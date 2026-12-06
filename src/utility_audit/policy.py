"""The policy: fiscal years, billing tolerances, spike thresholds, fit thresholds, energy
conversion factors and the rate review threshold.

Every default is an illustrative example. The fit thresholds follow the style of ASHRAE
Guideline 14 for monthly data; nothing here claims compliance with it or any standard.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path
from typing import Any

POLICY_TOML = """\
# utility-audit policy. Every number here is an ILLUSTRATIVE EXAMPLE. Findings are items to
# check with the utility, not proof of an overcharge. Not an energy audit, not engineering
# or legal advice.

[policy]
name = "Example utility bill audit policy"

[years]
# First month of the fiscal year, 1 to 12. A bill belongs to the fiscal year its period
# ends in, named by the calendar year the fiscal year ends in.
start_month = 7

[billing]
# A re-rated bill is off when billed and re-rated tariff charges differ by more than the
# larger of tolerance_cents and tolerance_bp (basis points, 100 = 1%) of the re-rated amount.
tolerance_cents = 100
tolerance_bp = 100
# A billing period shorter than min_days or longer than max_days is unusual (UA003).
min_days = 25
max_days = 35
# A gap is more than gap_days days between one bill's end and the next bill's start.
gap_days = 2
# This many estimated reads in a row or more is UA006.
estimated_streak = 3

[spikes]
# Usage more than usage_pct percent above the expectation is a usage spike (UA009).
usage_pct = 30
# Metered demand more than demand_pct percent above the highest of the previous 12 months
# is a demand spike (UA010).
demand_pct = 25

[weather]
# Base temperature for the degree days the report shows, in whole degrees Fahrenheit.
base_f = 65
# Change-point search: the base temperatures tried for heating and cooling degree days.
heating_bases_f = [50, 55, 60, 65]
cooling_bases_f = [60, 65, 70, 75]

[fit]
# The baseline is each account's first baseline_bills usable bills.
baseline_bills = 12
# A fit needs at least min_bills bills.
min_bills = 9
# A fit is trusted when CV(RMSE) is at most max_cv_rmse_pct percent. A model with weather
# terms is kept only when its R squared is at least min_r2_pct percent; otherwise the
# account gets the mean model (no weather term).
max_cv_rmse_pct = 20
min_r2_pct = 50

[eui]
# Site energy conversion factors, kBtu per unit, written as decimal strings.
kbtu_per_kwh = "3.412"
kbtu_per_therm = "100"

[savings]
# A rate schedule is a rate review candidate when re-rating the last review_bills bills on
# it costs at least rate_review_min_pct percent less than the current schedule.
review_bills = 12
rate_review_min_pct = 3
"""

SECTIONS = {"policy", "years", "billing", "spikes", "weather", "fit", "eui", "savings"}


class PolicyError(ValueError):
    """The policy file is missing, unreadable or has a bad value."""


@dataclass(frozen=True)
class Policy:
    name: str
    start_month: int
    tolerance_cents: int
    tolerance_bp: int
    min_days: int
    max_days: int
    gap_days: int
    estimated_streak: int
    usage_pct: int
    demand_pct: int
    base_f: int
    heating_bases: tuple[int, ...]
    cooling_bases: tuple[int, ...]
    baseline_bills: int
    min_bills: int
    max_cv_pct: int
    min_r2_pct: int
    kbtu_per_kwh: Fraction
    kbtu_per_therm: Fraction
    review_bills: int
    rate_review_min_pct: int


def _table(data: dict[str, Any], key: str) -> dict[str, Any]:
    v = data.get(key, {})
    if not isinstance(v, dict):
        raise PolicyError(f"[{key}] must be a table")
    return v


def _whole(v: Any, name: str, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise PolicyError(f"{name} must be a whole number, not {v!r}")
    if not lo <= v <= hi:
        raise PolicyError(f"{name} = {v} is outside {lo} to {hi}")
    return v


def _int(t: dict[str, Any], key: str, where: str, lo: int, hi: int, default: int) -> int:
    return _whole(t.get(key, default), f"{where}.{key}", lo, hi)


def _temps(t: dict[str, Any], key: str, where: str, default: list[int]) -> tuple[int, ...]:
    v = t.get(key, default)
    name = f"{where}.{key}"
    if not isinstance(v, list) or not v:
        raise PolicyError(f"{name} must be a non-empty list of whole degrees")
    out = tuple(_whole(x, name, -40, 120) for x in v)
    if list(out) != sorted(set(out)):
        raise PolicyError(f"{name} must be strictly increasing")
    return out


def _factor(t: dict[str, Any], key: str, where: str, default: str) -> Fraction:
    v = t.get(key, default)
    name = f"{where}.{key}"
    if not isinstance(v, str):
        raise PolicyError(f"{name} must be a decimal string such as \"3.412\"")
    try:
        d = Decimal(v)
    except InvalidOperation as e:
        raise PolicyError(f"{name} {v!r} is not a decimal number") from e
    if not d.is_finite() or d <= 0:
        raise PolicyError(f"{name} must be above zero")
    return Fraction(d)


def _known(t: dict[str, Any], where: str, keys: set[str]) -> None:
    extra = sorted(set(t) - keys)
    if extra:
        raise PolicyError(f"unknown key {where}.{extra[0]}")


def parse_policy(text: str) -> Policy:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise PolicyError(f"policy is not valid TOML: {e}") from e
    extra = sorted(set(data) - SECTIONS)
    if extra:
        raise PolicyError(f"unknown policy section {extra[0]!r}")
    p, yr, bi, sp, we, fi, eu, sa = (_table(data, k) for k in
                                     ("policy", "years", "billing", "spikes", "weather", "fit",
                                      "eui", "savings"))
    _known(p, "policy", {"name"})
    _known(yr, "years", {"start_month"})
    _known(bi, "billing", {"tolerance_cents", "tolerance_bp", "min_days", "max_days",
                           "gap_days", "estimated_streak"})
    _known(sp, "spikes", {"usage_pct", "demand_pct"})
    _known(we, "weather", {"base_f", "heating_bases_f", "cooling_bases_f"})
    _known(fi, "fit", {"baseline_bills", "min_bills", "max_cv_rmse_pct", "min_r2_pct"})
    _known(eu, "eui", {"kbtu_per_kwh", "kbtu_per_therm"})
    _known(sa, "savings", {"review_bills", "rate_review_min_pct"})
    name = p.get("name", "Unnamed policy")
    if not isinstance(name, str) or not name.strip():
        raise PolicyError("policy.name must be a non-empty string")
    min_days = _int(bi, "min_days", "billing", 1, 90, 25)
    max_days = _int(bi, "max_days", "billing", 1, 120, 35)
    if min_days > max_days:
        raise PolicyError("billing.min_days must not be above billing.max_days")
    baseline = _int(fi, "baseline_bills", "fit", 4, 60, 12)
    min_bills = _int(fi, "min_bills", "fit", 4, 60, 9)
    if min_bills > baseline:
        raise PolicyError("fit.min_bills must not be above fit.baseline_bills")
    return Policy(
        name=name.strip(),
        start_month=_int(yr, "start_month", "years", 1, 12, 7),
        tolerance_cents=_int(bi, "tolerance_cents", "billing", 0, 10 ** 9, 100),
        tolerance_bp=_int(bi, "tolerance_bp", "billing", 0, 10000, 100),
        min_days=min_days, max_days=max_days,
        gap_days=_int(bi, "gap_days", "billing", 0, 60, 2),
        estimated_streak=_int(bi, "estimated_streak", "billing", 2, 24, 3),
        usage_pct=_int(sp, "usage_pct", "spikes", 1, 1000, 30),
        demand_pct=_int(sp, "demand_pct", "spikes", 1, 1000, 25),
        base_f=_whole(we.get("base_f", 65), "weather.base_f", -40, 120),
        heating_bases=_temps(we, "heating_bases_f", "weather", [50, 55, 60, 65]),
        cooling_bases=_temps(we, "cooling_bases_f", "weather", [60, 65, 70, 75]),
        baseline_bills=baseline, min_bills=min_bills,
        max_cv_pct=_int(fi, "max_cv_rmse_pct", "fit", 1, 100, 20),
        min_r2_pct=_int(fi, "min_r2_pct", "fit", 0, 100, 50),
        kbtu_per_kwh=_factor(eu, "kbtu_per_kwh", "eui", "3.412"),
        kbtu_per_therm=_factor(eu, "kbtu_per_therm", "eui", "100"),
        review_bills=_int(sa, "review_bills", "savings", 1, 60, 12),
        rate_review_min_pct=_int(sa, "rate_review_min_pct", "savings", 0, 100, 3))


def default_policy() -> Policy:
    return parse_policy(POLICY_TOML)


def load_policy(path: str | Path | None) -> Policy:
    if path is None:
        return default_policy()
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise PolicyError(f"cannot read policy {path}: {e.strerror or e}") from e
    return parse_policy(text)
