"""The rating engine: block energy charges, demand with a ratchet, fixed charge and tax.

Energy rates are in millicents (thousandths of a cent) per unit so a rate such as 9.8 cents
per kWh is a whole number (9800). Each charge is rounded to whole cents, halves away from
zero. The version of a rate schedule that applies to a bill is the one in force on the last
day of its billing period.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from utility_audit.dates import month_index
from utility_audit.model import Tariff
from utility_audit.stats import round_half_up


@dataclass(frozen=True)
class Rated:
    energy: int
    demand: int
    fixed: int
    tax: int
    billed_kw: Fraction
    ratchet: bool

    @property
    def tariff_part(self) -> int:
        return self.energy + self.demand + self.fixed

    @property
    def with_tax(self) -> int:
        return self.tariff_part + self.tax


def version_on(versions: Sequence[Tariff], day: date) -> Tariff | None:
    """The latest version whose effective date is on or before day; versions are sorted."""
    found = None
    for v in versions:
        if v.effective <= day:
            found = v
    return found


def energy_mc(usage: int, limits: Sequence[int], rates_mc: Sequence[int]) -> int:
    """Millicents for usage across blocks: the first limits[0] units at rates_mc[0], the units
    up to limits[1] at rates_mc[1], and so on; everything above the last limit at the last
    rate. Works for declining blocks and inclining tiers alike."""
    total, below, left = 0, 0, max(usage, 0)
    for limit, rate in zip(limits, rates_mc, strict=False):
        take = min(left, limit - below)
        total += take * rate
        left -= take
        below = limit
    return total + left * rates_mc[-1]


def billed_demand(metered: int, prior: Sequence[int], v: Tariff) -> tuple[Fraction, bool]:
    """Billed kW: the metered demand or, with a ratchet, ratchet_pct percent of the highest
    metered demand of the earlier bills in the ratchet window, whichever is higher."""
    floor = Fraction(v.ratchet_pct * max(prior), 100) if prior and v.ratchet_pct else Fraction(0)
    return (floor, True) if floor > metered else (Fraction(metered), False)


def prior_demands(history: Sequence[tuple[date, int | None]], end: date, months: int
                  ) -> list[int]:
    """Metered demand of the bills whose period ended 1 to months calendar months before
    end. history holds (period end, metered kW) for the account's kept bills."""
    m = month_index(end)
    return [kw for e, kw in history if kw is not None and 1 <= m - month_index(e) <= months]


def rate(v: Tariff, usage: int, metered_kw: int | None, prior: Sequence[int],
         exempt: bool) -> Rated:
    energy = round_half_up(Fraction(energy_mc(usage, v.limits, v.rates_mc), 1000))
    if v.demand_rate:
        kw, ratchet = billed_demand(metered_kw or 0, prior, v)
        demand = round_half_up(kw * v.demand_rate)
    else:
        kw, ratchet, demand = Fraction(0), False, 0
    tax = 0 if exempt else round_half_up(Fraction((energy + demand + v.fixed) * v.tax_bp,
                                                  10000))
    return Rated(energy, demand, v.fixed, tax, kw, ratchet)
