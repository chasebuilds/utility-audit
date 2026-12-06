"""Consistency checks over the whole demo, repeated per account, finding, site-year and
savings item: the numbers agree with each other and with the inputs."""

from collections import Counter
from fractions import Fraction

import pytest
from demo_data import AN, BILLS, DS, T

from utility_audit.analysis import CATEGORIES, SAVING_FROM_RULE
from utility_audit.rules import LEFT_OUT, RULES

ACCTS = sorted(AN.accounts)
SITE_YEARS = [(c["site"], c["fy"]) for c in AN.costs]


@pytest.mark.parametrize("aid", ACCTS)
def test_clean_bills_match_their_tariff_to_the_cent(aid):
    for br in AN.accounts[aid].bills:
        if br.kept and not (br.finding and br.finding.rule in ("UA001", "UA008")):
            assert br.billed_compare() == br.rated_compare(), br.bill.bill_id


@pytest.mark.parametrize("aid", ACCTS)
def test_at_most_one_finding_per_bill_and_left_out_only_by_left_out_rules(aid):
    for br in AN.accounts[aid].bills:
        if br.left_out:
            assert br.finding and br.finding.rule == br.left_out in LEFT_OUT
        elif br.finding:
            assert br.finding.rule not in LEFT_OUT


@pytest.mark.parametrize("aid", ACCTS)
def test_every_kept_bill_is_rerated(aid):
    assert all(br.rated is not None and br.version is not None
               for br in AN.accounts[aid].bills if br.kept)


@pytest.mark.parametrize("aid", ACCTS)
def test_bills_sorted_by_period(aid):
    keys = [(br.bill.start, br.bill.end) for br in AN.accounts[aid].bills]
    assert keys == sorted(keys)


@pytest.mark.parametrize("aid", ACCTS)
def test_baseline_fit_is_trusted_and_uses_the_first_usable_bills(aid):
    res = AN.accounts[aid]
    usable = [br.bill.bill_id for br in res.bills if br.usable]
    assert res.baseline and res.baseline.trusted
    assert list(res.baseline.keys) == usable[:12]


@pytest.mark.parametrize("aid", ACCTS)
def test_latest_fit_does_not_overlap_the_baseline(aid):
    res = AN.accounts[aid]
    assert res.latest and not set(res.latest.keys) & set(res.baseline.keys)


@pytest.mark.parametrize("aid", ACCTS)
def test_fit_quality_is_in_range(aid):
    f = AN.accounts[aid].baseline
    assert 0 <= f.r2 <= 1 and 0 <= f.cv <= Fraction(1, 5) and f.cv * f.cv <= f.cv2


@pytest.mark.parametrize("aid", ACCTS)
def test_normalized_change_is_small_for_unchanged_buildings(aid):
    ch = AN.accounts[aid].change
    assert ch is not None and abs(ch) < Fraction(1, 10)


@pytest.mark.parametrize("aid", ACCTS)
def test_weather_slopes_match_the_commodity(aid):
    res = AN.accounts[aid]
    f = res.baseline
    if res.account.commodity == "gas":
        assert f.heat_base is not None
    if res.account.commodity == "water":
        assert f.model == "mean"
    if res.account.commodity == "electric":
        assert f.cool_base is not None


@pytest.mark.parametrize("aid", ACCTS)
def test_expected_usage_only_from_trusted_models_or_last_year(aid):
    for br in AN.accounts[aid].bills:
        assert br.expected_how in ("", "weather model", "same month last year")
        assert (br.expected is None) == (br.expected_how == "")


@pytest.mark.parametrize("aid", ACCTS)
def test_post_estimate_flag(aid):
    prev = None
    for br in AN.accounts[aid].bills:
        if br.kept:
            assert br.post_estimate == (prev == "estimated" and br.bill.read_type == "actual")
            prev = br.bill.read_type


@pytest.mark.parametrize("f", AN.findings, ids=lambda f: f"{f.rule}-{f.bill_id}")
def test_finding_points_at_a_real_bill(f):
    b = next(b for b in BILLS if b["bill_id"] == f.bill_id)
    assert b["account"] == f.account and b["period_end"] == str(f.period_end)
    assert DS.accounts[f.account].site == f.site


