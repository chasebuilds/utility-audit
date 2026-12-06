"""The command line: every command, its exit codes, its filters and its errors."""

import csv
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from helpers import clean, texts, total

from utility_audit import __version__
from utility_audit.analysis import CATEGORIES
from utility_audit.cli import main
from utility_audit.model import FILES
from utility_audit.policy import POLICY_TOML
from utility_audit.rules import RULES

ROOT = Path(__file__).resolve().parents[1]
EX = str(ROOT / "examples" / "demo")


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


def _folder(tmp_path, bill_rows=None, policy=None):
    for k, text in texts(bill_rows).items():
        (tmp_path / FILES[k]).write_text(text, encoding="utf-8")
    if policy:
        (tmp_path / "policy.toml").write_text(policy, encoding="utf-8")
    return str(tmp_path)


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0 and __version__ in capsys.readouterr().out


def test_no_command_is_an_error():
    with pytest.raises(SystemExit) as e:
        main([])
    assert e.value.code == 2


def test_rules_command(capsys):
    assert main(["rules"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert len(out) == len(RULES) and out[0].startswith("UA001  billing")


def test_policy_command(capsys, tmp_path):
    assert main(["policy"]) == 0 and capsys.readouterr().out == POLICY_TOML
    p = tmp_path / "p.toml"
    assert main(["policy", "-o", str(p)]) == 0
    assert p.read_bytes() == POLICY_TOML.encode("utf-8")


def test_validate_clean_and_dirty(capsys, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    assert main(["validate", _folder(a)]) == 0
    assert capsys.readouterr().out == "file,line,problem\n"
    bad = clean()
    bad[0]["usage"] = "x"
    assert main(["validate", _folder(b, bad)]) == 1
    assert "bills.csv,2," in capsys.readouterr().out


def test_check_exit_codes(capsys, tmp_path):
    assert main(["check", _folder(tmp_path)]) == 0
    capsys.readouterr()
    bad = clean()
    bad[4]["late_fee_cents"] = 100
    total(bad[4])
    (tmp_path / "bills.csv").write_text(texts(bad)["bills"], encoding="utf-8")
    assert main(["check", str(tmp_path)]) == 1
    assert rows(capsys.readouterr().out)[0]["rule"] == "UA007"


@pytest.mark.parametrize("rid", ["UA005", "ua005"])
def test_check_one_rule(capsys, rid):
    assert main(["check", EX, "--rule", rid]) == 1
    got = rows(capsys.readouterr().out)
    assert len(got) == 3 and {r["rule"] for r in got} == {"UA005"}


def test_check_unknown_rule(capsys):
    assert main(["check", EX, "--rule", "UA099"]) == 2
    assert "unknown rule" in capsys.readouterr().err


@pytest.mark.parametrize("cat", list(CATEGORIES))
def test_savings_category_filter(capsys, cat):
    assert main(["savings", EX, "--category", cat]) == 0
    got = rows(capsys.readouterr().out)
    assert got and {r["category"] for r in got} == {cat}


@pytest.mark.parametrize("cmd,head", [("rerate", "bill_id,site,account"),
                                      ("normalize", "account,site,commodity"),
                                      ("savings", "rank,category")])
def test_csv_commands(capsys, cmd, head):
    assert main([cmd, EX]) == 0
    assert capsys.readouterr().out.startswith(head)


@pytest.mark.parametrize("fmt", ["text", "json", "html"])
def test_report_formats_to_file(tmp_path, fmt):
    out = tmp_path / f"r.{fmt}"
    assert main(["report", EX, "--format", fmt, "-o", str(out)]) == 0
    data = out.read_bytes()
    assert b"\r" not in data and data.endswith(b"\n")
    if fmt == "json":
        assert json.loads(data)["tool"].startswith("utility-audit")


def test_missing_folder_is_exit_2(capsys, tmp_path):
    assert main(["report", str(tmp_path / "nope")]) == 2
    assert "error:" in capsys.readouterr().err


def test_bad_policy_is_exit_2(capsys, tmp_path):
    folder = _folder(tmp_path, policy="[years]\nstart_month = 0\n")
    assert main(["report", folder]) == 2
    assert "start_month" in capsys.readouterr().err


def test_folder_policy_is_used(capsys, tmp_path):
    folder = _folder(tmp_path, policy="[policy]\nname = \"Folder policy\"\n")
    assert main(["report", folder]) == 0
    assert "Folder policy" in capsys.readouterr().out


def test_policy_flag_beats_folder_policy(capsys, tmp_path):
    folder = _folder(tmp_path, policy="[policy]\nname = \"Folder policy\"\n")
    p = tmp_path / "other.toml"
    p.write_text("[policy]\nname = \"Flag policy\"\n", encoding="utf-8")
    assert main(["report", folder, "--policy", str(p)]) == 0
    assert "Flag policy" in capsys.readouterr().out


def test_demo_command(tmp_path, capsys):
    assert main(["demo", str(tmp_path / "d"), "--inputs-only"]) == 0
    assert "wrote 6 files" in capsys.readouterr().out
    assert sorted(p.name for p in (tmp_path / "d").iterdir()) == sorted(
        [*FILES.values(), "policy.toml"])


def test_module_entry_point():
    r = subprocess.run([sys.executable, "-m", "utility_audit", "rules"], capture_output=True,
                       text=True, cwd=ROOT, check=False, timeout=120)
    assert r.returncode == 0 and "UA012" in r.stdout
