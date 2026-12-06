"""Repo hygiene: no em dash, no local paths, synthetic-looking data, money in integer cents,
packaging metadata that matches this domain, careful wording, and no text left over from
other projects."""

import csv
import re
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {".git", "build", "dist", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv"}
TEXT_EXT = {".py", ".md", ".toml", ".csv", ".json", ".txt", ".html", ".yml", ".yaml", ".cfg",
            ".gitignore", ".gitattributes", ""}
EM_DASH = chr(0x2014)
LOCAL_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:[\\/]|[\\/](Users|home)[\\/]")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
# Built from pieces so the words never appear in the repository as written.
SKELETON = ("attend" + "ance", "absen" + "ce", "scho" + "ol", "stu" + "dent", "phar" + "m",
            "diver" + "sion", "supply" + "_par", "supply" + "-par", "AT0" + "01", "PD0" + "01",
            "SP0" + "01", "DR0" + "01", "cabi" + "net", "witn" + "ess", "enroll" + "ment",
            "tru" + "ancy", "k-" + "12", "don" + "or", "lyb" + "unt", "syb" + "unt",
            "fundrais" + "ing", "pled" + "ge", "nonpro" + "fit", "gift" + "s.csv")
# Real utilities, brands and well-known tariff labels that the synthetic demo must not use.
REAL = ("pg" + "&e", "con " + "edison", "duke " + "energy", "com" + "ed", "xc" + "el",
        "domin" + "ion energy", "southern cal" + "ifornia edison", "energy " + "star",
        "portfolio " + "manager", "national " + "grid", "e-" + "19", "a-" + "10")
# Words that would claim more than a bill audit can show.
OVERCLAIM = ("fra" + "ud", "sc" + "am", "rip" + "off", "guar" + "anteed", "certi" + "fied",
             "complian" + "t with", "in compli" + "ance with", "stol" + "e")


def text_files():
    out = []
    for p in ROOT.rglob("*"):
        if not p.is_file() or any(part in SKIP_DIRS or part.endswith(".egg-info")
                                  for part in p.relative_to(ROOT).parts):
            continue
        if p.suffix in TEXT_EXT or p.name in {"LICENSE", ".gitignore", ".gitattributes"}:
            out.append(p)
    return sorted(out)


FILES = text_files()
PUBLIC = [p for p in FILES
          if p.relative_to(ROOT).parts[0] in ("docs", "examples") or p.name == "README.md"]
SRC = sorted((ROOT / "src" / "utility_audit").glob("*.py"))
WORDING = [ROOT / "README.md", ROOT / "pyproject.toml",
           *[p for p in PUBLIC if p.suffix in (".html", ".txt", ".json", ".toml")], *SRC]


def ids(p):
    return p.relative_to(ROOT).as_posix()


def test_found_text_files():
    names = {p.name for p in FILES}
    assert {"README.md", "pyproject.toml", "LICENSE", "ci.yml", "sites.csv", "accounts.csv",
            "bills.csv", "tariffs.csv", "weather.csv", "policy.toml", "findings.csv",
            "rerate.csv", "normalize.csv", "savings.csv", "report.html", "report.json",
            "report.txt", "example-report.html", ".gitattributes"} <= names


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_no_em_dash(path):
    assert EM_DASH not in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_unix_line_endings(path):
    assert b"\r" not in path.read_bytes()


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_no_email_addresses(path):
    assert not EMAIL.search(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", PUBLIC + SRC, ids=ids)
def test_no_local_paths(path):
    assert not LOCAL_PATH.search(path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_no_leftover_text_from_other_projects(path):
    text = path.read_text(encoding="utf-8").lower()
    for word in SKELETON:
        assert word.lower() not in text, word


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_no_real_utility_or_brand_names(path):
    text = path.read_text(encoding="utf-8").lower()
    for word in REAL:
        assert not re.search(rf"(?<![a-z0-9]){re.escape(word)}(?![a-z0-9])", text), word


@pytest.mark.parametrize("path", WORDING, ids=ids)
def test_no_overclaiming_words(path):
    text = path.read_text(encoding="utf-8").lower()
    for word in OVERCLAIM:
        assert not re.search(rf"\b{word}", text), word


@pytest.mark.parametrize("path", WORDING, ids=ids)
def test_guideline_14_is_always_in_the_style_of(path):
    text = " ".join(path.read_text(encoding="utf-8").split())
    for m in re.finditer("Guideline 14", text):
        assert "style of" in text[max(0, m.start() - 90):m.start()], text[m.start() - 90:m.end()]


def test_leftover_check_sees_the_words_it_looks_for():
    assert all(w.lower() in " ".join(SKELETON).lower() for w in ("attend" + "ance",
                                                                 "phar" + "m", "don" + "or"))


def test_local_path_regex_works():
    assert LOCAL_PATH.search("C:" + chr(92) + "x") and LOCAL_PATH.search("d:/x")
    assert LOCAL_PATH.search("/" + "home" + "/x")
    assert not LOCAL_PATH.search("https://github.com/chasebuilds/utility-audit")
    assert not LOCAL_PATH.search("UA003: 31 days with no bill")


def test_email_regex_works():
    assert EMAIL.search("someone" + "@" + "example.org")
    assert not EMAIL.search("A0101+A0102")


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_no_builtin_hash_or_global_seed(path):
    text = path.read_text(encoding="utf-8")
    assert "hash" + "(" not in text and "random.seed(" not in text


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_stdlib_only_imports(path):
    allowed = set(sys.stdlib_module_names) | {"utility_audit", "__future__"}
    for m in re.finditer(r"^\s*(?:from|import)\s+([A-Za-z_]\w*)", path.read_text(
            encoding="utf-8"), re.M):
        assert m.group(1) in allowed, m.group(1)


@pytest.mark.parametrize("path", [p for p in SRC if p.name not in ("__init__.py", "__main__.py",
                                                                  "_style.py")],
                         ids=lambda p: p.name)
def test_source_is_typed_with_future_annotations(path):
    assert "from __future__ import annotations" in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", SRC, ids=lambda p: p.name)
def test_source_has_a_docstring_or_is_tiny(path):
    text = path.read_text(encoding="utf-8")
    assert text.startswith('"""') or len(text) < 100


@pytest.mark.parametrize("path", [p for p in SRC if p.name != "html_report.py"],
                         ids=lambda p: p.name)
def test_no_floats_in_logic(path):
    """Money is integer cents and rates and fits are fractions; floats appear only to place
    SVG marks in html_report.py."""
    text = path.read_text(encoding="utf-8")
    assert "float(" not in text and "import math" not in text and "/ 100." not in text
    if "from math import" in text:
        assert path.name == "stats.py" and "from math import isqrt" in text


def test_square_root_is_integer_only():
    text = (ROOT / "src" / "utility_audit" / "stats.py").read_text(encoding="utf-8")
    assert "isqrt(" in text and "** 0.5" not in text and "sqrt(" not in text.replace(
        "isqrt(", "")


def test_generator_uses_an_explicit_seeded_random_and_no_clock():
    text = (ROOT / "src" / "utility_audit" / "demo.py").read_text(encoding="utf-8")
    assert "random.Random(seed)" in text
    for s in ("import time", "datetime.now", "today(", "import math", "gauss(", "expovariate",
              "uniform("):
        assert s not in text, s


def test_outputs_are_written_with_lf():
    for name in ("demo.py", "cli.py"):
        text = (ROOT / "src" / "utility_audit" / name).read_text(encoding="utf-8")
        assert 'newline="\\n"' in text


def test_gitattributes_pins_lf():
    text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    for s in ("* text=auto eol=lf", "*.csv text eol=lf", "*.html text eol=lf", "*.png binary"):
        assert s in text, s


def _rows(name):
    with (ROOT / "examples" / "demo" / name).open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


@pytest.mark.parametrize("name,col,pattern", [
    ("sites.csv", "site", r"S\d{2}"), ("accounts.csv", "site", r"S\d{2}"),
    ("accounts.csv", "account", r"A\d{4}"), ("bills.csv", "account", r"A\d{4}"),
    ("accounts.csv", "utility", r"Example (Electric Co-op|Gas Utility|Water District)"),
    ("tariffs.csv", "utility", r"Example (Electric Co-op|Gas Utility|Water District)"),
    ("tariffs.csv", "rate_schedule", r"(ELEC|GAS|WATER)-[A-Z]"),
    ("out/findings.csv", "site", r"S\d{2}"), ("out/savings.csv", "account", r"A\d{4}")])
def test_demo_ids_are_synthetic(name, col, pattern):
    rows = _rows(name)
    assert rows and all(re.fullmatch(pattern, r[col]) for r in rows), name


def test_demo_site_names_are_generic():
    for r in _rows("sites.csv"):
        assert re.fullmatch(r"(Main|North|Branch)? ?[A-Z]?[a-z ]+", r["name"]), r["name"]


@pytest.mark.parametrize("name", ["sites.csv", "accounts.csv", "bills.csv", "tariffs.csv",
                                  "weather.csv"])
def test_demo_has_no_identifying_columns(name):
    head = (ROOT / "examples" / "demo" / name).read_text(encoding="utf-8").splitlines()[0]
    cols = head.lower().split(",")
    for word in ("address", "street", "city", "zip", "phone", "email", "contact", "owner",
                 "latitude", "longitude", "station", "tax_id", "card", "bank"):
        assert not any(word in c for c in cols), (name, word)


@pytest.mark.parametrize("name,cols", [
    ("bills.csv", ("energy_cents", "demand_cents", "fixed_cents", "tax_cents", "fees_cents",
                   "late_fee_cents", "credit_cents", "total_cents")),
    ("tariffs.csv", ("fixed_cents", "demand_cents_per_kw")),
    ("out/findings.csv", ("cents",)), ("out/savings.csv", ("cents",)),
    ("out/rerate.csv", ("billed_cents", "rerated_cents", "difference_cents"))])
def test_money_columns_are_integer_cents(name, cols):
    rows = _rows(name)
    assert rows and set(cols) <= set(rows[0])
    for r in rows:
        for c in cols:
            assert r[c] == "" or re.fullmatch(r"-?\d+", r[c]), (name, c, r[c])


def test_readme_says_synthetic_plainly():
    text = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert "All data in this repository is synthetic" in text
    for s in ("no real utility, tariff, site or city", "modeled on common utility bill audit "
              "and energy management practice", "not an energy audit", "not engineering or "
              "legal advice", "not proof of an overcharge"):
        assert s.lower() in text.lower(), s


@pytest.fixture(scope="module")
def pyproject():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_pyproject_script_and_python(pyproject):
    assert pyproject["project"]["scripts"]["utility-audit"] == "utility_audit.cli:main"
    assert pyproject["project"]["requires-python"] == ">=3.11"
    assert pyproject["project"]["dependencies"] == []
    assert pyproject["build-system"]["build-backend"] == "setuptools.build_meta"


def test_pyproject_identity_matches_this_domain(pyproject):
    proj = pyproject["project"]
    assert proj["authors"] == [{"name": "chasebuilds"}] and proj["name"] == "utility-audit"
    assert proj["urls"]["Homepage"] == "https://github.com/chasebuilds/utility-audit"
    about = " ".join([proj["description"], *proj["keywords"]]).lower()
    for w in ("utility bill", "electric", "gas", "water", "tariff", "demand ratchet",
              "weather-normalized", "degree-day", "in the style of ashrae guideline 14",
              "energy use intensity", "synthetic", "not an energy audit",
              "not engineering or legal advice"):
        assert w in about, w
    for w in ("don" + "or", "reten" + "tion", "lyb" + "unt", "attend" + "ance",
              "phar" + "macy", "par-" + "level", "fundrais" + "ing", "nonpro" + "fit",
              "hospital", "inventory", "freight"):
        assert w not in about, w


def test_pyproject_keywords(pyproject):
    kw = pyproject["project"]["keywords"]
    assert {"utility-bills", "bill-audit", "energy-management", "weather-normalization",
            "degree-days", "tariff"} <= set(kw)


def test_pytest_and_ruff_config(pyproject):
    assert pyproject["tool"]["pytest"]["ini_options"]["pythonpath"] == ["src"]
    assert {"build", "dist"} <= set(pyproject["tool"]["ruff"]["extend-exclude"])


def test_license_text():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License") and "Copyright (c) 2026 chasebuilds" in text


def test_ci_workflow():
    ci = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    for s in ("ubuntu-latest", "windows-latest", '"3.11"', '"3.14"', "actions/checkout@v7",
              "actions/setup-python@v7", "contents: read", "ruff check .", "pytest"):
        assert s in ci, s


def test_gitignore_covers_caches():
    text = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for s in (".venv/", "__pycache__/", ".pytest_cache/", ".ruff_cache/", "*.egg-info/"):
        assert s in text


def test_version_matches(pyproject):
    from utility_audit import __version__

    assert pyproject["project"]["version"] == __version__


def test_all_source_modules_present():
    assert {p.name for p in SRC} == {
        "__init__.py", "__main__.py", "_style.py", "analysis.py", "cli.py", "dates.py",
        "demo.py", "fit.py", "html_report.py", "loader.py", "model.py", "policy.py",
        "reports.py", "rules.py", "stats.py", "tariff.py", "weather.py"}


def test_readme_urls_are_allowlisted():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    for url in re.findall(r"https?://[^\s)\]>\"'`]+", text):
        assert url.startswith(("https://github.com/chasebuilds/", "https://img.shields.io/",
                               "https://chasebuilds.github.io/")), url


@pytest.mark.parametrize("path", PUBLIC, ids=ids)
def test_public_file_urls_are_allowlisted(path):
    for url in re.findall(r"https?://[^\s)\]>\"'`<]+", path.read_text(encoding="utf-8")):
        assert url.startswith(("https://github.com/chasebuilds/", "https://img.shields.io/",
                               "https://chasebuilds.github.io/", "http://www.w3.org/2000/svg"
                               )), url


@pytest.mark.parametrize("path", FILES, ids=ids)
def test_no_long_hex_or_base64_blobs(path):
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".html":
        text = re.sub(r"#[0-9a-fA-F]{3,8}", "", text)
    assert not re.search(r"\b[0-9a-fA-F]{32,}\b", text)
    assert not re.search(r"[A-Za-z0-9+/]{40,}={0,2}", text.replace("-", " ").replace("_", " "))
