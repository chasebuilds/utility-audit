"""Text, JSON and CSV output: columns, sorting, money in cents and the story."""

import csv
import io
import json

import pytest
from demo_data import AN, T
from helpers import clean, run

from utility_audit.reports import (
    CAVEAT,
    FINDING_COLUMNS,
    NORMALIZE_COLUMNS,
    NOTE,
    RERATE_COLUMNS,
    SAVINGS_COLUMNS,
    findings_csv,
    normalize_csv,
    problems_csv,
    rerate_csv,
    savings_csv,
    story_lines,
    to_json,
    to_text,
    unit_price,
)

STORY = story_lines(AN)


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


@pytest.mark.parametrize("fn,cols", [(findings_csv, FINDING_COLUMNS),
                                     (rerate_csv, RERATE_COLUMNS),
                                     (normalize_csv, NORMALIZE_COLUMNS),
                                     (savings_csv, SAVINGS_COLUMNS)])
def test_csv_headers_and_lf(fn, cols):
    text = fn(AN)
    assert text.splitlines()[0] == ",".join(cols) and "\r" not in text and text.endswith("\n")


def test_findings_csv_matches_findings():
    got = rows(findings_csv(AN))
    assert [(r["rule"], r["bill_id"]) for r in got] == [(f.rule, f.bill_id) for f in AN.findings]


def test_rerate_csv_has_every_bill_once():
    got = rows(rerate_csv(AN))
    assert len(got) == T["bills"] and len({r["bill_id"] for r in got}) == T["bills"]


def test_rerate_status():
    got = rows(rerate_csv(AN))
    status = {r["status"] for r in got}
    assert status == {"ok", "off", "left out"}
    assert sum(1 for r in got if r["status"] == "off") == T["by_rule"]["UA001"]
    assert sum(1 for r in got if r["status"] == "left out") == T["left_out"]
    for r in got:
        if r["status"] == "ok":
            assert r["difference_cents"] == "0"


def test_rerate_demand_columns_only_for_demand_schedules():
    for r in rows(rerate_csv(AN)):
        if r["rate_schedule"] == "ELEC-B" and r["status"] != "left out":
            assert r["ratchet"] in ("yes", "no") and r["billed_kw"]
        else:
            assert r["ratchet"] == "" and r["billed_kw"] == ""


def test_normalize_csv_two_rows_per_account():
    got = rows(normalize_csv(AN))
    assert len(got) == 2 * len(AN.accounts)
    assert [r["fit"] for r in got[:2]] == ["baseline", "latest"]
    assert all(r["trusted"] == "yes" for r in got if r["fit"] == "baseline")
    assert all(r["change_pct"] == "" for r in got if r["fit"] == "baseline")


def test_normalize_csv_without_a_fit():
    got = rows(normalize_csv(run(clean("A2", "gas", "GAS", n=5), accounts=None)))
    assert {r["model"] for r in got if r["account"] == "A2"} == {""}


def test_savings_csv_ranked():
    got = rows(savings_csv(AN))
    assert [int(r["rank"]) for r in got] == list(range(1, len(got) + 1))
    assert all(int(r["cents"]) > 0 for r in got)


def test_problems_csv():
    assert problems_csv([]) == "file,line,problem\n"


def test_json_round_trip():
    data = json.loads(to_json(AN))
    assert data["story"] == STORY and data["note"] == NOTE and data["caveat"] == CAVEAT
    assert len(data["findings"]) == T["findings"] and len(data["accounts"]) == 23
    assert data["totals"]["billed_cents"] == T["billed_cents"]


def test_json_fractions_are_strings_without_commas():
    data = json.loads(to_json(AN))
    v = data["eui"][0]["kbtu"]
    assert isinstance(v, str) and "," not in v and float(v) > 0


def test_text_report():
    text = to_text(AN)
    assert text.startswith("utility-audit ") and NOTE in text and CAVEAT in text
    for line in STORY:
        assert f"- {line}" in text
    for rid in T["by_rule"]:
        assert f"\n{rid} " in text


@pytest.mark.parametrize("line", STORY)
def test_story_line_shape(line):
    assert line.endswith(".") and (line[0].isupper() or line[0].isdigit())
    assert "  " not in line and "None" not in line


def test_story_has_every_part():
    starts = ("Across ", "Re-rating ", "Refund candidates", "A demand spike", "23 of 23",
              "Weather-normalized", "4 bills used", "In FY2026", "From FY2024", "Rate review",
              "2 runs", "36 findings")
    assert len(STORY) == len(starts)
    for line, s in zip(STORY, starts, strict=True):
        assert line.startswith(s), (line, s)


@pytest.mark.parametrize("c,v,text", [("electric", 12, "12 cents per kWh"),
                                      ("gas", 112, "$1.12 per therm"),
                                      ("water", 700, "$7 per kgal")])
def test_unit_price(c, v, text):
    assert unit_price(c, v) == text
