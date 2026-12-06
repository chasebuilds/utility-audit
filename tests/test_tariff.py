"""The rating engine by hand: blocks, rounding, demand, ratchet, tax and version choice."""

from datetime import date
from fractions import Fraction

import pytest

from utility_audit.model import Tariff
from utility_audit.tariff import (
    billed_demand,
    energy_mc,
    prior_demands,
    rate,
    version_on,
)


def v(fixed=1000, limits=(100,), rates=(10000, 8000), demand=0, rpct=0, rmonths=0, tax=0,
      eff=date(2024, 1, 1)):
    return Tariff(1, "T", "electric", "Example", eff, fixed, limits, rates, demand, rpct,
                  rmonths, tax)


@pytest.mark.parametrize("usage,mc", [(0, 0), (1, 10000), (100, 1000000), (101, 1008000),
                                      (250, 1000000 + 150 * 8000)])
def test_declining_block(usage, mc):
    assert energy_mc(usage, (100,), (10000, 8000)) == mc


@pytest.mark.parametrize("usage,mc", [(5, 5 * 500), (10, 10 * 500), (11, 10 * 500 + 600),
                                      (50, 10 * 500 + 40 * 600),
                                      (60, 10 * 500 + 40 * 600 + 10 * 700)])
def test_inclining_tiers(usage, mc):
    assert energy_mc(usage, (10, 50), (500, 600, 700)) == mc


def test_flat_rate_without_limits():
    assert energy_mc(1234, (), (9000,)) == 1234 * 9000


def test_negative_usage_counts_as_zero():
    assert energy_mc(-5, (10,), (1, 2)) == 0


@pytest.mark.parametrize("usage,cents", [(1, 10), (5, 50), (3, 30)])
def test_energy_rounds_to_cents(usage, cents):
    assert rate(v(limits=(), rates=(10000,)), usage, None, [], False).energy == cents


@pytest.mark.parametrize("rate_mc,usage,cents", [(1500, 1, 2), (1499, 1, 1), (500, 1, 1),
                                                 (499, 1, 0)])
def test_half_cent_rounds_up(rate_mc, usage, cents):
    assert rate(v(limits=(), rates=(rate_mc,)), usage, None, [], False).energy == cents


def test_no_demand_charge_without_a_demand_rate():
    r = rate(v(), 100, 50, [80], False)
    assert r.demand == 0 and r.billed_kw == 0 and not r.ratchet


def test_demand_charge_on_metered_kw():
    r = rate(v(demand=1200), 100, 50, [], False)
    assert r.demand == 60000 and r.billed_kw == 50 and not r.ratchet


def test_ratchet_floor_applies():
    r = rate(v(demand=1000, rpct=80, rmonths=11), 100, 50, [100, 90], False)
    assert r.billed_kw == 80 and r.ratchet and r.demand == 80000


def test_ratchet_below_metered_is_ignored():
    r = rate(v(demand=1000, rpct=80, rmonths=11), 100, 90, [100], False)
    assert r.billed_kw == 90 and not r.ratchet


def test_fractional_ratchet_kw():
    kw, used = billed_demand(10, [33], v(demand=1, rpct=50, rmonths=11))
    assert kw == Fraction(33, 2) and used


def test_missing_metered_demand_is_zero():
    assert rate(v(demand=1000), 100, None, [], False).demand == 0


def test_tax_on_tariff_charges():
    r = rate(v(fixed=1000, limits=(), rates=(10000,), tax=600), 100, None, [], False)
    assert r.energy == 1000 and r.tax == 120 and r.with_tax == 2120


def test_exempt_has_no_tax():
    r = rate(v(tax=600), 100, None, [], True)
    assert r.tax == 0


@pytest.mark.parametrize("day,eff", [(date(2023, 12, 31), None), (date(2024, 1, 1), 1),
                                     (date(2024, 6, 30), 1), (date(2024, 7, 1), 7),
                                     (date(2030, 1, 1), 7)])
def test_version_on(day, eff):
    vs = [v(eff=date(2024, 1, 1)), v(eff=date(2024, 7, 1))]
    got = version_on(vs, day)
    assert (got.effective.month if got else None) == eff


def test_prior_demands_window():
    hist = [(date(2024, m, 15), m * 10) for m in range(1, 13)] + [(date(2024, 12, 20), None)]
    assert prior_demands(hist, date(2025, 1, 10), 11) == [m * 10 for m in range(2, 13)]
    assert prior_demands(hist, date(2024, 6, 1), 2) == [40, 50]
    assert prior_demands(hist, date(2024, 1, 31), 11) == []


def test_rated_parts():
    r = rate(v(fixed=500, demand=100), 50, 3, [], False)
    assert r.tariff_part == r.energy + r.demand + r.fixed == 500 + 300 + 500