@pytest.mark.parametrize("f", AN.findings, ids=lambda f: f"{f.rule}-{f.bill_id}")
def test_finding_money_is_whole_cents_and_explained(f):
    assert isinstance(f.cents, int) and f.cents >= 0 and f.text
    assert "\n" not in f.text and "  " not in f.text


@pytest.mark.parametrize("f", AN.findings, ids=lambda f: f"{f.rule}-{f.bill_id}")
def test_money_findings_become_savings_items(f):
    match = [r for r in AN.savings if r["bill_id"] == f.bill_id and r["rule"] == f.rule]
    if f.rule in SAVING_FROM_RULE and f.cents > 0:
        assert len(match) == 1 and match[0]["cents"] == f.cents
        assert match[0]["category"] == SAVING_FROM_RULE[f.rule][0]
    else:
        assert match == []


@pytest.mark.parametrize("site,fy", SITE_YEARS)
def test_site_year_cost_is_the_sum_of_kept_totals(site, fy):
    c = next(c for c in AN.costs if c["site"] == site and c["fy"] == fy)
    kept = [br.bill.total for br in AN.bills if br.kept and br.account.site == site
            and br.fy == fy]
    assert c["total"] == sum(kept) == c["electric"] + c["gas"] + c["water"]


@pytest.mark.parametrize("site,fy", SITE_YEARS)
def test_eui_is_kbtu_over_floor_area(site, fy):
    e = next(e for e in AN.eui if e["site"] == site and e["fy"] == fy)
    kwh = sum(br.bill.usage for br in AN.bills if br.kept and br.units_ok and br.fy == fy
              and br.account.site == site and br.account.commodity == "electric")
    therm = sum(br.bill.usage for br in AN.bills if br.kept and br.units_ok and br.fy == fy
                and br.account.site == site and br.account.commodity == "gas")
    assert e["kbtu"] == kwh * Fraction(3412, 1000) + therm * 100
    assert e["eui"] == e["kbtu"] / DS.sites[site].floor_area


@pytest.mark.parametrize("i", range(len(AN.savings)))
def test_savings_item(i):
    r = AN.savings[i]
    assert r["category"] in CATEGORIES and r["cents"] > 0 and r["reason"] and r["item"]
    assert r["account"] in DS.accounts and r["site"] == DS.accounts[r["account"]].site
    assert r["rule"] == "" or r["rule"] in RULES


def test_savings_sorted_by_dollars():
    cents = [r["cents"] for r in AN.savings]
    assert cents == sorted(cents, reverse=True)


def test_savings_totals_by_category():
    for c in CATEGORIES:
        assert T["savings_cents"][c] == sum(r["cents"] for r in AN.savings if r["category"] == c)
        assert T["savings_n"][c] == sum(1 for r in AN.savings if r["category"] == c)


def test_every_category_has_items():
    assert all(T["savings_n"][c] for c in CATEGORIES)


def test_rate_review_names_an_alternative_of_the_same_commodity():
    for r in AN.savings:
        if r["item"].startswith("Move to "):
            sched = r["item"][8:-1]
            assert DS.tariffs[sched][0].commodity == DS.accounts[r["account"]].commodity
            assert sched != DS.accounts[r["account"]].rate_schedule


def test_totals_add_up():
    assert T["bills"] == len(BILLS) == T["kept"] + T["left_out"]
    assert T["left_out"] == sum(1 for f in AN.findings if f.rule in LEFT_OUT)
    assert sum(T["by_commodity"].values()) == T["billed_cents"]
    assert Counter(f.rule for f in AN.findings) == {k: v for k, v in T["by_rule"].items() if v}


def test_unit_costs_rise_with_the_tariffs():
    for c in ("electric", "gas", "water"):
        per = [u["per_unit"] for u in AN.unit_costs if u["commodity"] == c]
        assert per == sorted(per)


def test_chart_accounts_are_chosen():
    assert AN.chart["usage_account"] in AN.accounts
    sa = AN.chart["scatter_account"]
    assert AN.accounts[sa].account.commodity == "gas"
