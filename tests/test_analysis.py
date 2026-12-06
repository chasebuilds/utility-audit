"""The rollups on small worlds: savings items, rate review, ratchet carry, energy use
intensity, cost per unit, normalized use and the story facts."""

from fractions import Fraction

from helpers import (
    ACCOUNTS,
    TARIFFS,
    WEATHER,
    account,
    bills,
    charge,
    clean,
    run,
    site,
    tariff,
    total,
    with_policy,
)

from utility_audit.analysis import ratchet_carry
from utility_audit.reports import story_lines


def three():
    return clean() + clean("A2", "gas", "GAS") + clean("A3", "water", "WATER")


def test_empty_bills():
    an = run([])
    assert an.findings == [] and an.savings == [] and story_lines(an) == []
    assert an.fys == [] and an.totals["bills"] == 0


def test_fiscal_years_from_period_end():
    an = run(clean())
    assert an.fys == [2024, 2025]
    assert sum(1 for br in an.bills if br.fy == 2024) == 12


def test_eui_counts_electric_and_gas_not_water():
    an = run(three())
    e = next(x for x in an.eui if x["fy"] == 2024)
    kwh = sum(br.bill.usage for br in an.bills if br.fy == 2024
              and br.account.commodity == "electric")
    therm = sum(br.bill.usage for br in an.bills if br.fy == 2024
                and br.account.commodity == "gas")
    assert e["kbtu"] == kwh * Fraction(3412, 1000) + therm * 100
    assert e["eui"] == e["kbtu"] / 10000


def test_eui_factor_from_policy():
    an = run(clean(), policy=with_policy(kbtu_per_kwh=Fraction(3)))
    e = an.eui[0]
    assert e["kbtu"] == 3 * sum(br.bill.usage for br in an.bills if br.fy == 2024)


def test_unit_cost_per_commodity():
    an = run(three())
    u = next(x for x in an.unit_costs if x["commodity"] == "water" and x["fy"] == 2024)
    brs = [br for br in an.bills if br.fy == 2024 and br.account.commodity == "water"]
    assert u["usage"] == sum(br.bill.usage for br in brs)
    assert u["per_unit"] == Fraction(u["cents"], u["usage"])


def test_unit_cost_none_without_usage():
    an = run(clean())
    u = next(x for x in an.unit_costs if x["commodity"] == "gas")
    assert u["usage"] == 0 and u["per_unit"] is None


def test_costs_per_site_and_commodity():
    an = run(three())
    c = next(x for x in an.costs if x["fy"] == 2025)
    assert c["total"] == c["electric"] + c["gas"] + c["water"] > 0


def test_refund_items_from_findings():
    rows = clean()
    rows[3]["total_cents"] = int(rows[3]["total_cents"]) + 700
    rows[5]["late_fee_cents"] = 300
    total(rows[5])
    an = run(rows)
    cats = {(r["category"], r["rule"], r["cents"]) for r in an.savings if r["rule"]}
    assert cats == {("refund", "UA002", 700), ("avoidable", "UA007", 300)}


def test_undercharge_is_not_a_savings_item():
    rows = clean()
    rows[3]["energy_cents"] = int(rows[3]["energy_cents"]) - 5000
    total(rows[3])
    assert [r for r in run(rows).savings if r["rule"]] == []


def test_rate_review_finds_a_cheaper_schedule():
    cheap = tariff("GAS-B", "gas", fixed=1000, limits="100", rates="50000;40000", demand=0,
                   rpct=0, rmonths=0, tax=400)
    an = run(clean("A2", "gas", "GAS"), tariffs=[*TARIFFS, cheap])
    items = [r for r in an.savings if r["item"] == "Move to GAS-B?"]
    assert len(items) == 1 and items[0]["category"] == "rate review"
    assert "if the account is eligible" in items[0]["reason"]


def test_rate_review_ignores_dearer_or_other_commodity_schedules():
    dear = tariff("GAS-B", "gas", fixed=99999, demand=0, rpct=0, rmonths=0)
    an = run(clean("A2", "gas", "GAS"), tariffs=[*TARIFFS, dear])
    assert not [r for r in an.savings if r["item"].startswith("Move to")]


