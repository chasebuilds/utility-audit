"""Each audit rule on small hand-built bill series: it fires where it should, stays quiet
at the boundary, and the precedence picks one finding per bill."""

from datetime import date

import pytest
from helpers import (
    ACCOUNTS,
    TARIFFS,
    account,
    bills,
    charge,
    clean,
    rules_of,
    run,
    tariff,
    total,
    with_policy,
)

from utility_audit.rules import LEFT_OUT, PRECEDENCE, RULES


def all_clean():
    return clean() + clean("A2", "gas", "GAS") + clean("A3", "water", "WATER")


def findings(rows, **kw):
    return [(f.rule, f.bill_id) for f in run(rows, **kw).findings]


@pytest.mark.parametrize("commodity,sched,aid", [("electric", "ELEC", "A1"),
                                                 ("gas", "GAS", "A2"),
                                                 ("water", "WATER", "A3")])
def test_clean_series_has_no_findings(commodity, sched, aid):
    assert rules_of(clean(aid, commodity, sched)) == []


def test_all_three_clean_together():
    assert rules_of(all_clean()) == []


def test_rule_table_shape():
    assert list(RULES) == [f"UA{i:03d}" for i in range(1, 13)]
    assert sorted(PRECEDENCE) == sorted(RULES) and len(PRECEDENCE) == 12
    assert set(LEFT_OUT) == {r.id for r in RULES.values() if not r.keeps}


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_has_text(rid):
    r = RULES[rid]
    assert r.title and r.definition.endswith(".") and r.effect and r.group in (
        "billing", "period", "usage")


# UA001 charge mismatch


def test_ua001_overcharge_energy():
    rows = clean()
    rows[5]["energy_cents"] = int(rows[5]["energy_cents"]) + 5000
    total(rows[5])
    an = run(rows)
    assert [(f.rule, f.bill_id, f.cents) for f in an.findings] == [("UA001", "A1-005", 5000)]


def test_ua001_amount_includes_the_tax_effect():
    rows = clean()
    rows[5]["energy_cents"] = int(rows[5]["energy_cents"]) + 10000
    rows[5]["tax_cents"] = int(rows[5]["tax_cents"]) + 500
    total(rows[5])
    f = run(rows).findings[0]
    assert f.rule == "UA001" and f.cents == 10500 and "overcharge of $105" in f.text


def test_ua001_undercharge_has_no_refund():
    rows = clean()
    rows[7]["energy_cents"] = int(rows[7]["energy_cents"]) - 9000
    total(rows[7])
    f = run(rows).findings[0]
    assert f.rule == "UA001" and f.cents == 0 and "undercharge of $90" in f.text
    assert "back-bill" in f.text


def test_ua001_within_tolerance_is_quiet():
    rows = clean()
    rows[3]["energy_cents"] = int(rows[3]["energy_cents"]) + 99
    total(rows[3])
    assert rules_of(rows) == []


def test_ua001_tolerance_cents_boundary():
    pol = with_policy(tolerance_bp=0, tolerance_cents=100)
    rows = clean()
    rows[3]["fixed_cents"] = int(rows[3]["fixed_cents"]) + 100
    total(rows[3])
    assert rules_of(rows, policy=pol) == []
    rows[3]["fixed_cents"] = int(rows[3]["fixed_cents"]) + 1
    total(rows[3])
    assert rules_of(rows, policy=pol) == ["UA001"]


def test_ua001_tolerance_percent_wins_when_larger():
    pol = with_policy(tolerance_bp=500, tolerance_cents=0)
    rows = clean()
    base = int(rows[3]["energy_cents"]) + int(rows[3]["demand_cents"]) + int(
        rows[3]["fixed_cents"]) + int(rows[3]["tax_cents"])
    rows[3]["fixed_cents"] = int(rows[3]["fixed_cents"]) + base * 4 // 100
    total(rows[3])
    assert rules_of(rows, policy=pol) == []


def test_ua001_wrong_tariff_version():
    tariffs = [*TARIFFS, tariff(eff="2024-07-01", rates="12000;9000")]
    rows = charge(bills(), tariffs=tariffs)
    assert rules_of(rows, tariffs=tariffs) == []
    early = charge(bills(), tariffs=[tariffs[0]])
    # Bills from July 2024 on were rated at the old version: undercharges.
    got = rules_of(early, tariffs=tariffs)
    assert got and set(got) == {"UA001"} and len(got) == 12


