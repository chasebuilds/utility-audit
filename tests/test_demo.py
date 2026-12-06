"""The generator: deterministic, plants each rule exactly on several seeds, and looks like a
believable multi-site utility history."""

import re
from collections import Counter
from datetime import date, timedelta
from functools import cache

import pytest
from demo_data import ACCOUNTS, AN, BILLS, COUNTS, DS, INPUTS, POLICY, SITES, TARIFFS, WEATHER, T

from utility_audit.analysis import analyze
from utility_audit.demo import MONTHS, PLANTED, SEED, demo_inputs
from utility_audit.loader import load_text
from utility_audit.model import COLUMNS
from utility_audit.rules import RULES

SEEDS = [7, 11, 2026, 99991]


@cache
def seeded(seed):
    d = load_text(demo_inputs(seed))
    return d, analyze(d, POLICY)


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_fires_exactly_its_planted_count(rid):
    assert COUNTS[rid] == PLANTED[rid] > 0


def test_nothing_else_fires():
    assert set(COUNTS) == set(PLANTED) == set(RULES)
    assert sum(COUNTS.values()) == len(AN.findings) == sum(PLANTED.values()) == 36


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("rid", list(RULES))
def test_other_seeds_plant_each_rule_exactly(seed, rid):
    d, an = seeded(seed)
    assert d.problems == []
    assert sum(1 for f in an.findings if f.rule == rid) == PLANTED[rid]


@pytest.mark.parametrize("seed", SEEDS)
def test_other_seeds_differ_and_stay_clean(seed):
    d, an = seeded(seed)
    assert len(an.findings) == sum(PLANTED.values())
    if seed != SEED:
        assert demo_inputs(seed)["bills"] != INPUTS["bills"]
    assert an.totals["trusted"] == an.totals["fits"] == 23


def test_no_input_problems():
    assert DS.problems == [] and T["problems"] == 0


def test_generator_is_deterministic():
    assert demo_inputs(SEED) == INPUTS


@pytest.mark.parametrize("key", list(COLUMNS))
def test_headers(key):
    assert INPUTS[key].splitlines()[0] == ",".join(COLUMNS[key])


def test_size_of_the_demo():
    assert len(SITES) == 8 and len(ACCOUNTS) == 23
    assert 780 <= len(BILLS) <= 840
    assert sum(len(v.encode("utf-8")) for v in INPUTS.values()) < 200_000


def test_three_commodities_and_three_utilities():
    assert Counter(a["commodity"] for a in ACCOUNTS) == {"electric": 8, "gas": 8, "water": 7}
    assert {a["utility"] for a in ACCOUNTS} == {"Example Electric Co-op",
                                                "Example Gas Utility",
                                                "Example Water District"}


def test_thirty_six_months_per_account():
    per = Counter(b["account"] for b in BILLS)
    closed = {a["account"] for a in ACCOUNTS if a["closed_on"]}
    for a in ACCOUNTS:
        n = per[a["account"]]
        assert (n < MONTHS) if a["account"] in closed else MONTHS - 2 <= n <= MONTHS + 2


def test_three_fiscal_years():
    assert T["fiscal_years"] == ["FY2024", "FY2025", "FY2026"]


def test_weather_covers_every_bill_day():
    days = {r["date"] for r in WEATHER}
    for b in BILLS:
        s, e = date.fromisoformat(b["period_start"]), date.fromisoformat(b["period_end"])
        assert str(s) in days and str(e) in days
    assert len(days) == len(WEATHER)


def _month_mean(month):
    ts = [int(r["temp_f"]) for r in WEATHER if r["date"][5:7] == f"{month:02d}"]
    return sum(ts) / len(ts)


def test_a_heating_and_a_cooling_season():
    assert _month_mean(1) < 40 and _month_mean(7) > 72
    assert min(int(r["temp_f"]) for r in WEATHER) < 25
    assert max(int(r["temp_f"]) for r in WEATHER) > 85


def test_weather_is_day_to_day_noisy_but_bounded():
    ts = [int(r["temp_f"]) for r in WEATHER]
    jumps = [abs(a - b) for a, b in zip(ts, ts[1:], strict=False)]
    assert max(jumps) <= 20 and sum(1 for j in jumps if j) > len(jumps) // 2


def test_a_few_tariff_changes():
    per = Counter(t["rate_schedule"] for t in TARIFFS)
    assert set(per) == {"ELEC-A", "ELEC-B", "GAS-A", "GAS-B", "WATER-A"}
    assert all(2 <= n <= 3 for n in per.values())


def test_believable_dollars():
    yearly = T["billed_cents"] / 3 / 100
    assert 400_000 < yearly < 1_000_000
    assert T["by_commodity"]["electric"] > T["by_commodity"]["gas"] > T["by_commodity"]["water"]


def test_believable_eui():
    last = {e["site"]: e["eui"] for e in AN.eui if e["fy"] == 2025}
    assert 20 < last["S02"] < 45 and 300 < last["S06"] < 500 and 80 < last["S04"] < 150


def test_one_exempt_site_and_one_closed_account():
    assert {a["site"] for a in ACCOUNTS if a["tax_exempt"] == "yes"} == {"S05"}
    assert [a["account"] for a in ACCOUNTS if a["closed_on"]] == ["A0702"]


def test_demand_meters_carry_multipliers():
    for a in ACCOUNTS:
        big = a["rate_schedule"] == "ELEC-B"
        assert (int(a["multiplier"]) > 1) is big


@pytest.mark.parametrize("col,pattern,rows", [
    ("site", r"S0[1-8]", SITES), ("account", r"A0[1-8]0[1-3]", ACCOUNTS),
    ("meter", r"M\d{5}", ACCOUNTS), ("bill_id", r"B\d{6}", BILLS),
    ("account", r"A0[1-8]0[1-3]", BILLS), ("usage", r"\d+", BILLS),
    ("total_cents", r"-?\d+", BILLS), ("read_type", r"actual|estimated", BILLS),
    ("date", r"\d{4}-\d{2}-\d{2}", WEATHER), ("temp_f", r"-?\d+", WEATHER)])
def test_id_and_value_formats(col, pattern, rows):
    assert all(re.fullmatch(pattern, r[col]) for r in rows), col


def test_bills_sorted_by_start():
    keys = [(b["period_start"], b["account"], b["bill_id"]) for b in BILLS]
    assert keys == sorted(keys)


def test_some_natural_estimated_reads_and_credits():
    est = sum(1 for b in BILLS if b["read_type"] == "estimated")
    assert 7 + 3 <= est <= 60
    assert any(int(b["credit_cents"]) for b in BILLS)


def test_planted_findings_sit_on_distinct_bills():
    ids = [f.bill_id for f in AN.findings]
    assert len(ids) == len(set(ids))


def test_periods_are_whole_calendar_months_apart():
    for a in ACCOUNTS:
        ends = sorted({date.fromisoformat(b["period_end"]) for b in BILLS
                       if b["account"] == a["account"]})
        assert all(timedelta(20) < y - x < timedelta(70) for x, y in zip(ends, ends[1:],
                                                                          strict=False))


def test_planted_constants_cover_every_rule():
    assert set(PLANTED) == set(RULES)
