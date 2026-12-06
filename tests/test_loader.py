"""Reading the input files: missing files and columns stop the run; bad rows become
problems and are left out."""

import pytest
from helpers import ACCOUNTS, TARIFFS, account, clean, ds, problems, site, tariff, texts

from utility_audit.loader import InputError, load, load_text
from utility_audit.model import COLUMNS, FILES


def test_clean_world_loads():
    d = ds()
    assert d.problems == [] and len(d.bills) == 24 and set(d.accounts) == {"A1", "A2", "A3"}
    assert [v.effective.year for v in d.tariffs["ELEC"]] == [2020]
    assert len(d.weather) == 365 * 4


@pytest.mark.parametrize("key", list(COLUMNS))
def test_missing_file_text(key):
    t = texts()
    del t[key]
    with pytest.raises(InputError, match=FILES[key]):
        load_text(t)


@pytest.mark.parametrize("key", list(COLUMNS))
def test_missing_column(key):
    t = texts()
    head, rest = t[key].split("\n", 1)
    t[key] = ",".join(head.split(",")[1:]) + "\n" + rest
    with pytest.raises(InputError, match="missing column"):
        load_text(t)


def test_bom_and_spaces_are_tolerated():
    t = texts()
    t["sites"] = "﻿" + t["sites"].replace("site,name", " site , name ")
    assert load_text(t).problems == []


def _bill_problem(**change):
    rows = clean()
    rows[0].update(change)
    return problems(rows)


@pytest.mark.parametrize("change,text", [
    ({"usage": "x"}, "usage 'x' must be a whole number"),
    ({"usage": "-1"}, "usage -1 is outside"),
    ({"usage": ""}, "usage is blank"),
    ({"period_start": "2023-13-01"}, "period_start"),
    ({"period_end": "2023-06-01"}, "period_end is before period_start"),
    ({"read_type": "guess"}, "read_type 'guess'"),
    ({"account": "A9"}, "account A9 is not in accounts.csv"),
    ({"energy_cents": "12.50"}, "whole number of cents"),
    ({"late_fee_cents": "-5"}, "late_fee_cents -5 is outside"),
    ({"credit_cents": "-5"}, "credit_cents -5 is outside"),
    ({"multiplier": "0"}, "multiplier 0 is outside"),
    ({"demand_kw": "x"}, "demand_kw 'x'"),
    ({"bill_id": ""}, "bill_id is blank"),
])
def test_bad_bill_rows(change, text):
    got = _bill_problem(**change)
    assert len(got) == 1 and got[0][0] == "bills.csv" and text in got[0][1], got


def test_repeated_bill_id():
    rows = clean()
    rows[1]["bill_id"] = rows[0]["bill_id"]
    assert problems(rows) == [("bills.csv", "bill_id A1-000 is repeated")]


def test_negative_total_and_energy_allowed():
    rows = clean()
    rows[0]["energy_cents"] = "-100"
    rows[0]["total_cents"] = "-50"
    assert problems(rows) == []


def test_blank_demand_is_none():
    rows = clean("A2", "gas", "GAS")
    assert all(b.demand_kw is None for b in ds(rows).bills)


@pytest.mark.parametrize("change,text", [
    ({"commodity": "steam"}, "commodity 'steam'"),
    ({"site": "S99"}, "site S99 is not in sites.csv"),
    ({"rate_schedule": "NOPE"}, "rate_schedule NOPE is not in tariffs.csv"),
    ({"rate_schedule": "GAS"}, "is for gas, not electric"),
    ({"tax_exempt": "maybe"}, "tax_exempt must be yes or no"),
    ({"closed_on": "soon"}, "closed_on"),
    ({"multiplier": "1.5"}, "multiplier '1.5'"),
])
def test_bad_account_rows(change, text):
    accts = [dict(ACCOUNTS[0], **change), *ACCOUNTS[1:]]
    got = [p for p in problems(accounts=accts) if p[0] == "accounts.csv"]
    assert len(got) == 1 and text in got[0][1], got


def test_repeated_account():
    got = problems(accounts=[*ACCOUNTS, ACCOUNTS[0]], sites=[site()])
    assert ("accounts.csv", "account A1 is repeated") in got