def test_ua001_demand_charge():
    rows = clean()
    rows[14]["demand_cents"] = int(rows[14]["demand_cents"]) + 3000
    total(rows[14])
    assert findings(rows) == [("UA001", "A1-014")]


def test_ua001_ignores_tax_on_exempt_accounts():
    accts = [account(exempt="yes")]
    rows = clean(exempt=True)
    rows[4]["tax_cents"] = 900
    total(rows[4])
    assert rules_of(rows, accounts=accts) == ["UA008"]


# UA002 total


@pytest.mark.parametrize("delta,cents", [(1, 1), (4500, 4500), (-2500, 0)])
def test_ua002_total_off(delta, cents):
    rows = clean()
    rows[2]["total_cents"] = int(rows[2]["total_cents"]) + delta
    f = run(rows).findings[0]
    assert (f.rule, f.cents) == ("UA002", cents)


def test_ua002_counts_credits_and_fees():
    rows = clean()
    rows[2]["credit_cents"] = 2500
    rows[2]["fees_cents"] = 700
    total(rows[2])
    assert rules_of(rows) == []


# UA003 gap and length


def test_ua003_gap():
    rows = clean()
    del rows[6]
    f = run(rows).findings
    assert [(x.rule, x.bill_id) for x in f] == [("UA003", "A1-007")]
    assert "with no bill" in f[0].text


@pytest.mark.parametrize("gap,fires", [(1, False), (2, False), (3, True)])
def test_ua003_gap_days_boundary(gap, fires):
    rows = bills("A3", "water", 13)
    s = date(2024, 2, 1 + gap)
    rows[7]["period_start"] = str(s)
    rows[7]["usage"] = (date(2024, 2, 29) - s).days + 1
    charge(rows, "WATER")
    assert ("UA003" in rules_of(rows)) is fires


def test_ua003_long_period():
    rows = bills("A3", "water", 12)
    rows[3]["period_end"] = rows[4]["period_end"]
    rows[3]["usage"] = 61
    del rows[4]
    charge(rows, "WATER")
    f = run(rows).findings
    assert [x.rule for x in f] == ["UA003"] and "61-day" in f[0].text


def test_ua003_short_period():
    rows = bills("A3", "water", 12)
    rows[3]["period_end"] = "2023-10-20"
    rows[4]["period_start"] = "2023-10-21"
    rows[3]["usage"], rows[4]["usage"] = 20, 41
    charge(rows, "WATER")
    got = run(rows).findings
    assert [x.rule for x in got] == ["UA003", "UA003"]


@pytest.mark.parametrize("lo,hi,fires", [(25, 35, False), (32, 35, True), (25, 30, True)])
def test_ua003_policy_days(lo, hi, fires):
    rows = clean("A3", "water", "WATER", 12)
    assert bool(rules_of(rows, policy=with_policy(min_days=lo, max_days=hi))) is fires


# UA004 overlap


@pytest.mark.parametrize("back", [1, 4])
def test_ua004_overlap(back):
    rows = bills("A3", "water", 12)
    start = date(2023, 11, 31 - back)
    rows[5]["period_start"] = str(start)
    rows[5]["usage"] = (date(2023, 12, 31) - start).days + 1
    charge(rows, "WATER")
    f = run(rows).findings
    assert [(x.rule, x.bill_id) for x in f] == [("UA004", "A3-005")]
    assert f"{back} day" in f[0].text


# UA005 duplicates


def test_ua005_duplicate_left_out():
    rows = clean()
    dup = dict(rows[4], bill_id="A1-999")
    an = run(rows + [dup])
    f = an.findings
    assert [(x.rule, x.bill_id) for x in f] == [("UA005", "A1-999")]
    assert f[0].cents == int(dup["total_cents"])
    assert an.totals["left_out"] == 1


def test_ua005_keeps_the_lower_bill_id():
    rows = clean()
    dup = dict(rows[4], bill_id="A1-000a")
    got = findings(rows + [dup])
    assert got == [("UA005", "A1-004")]