def test_rate_review_threshold():
    near = tariff("GAS-B", "gas", fixed=1490, limits="100", rates="100000;90000", demand=0,
                  rpct=0, rmonths=0, tax=400)
    an = run(clean("A2", "gas", "GAS"), tariffs=[*TARIFFS, near])
    assert not [r for r in an.savings if r["item"].startswith("Move to")]
    an = run(clean("A2", "gas", "GAS"), tariffs=[*TARIFFS, near],
             policy=with_policy(rate_review_min_pct=0))
    assert [r for r in an.savings if r["item"] == "Move to GAS-B?"]


def test_rate_review_skips_demand_schedules_without_demand_reads():
    flat = tariff("ELEC-F", rates="1;1", demand=0, rpct=0, rmonths=0)
    accts = [account(sched="ELEC-F"), *ACCOUNTS[1:]]
    rows = bills()
    for r in rows:
        r["demand_kw"] = ""
    charge(rows, "ELEC-F", tariffs=[*TARIFFS, flat])
    an = run(rows, accounts=accts, tariffs=[*TARIFFS, flat])
    assert not [r for r in an.savings if r["item"] == "Move to ELEC?"]


def test_rate_review_needs_enough_bills():
    cheap = tariff("GAS-B", "gas", fixed=1, rates="1;1", demand=0, rpct=0, rmonths=0)
    an = run(clean("A2", "gas", "GAS", n=11), tariffs=[*TARIFFS, cheap])
    assert not [r for r in an.savings if r["item"].startswith("Move to")]


def test_ratchet_charges_item():
    rows = bills()
    rows[18]["demand_kw"] = 500
    charge(rows)
    an = run(rows)
    item = next(r for r in an.savings if r["item"] == "Demand ratchet charges")
    assert item["category"] == "rate review" and item["cents"] > 0


def test_ratchet_carry_from_one_spike():
    rows = bills()
    rows[18]["demand_kw"] = 500
    charge(rows)
    an = run(rows)
    cents, n = ratchet_carry(an.accounts["A1"], "A1-018")
    kw = [int(r["demand_kw"]) for r in rows]
    want = 0
    for i in range(19, 24):
        others = max(kw[j] for j in range(i - 11, i) if j != 18)
        without = max(Fraction(kw[i]), Fraction(80 * others, 100))
        want += 400 * 1000 - round(without * 1000)
    assert n == 5 and cents == want > 0
    assert ratchet_carry(an.accounts["A1"], "missing") == (0, 0)


def test_story_demand_line_mentions_the_ratchet():
    rows = bills()
    rows[18]["demand_kw"] = 500
    charge(rows)
    lines = story_lines(run(rows))
    assert any(x.startswith("A demand spike at S01 (A1)") and "ratchet" in x for x in lines)


def test_normalized_change_needs_two_trusted_fits():
    an = run(clean("A2", "gas", "GAS", n=20))
    res = an.accounts["A2"]
    assert res.baseline and res.latest is None and res.change is None


def test_normalized_change_zero_for_identical_years():
    an = run(clean("A3", "water", "WATER", n=24))
    assert an.accounts["A3"].change == 0


def test_missing_weather_leaves_bills_out_of_fits():
    w = {d: t for d, t in WEATHER.items() if d.month != 1}
    an = run(clean("A2", "gas", "GAS"), weather=w)
    res = an.accounts["A2"]
    assert all(br.hdd is None for br in res.bills if br.bill.start.month == 1)
    assert len(res.baseline.keys) == 12 and res.baseline.n == 12


def test_story_guards_each_line():
    lines = story_lines(run(clean()))
    assert lines[0].startswith("Across 1 site and 3 accounts, 24 bills")
    assert not any("Refund candidates" in x for x in lines)
    assert not any("demand spike" in x for x in lines)
    assert any("found none off" in x for x in lines)


def test_story_counts_sites_plural():
    rows = clean()
    accts = [*ACCOUNTS, account("B1", site="S02")]
    sites = [site(), site("S02", ("B1",))]
    lines = story_lines(run(rows, accounts=accts, sites=sites))
    assert lines[0].startswith("Across 2 sites and 4 accounts")


def test_chart_accounts_without_spikes():
    an = run(three())
    assert an.chart["usage_account"] == "A1" and an.chart["scatter_account"] == "A2"


def test_left_out_bills_do_not_count_in_costs_or_eui():
    accts = [account(closed="2024-12-31"), *ACCOUNTS[1:]]
    an = run(clean(), accounts=accts)
    assert an.totals["billed_cents"] == sum(br.bill.total for br in an.bills if br.kept)
    assert sum(e["bills"] for e in an.eui) == 18