def test_bills_of_a_bad_account_become_problems():
    accts = [account(commodity="steam"), *ACCOUNTS[1:]]
    got = problems(accounts=accts)
    assert sum(1 for f, _ in got if f == "bills.csv") == 24


@pytest.mark.parametrize("change,text", [
    ({"floor_area_sqft": "0"}, "floor_area_sqft 0 is outside"),
    ({"name": ""}, "name is blank"),
])
def test_bad_site_rows(change, text):
    got = problems(sites=[dict(site(), **change)])
    assert any(text in t for f, t in got if f == "sites.csv"), got


def test_site_account_lists_must_match():
    got = problems(sites=[site(accounts=("A1", "A2", "A7"))])
    assert ("sites.csv", "site S01 lists account A7, which is not in accounts.csv for this "
            "site") in got
    assert ("sites.csv", "site S01 does not list its account A3") in got


def test_repeated_site():
    got = problems(sites=[site(), site()])
    assert ("sites.csv", "site S01 is repeated") in got


@pytest.mark.parametrize("change,text", [
    ({"commodity": "steam"}, "commodity 'steam'"),
    ({"block_limits": "100;50"}, "strictly increasing"),
    ({"block_limits": "0"}, "strictly increasing"),
    ({"block_rates_mc": "1;2;3"}, "one rate per block"),
    ({"block_rates_mc": "-1;2"}, "one rate per block"),
    ({"block_rates_mc": "a;b"}, "whole numbers separated by ;"),
    ({"ratchet_pct": "101"}, "ratchet_pct 101 is outside"),
    ({"tax_bp": "x"}, "tax_bp 'x'"),
    ({"effective": "2020-02-30"}, "effective"),
])
def test_bad_tariff_rows(change, text):
    tariffs = [dict(TARIFFS[0], **change), *TARIFFS[1:]]
    got = [p for p in problems(tariffs=tariffs) if p[0] == "tariffs.csv"]
    assert len(got) == 1 and text in got[0][1], got


def test_repeated_tariff_version_and_commodity_clash():
    got = problems(tariffs=[*TARIFFS, TARIFFS[0], tariff(eff="2021-01-01", commodity="gas")])
    assert ("tariffs.csv", "rate_schedule ELEC already has a version effective 2020-01-01"
            ) in got
    assert ("tariffs.csv", "rate_schedule ELEC is electric elsewhere") in got


def test_tariff_versions_sorted():
    d = ds(tariffs=[tariff(eff="2025-01-01"), *TARIFFS])
    assert [v.effective.year for v in d.tariffs["ELEC"]] == [2020, 2025]


def test_weather_problems():
    t = texts()
    t["weather"] += "2023-01-01,40\n2030-01-01,x\n2030-01-02,200\n"
    got = [p.text for p in load_text(t).problems]
    assert got == ["date 2023-01-01 is repeated", "temp_f 'x' must be a whole number of "
                   "degrees Fahrenheit", "temp_f 200 is outside -60 to 130"]


def test_problems_sorted_by_file_then_line():
    rows = clean()
    rows[3]["usage"] = "x"
    rows[1]["usage"] = "y"
    got = ds(rows, sites=[site(accounts=("A1", "A2"))]).problems
    assert [(p.file, p.line) for p in got][:3] == [("sites.csv", 2), ("bills.csv", 3),
                                                   ("bills.csv", 5)]


def test_load_folder(tmp_path):
    for k, text in texts().items():
        (tmp_path / FILES[k]).write_text(text, encoding="utf-8")
    assert len(load(tmp_path).bills) == 24


def test_load_missing_folder_and_file(tmp_path):
    with pytest.raises(InputError, match="is not a folder"):
        load(tmp_path / "nope")
    with pytest.raises(InputError, match="sites.csv is missing"):
        load(tmp_path)


def test_load_unreadable_file(tmp_path):
    for k, text in texts().items():
        (tmp_path / FILES[k]).write_text(text, encoding="utf-8")
    (tmp_path / "bills.csv").write_bytes(b"\xff\xfe\x00bad")
    with pytest.raises(InputError, match="cannot read bills.csv"):
        load(tmp_path)


def test_bills_sorted_by_account_then_period():
    rows = list(reversed(clean() + clean("A2", "gas", "GAS")))
    got = [(b.account, b.start) for b in ds(rows).bills]
    assert got == sorted(got)