def test_ua005_duplicate_does_not_count_twice_in_cost():
    rows = clean()
    a = run(rows).totals["billed_cents"]
    b = run(rows + [dict(rows[4], bill_id="A1-999")]).totals["billed_cents"]
    assert a == b


# UA006 estimated streak


def _estimates(n, first=14):
    rows = bills("A2", "gas", 24)
    short = 0
    for r in rows[first:first + n]:
        est = r["usage"] * 7 // 10
        short += r["usage"] - est
        r["usage"], r["read_type"] = est, "estimated"
    if first + n < len(rows):
        rows[first + n]["usage"] += short
    return charge(rows, "GAS")


@pytest.mark.parametrize("n,fires", [(1, False), (2, False), (3, True), (4, True)])
def test_ua006_streak_length(n, fires):
    got = findings(_estimates(n))
    assert (got == [("UA006", f"A2-{14 + n:03d}")]) if fires else got == []


def test_ua006_streak_at_the_end_sits_on_the_last_estimate():
    rows = _estimates(3, 21)
    f = run(rows).findings
    assert [(x.rule, x.bill_id) for x in f] == [("UA006", "A2-023")]
    assert "no actual read yet" in f[0].text


def test_ua006_policy_streak():
    assert findings(_estimates(2), policy=with_policy(estimated_streak=2)) == [
        ("UA006", "A2-016")]


def test_estimated_bills_are_not_spike_checked_and_true_up_is_not_a_spike():
    rows = _estimates(2)
    assert findings(rows) == []


# UA007 late fee


def test_ua007_late_fee():
    rows = clean()
    rows[9]["late_fee_cents"] = 1234
    total(rows[9])
    f = run(rows).findings
    assert [(x.rule, x.cents) for x in f] == [("UA007", 1234)]


# UA008 tax on exempt


def test_ua008_exempt_with_tax():
    accts = [account(exempt="yes")]
    rows = clean(exempt=True)
    assert rules_of(rows, accounts=accts) == []
    rows[3]["tax_cents"] = 4321
    total(rows[3])
    f = run(rows, accounts=accts).findings
    assert [(x.rule, x.cents) for x in f] == [("UA008", 4321)]


def test_taxable_account_without_tax_is_ua001():
    rows = clean()
    rows[3]["tax_cents"] = 0
    total(rows[3])
    assert rules_of(rows) == ["UA001"]


# UA009 usage spike


@pytest.mark.parametrize("times,fires", [((12, 10), False), ((13, 10), False),
                                         ((14, 10), True), ((2, 1), True)])
def test_ua009_spike_threshold(times, fires):
    rows = bills("A2", "gas", 24)
    rows[18]["usage"] = rows[18]["usage"] * times[0] // times[1]
    charge(rows, "GAS")
    assert (findings(rows) == [("UA009", "A2-018")]) is fires


def test_ua009_not_in_the_baseline():
    rows = bills("A2", "gas", 24)
    rows[5]["usage"] *= 2
    charge(rows, "GAS")
    assert findings(rows) == []


def test_ua009_cost_is_the_excess_energy():
    rows = bills("A3", "water", 24)
    rows[20]["usage"] *= 2
    charge(rows, "WATER")
    f = run(rows).findings[0]
    assert f.rule == "UA009" and f.cents > 0 and "2 times" in f.text


def test_ua009_falls_back_to_last_year_without_a_trusted_fit():
    pol = with_policy(max_cv_pct=1, min_bills=12)
    rows = bills("A3", "water", 24)
    for i, r in enumerate(rows):
        r["usage"] = 30 + (7 if i % 2 else -7)
    rows[19]["usage"] = 80
    charge(rows, "WATER")
    an = run(rows, policy=pol)
    assert not an.accounts["A3"].baseline.trusted
    f = an.findings
    assert [(x.rule, x.bill_id) for x in f] == [("UA009", "A3-019")]
    assert "same month last year" in f[0].text


def test_ua009_policy_pct():
    rows = bills("A2", "gas", 24)
    rows[18]["usage"] = rows[18]["usage"] * 12 // 10
    charge(rows, "GAS")
    assert findings(rows, policy=with_policy(usage_pct=10)) == [("UA009", "A2-018")]


