"""The policy file: defaults, every key, and the errors for bad values."""

from fractions import Fraction

import pytest

from utility_audit.policy import (
    POLICY_TOML,
    SECTIONS,
    PolicyError,
    default_policy,
    load_policy,
    parse_policy,
)


def test_defaults():
    p = default_policy()
    assert p.start_month == 7 and p.tolerance_cents == 100 and p.tolerance_bp == 100
    assert (p.min_days, p.max_days, p.gap_days, p.estimated_streak) == (25, 35, 2, 3)
    assert (p.usage_pct, p.demand_pct, p.base_f) == (30, 25, 65)
    assert p.heating_bases == (50, 55, 60, 65) and p.cooling_bases == (60, 65, 70, 75)
    assert (p.baseline_bills, p.min_bills, p.max_cv_pct, p.min_r2_pct) == (12, 9, 20, 50)
    assert p.kbtu_per_kwh == Fraction(3412, 1000) and p.kbtu_per_therm == 100
    assert (p.review_bills, p.rate_review_min_pct) == (12, 3)


def test_empty_policy_uses_defaults():
    assert parse_policy("") == parse_policy(POLICY_TOML.replace(
        'name = "Example utility bill audit policy"', 'name = "Unnamed policy"'))


def test_every_section_is_in_the_example():
    for s in SECTIONS:
        assert f"[{s}]" in POLICY_TOML


def test_example_says_illustrative():
    assert "ILLUSTRATIVE EXAMPLE" in POLICY_TOML and "not proof of an overcharge" in POLICY_TOML


@pytest.mark.parametrize("text,msg", [
    ("[policy]\nname = ''", "policy.name"),
    ("[nope]\n", "unknown policy section"),
    ("[years]\nstart_month = 13", "years.start_month = 13 is outside"),
    ("[years]\nfoo = 1", "unknown key years.foo"),
    ("[billing]\ntolerance_cents = -1", "outside"),
    ("[billing]\ntolerance_cents = 1.5", "whole number"),
    ("[billing]\ntolerance_cents = true", "whole number"),
    ("[billing]\nmin_days = 40\nmax_days = 30", "min_days must not be above"),
    ("[billing]\nestimated_streak = 1", "outside"),
    ("[spikes]\nusage_pct = 0", "outside"),
    ("[weather]\nheating_bases_f = []", "non-empty list"),
    ("[weather]\nheating_bases_f = [60, 55]", "strictly increasing"),
    ("[weather]\ncooling_bases_f = [60, 60]", "strictly increasing"),
    ("[weather]\nbase_f = 500", "outside"),
    ("[fit]\nmin_bills = 20", "min_bills must not be above"),
    ("[fit]\nmax_cv_rmse_pct = 0", "outside"),
    ("[eui]\nkbtu_per_kwh = 3.4", "decimal string"),
    ("[eui]\nkbtu_per_kwh = 'abc'", "not a decimal"),
    ("[eui]\nkbtu_per_therm = '-1'", "above zero"),
    ("[savings]\nrate_review_min_pct = 101", "outside"),
    ("policy = 1", "must be a table"),
    ("not toml ===", "not valid TOML"),
])
def test_bad_policy(text, msg):
    with pytest.raises(PolicyError, match=msg):
        parse_policy(text)


def test_overrides():
    p = parse_policy("[spikes]\nusage_pct = 50\n[eui]\nkbtu_per_kwh = \"3.4\"\n"
                     "[weather]\nheating_bases_f = [55]")
    assert p.usage_pct == 50 and p.kbtu_per_kwh == Fraction(17, 5) and p.heating_bases == (55,)


def test_load_policy(tmp_path):
    f = tmp_path / "p.toml"
    f.write_text("[years]\nstart_month = 1\n", encoding="utf-8")
    assert load_policy(f).start_month == 1
    assert load_policy(None) == default_policy()
    with pytest.raises(PolicyError, match="cannot read policy"):
        load_policy(tmp_path / "missing.toml")