# UA010 demand spike


@pytest.mark.parametrize("k,fires", [(13, True), (20, True), (8, False)])
def test_ua010_demand_spike(k, fires):
    rows = bills()
    peak = max(int(r["demand_kw"]) for r in rows)
    rows[k]["demand_kw"] = peak * 2
    charge(rows)
    got = rules_of(rows)
    assert (got == ["UA010"]) is fires


def test_ua010_boundary():
    rows = bills()
    prior = max(int(r["demand_kw"]) for r in rows[6:18])
    rows[18]["demand_kw"] = prior * 125 // 100
    charge(rows)
    assert "UA010" not in rules_of(rows)


def test_ua010_needs_ten_prior_bills():
    rows = bills()
    for i in (14, 15, 16):
        rows[i]["demand_kw"] = ""
    rows[18]["demand_kw"] = 500
    charge(rows)
    assert "UA010" not in rules_of(rows)


def test_ua010_cost_is_demand_above_peak():
    rows = bills()
    rows[18]["demand_kw"] = 500
    charge(rows)
    f = run(rows).findings[0]
    prior = max(int(r["demand_kw"]) for r in rows[6:18])
    assert f.rule == "UA010" and f.cents == (500 - prior) * 1000


def test_ratchet_after_a_spike_is_rated_consistently():
    rows = bills()
    rows[18]["demand_kw"] = 500
    charge(rows)
    an = run(rows)
    after = an.bills[19:]
    assert len(after) == 5 and all(br.rated.ratchet and br.rated.billed_kw == 400
                                   for br in after)


# UA011 units and multiplier


def test_ua011_units():
    rows = clean("A3", "water", "WATER")
    rows[6]["units"] = "ccf"
    f = run(rows).findings
    assert [x.rule for x in f] == ["UA011"] and "ccf" in f[0].text


def test_ua011_multiplier():
    accts = [account(mult=40)]
    rows = charge(bills(mult=40))
    assert rules_of(rows, accounts=accts) == []
    rows[6]["multiplier"] = "1"
    f = run(rows, accounts=accts).findings
    assert [x.rule for x in f] == ["UA011"] and "factor of 40" in f[0].text


def test_ua011_bill_is_left_out_of_usage_but_not_cost():
    rows = clean("A3", "water", "WATER")
    rows[6]["units"] = "ccf"
    an = run(rows)
    br = next(b for b in an.bills if b.bill.bill_id == "A3-006")
    assert br.kept and not br.units_ok and not br.usable
    assert an.totals["billed_cents"] == sum(int(r["total_cents"]) for r in rows)


# UA012 closed account


def test_ua012_closed_account():
    accts = [account(closed="2024-12-31")]
    an = run(clean(), accounts=accts)
    f = an.findings
    assert len(f) == 6 and {x.rule for x in f} == {"UA012"}
    assert an.totals["left_out"] == 6


def test_ua012_bill_starting_on_close_date_is_kept():
    accts = [account(closed="2025-01-01")]
    assert rules_of(clean(), accounts=accts) == ["UA012"] * 5


# Precedence


def test_precedence_one_finding_per_bill():
    rows = clean()
    rows[9]["late_fee_cents"] = 500
    rows[9]["total_cents"] = 1
    assert rules_of(rows) == ["UA002"]


def test_precedence_units_before_total():
    rows = clean("A3", "water", "WATER")
    rows[9]["units"] = "ccf"
    rows[9]["total_cents"] = 1
    assert rules_of(rows) == ["UA011"]


def test_precedence_closed_before_duplicate():
    accts = [account(closed="2025-05-31")]
    rows = clean()
    assert set(rules_of(rows + [dict(rows[23], bill_id="Z")], accounts=accts)) == {"UA012"}


def test_findings_sorted():
    rows = clean()
    rows[9]["late_fee_cents"] = 500
    total(rows[9])
    rows[2]["total_cents"] = 1
    got = rules_of(rows)
    assert got == sorted(got)


def test_accounts_without_bills_are_fine():
    an = run(clean(), accounts=ACCOUNTS)
    assert an.accounts["A2"].bills == [] and an.accounts["A2"].baseline is None
