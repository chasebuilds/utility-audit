"""Read the input CSVs and keep every row that can be read.

All five files are required: sites.csv, accounts.csv, bills.csv, tariffs.csv and
weather.csv. A file that is missing or lacks a column stops the run. A row that cannot be
read (a blank required field, an unreadable date or number, an unknown commodity, a bill for
an account that is not in accounts.csv, a repeated id) becomes a Problem (file, line, text)
and is left out; `validate` lists them. Rows that can be read but look wrong as bills (a
duplicate period, a charge that does not match the tariff) are not problems here: the audit
rules UA001 to UA012 find those.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from pathlib import Path

from utility_audit.dates import ParseError, parse_date
from utility_audit.model import (
    COLUMNS,
    FILES,
    READ_TYPES,
    UNITS,
    Account,
    Bill,
    Dataset,
    Problem,
    Site,
    Tariff,
)

_INT = re.compile(r"-?\d{1,13}")


class InputError(ValueError):
    """An input file is missing, unreadable or lacks required columns."""


class _Bad(ValueError):
    pass


def _rows(name: str, text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    have = [h.strip() for h in (reader.fieldnames or [])]
    missing = [c for c in COLUMNS[name] if c not in have]
    if missing:
        raise InputError(f"{FILES[name]} is missing column {missing[0]}")
    reader.fieldnames = have
    return [{k: (v or "").strip() for k, v in r.items() if k is not None} for r in reader]


def _need(r: dict[str, str], *keys: str) -> None:
    for k in keys:
        if not r.get(k):
            raise _Bad(f"{k} is blank")


def _date(r: dict[str, str], key: str) -> date:
    try:
        return parse_date(r[key])
    except ParseError as e:
        raise _Bad(f"{key}: {e}") from e


def _int(r: dict[str, str], key: str, lo: int, hi: int = 10 ** 13, what: str = "") -> int:
    v = r[key]
    if not _INT.fullmatch(v):
        raise _Bad(f"{key} {v!r} must be a whole number{what}")
    n = int(v)
    if not lo <= n <= hi:
        raise _Bad(f"{key} {n} is outside {lo} to {hi}")
    return n


def _cents(r: dict[str, str], key: str, lo: int = 0) -> int:
    return _int(r, key, lo, what=" of cents, such as 2500 for $25")


def _ints(text: str, key: str) -> tuple[int, ...]:
    if not text:
        return ()
    parts = text.split(";")
    if not all(_INT.fullmatch(p.strip()) for p in parts):
        raise _Bad(f"{key} {text!r} must be whole numbers separated by ;")
    return tuple(int(p) for p in parts)


def _tariffs(rows: list[dict[str, str]], ds: Dataset) -> None:
    seen: set[tuple[str, date]] = set()
    for n, r in enumerate(rows, start=2):
        try:
            _need(r, "rate_schedule", "commodity", "utility", "effective", "fixed_cents",
                  "block_rates_mc", "demand_cents_per_kw", "ratchet_pct", "ratchet_months",
                  "tax_bp")
            if r["commodity"] not in UNITS:
                raise _Bad(f"commodity {r['commodity']!r} is not one of {', '.join(UNITS)}")
            limits = _ints(r["block_limits"], "block_limits")
            rates = _ints(r["block_rates_mc"], "block_rates_mc")
            if any(x <= 0 for x in limits) or list(limits) != sorted(set(limits)):
                raise _Bad("block_limits must be positive and strictly increasing")
            if len(rates) != len(limits) + 1 or any(x < 0 for x in rates):
                raise _Bad("block_rates_mc needs one rate per block (one more than the "
                           "limits), none negative")
            t = Tariff(n, r["rate_schedule"], r["commodity"], r["utility"],
                       _date(r, "effective"), _cents(r, "fixed_cents"), limits, rates,
                       _cents(r, "demand_cents_per_kw"), _int(r, "ratchet_pct", 0, 100),
                       _int(r, "ratchet_months", 0, 36), _int(r, "tax_bp", 0, 10000))
            if (t.schedule, t.effective) in seen:
                raise _Bad(f"rate_schedule {t.schedule} already has a version effective "
                           f"{t.effective}")
            have = ds.tariffs.get(t.schedule)
            if have and have[0].commodity != t.commodity:
                raise _Bad(f"rate_schedule {t.schedule} is {have[0].commodity} elsewhere")
        except _Bad as e:
            ds.problems.append(Problem(FILES["tariffs"], n, str(e)))
            continue
        seen.add((t.schedule, t.effective))
        ds.tariffs.setdefault(t.schedule, []).append(t)
    for versions in ds.tariffs.values():
        versions.sort(key=lambda v: v.effective)


def _sites(rows: list[dict[str, str]], ds: Dataset) -> None:
    for n, r in enumerate(rows, start=2):
        try:
            _need(r, "site", "name", "type", "floor_area_sqft")
            if r["site"] in ds.sites:
                raise _Bad(f"site {r['site']} is repeated")
            accts = tuple(a.strip() for a in r["accounts"].split(";") if a.strip())
            s = Site(n, r["site"], r["name"], r["type"], _int(r, "floor_area_sqft", 1),
                     accts)
        except _Bad as e:
            ds.problems.append(Problem(FILES["sites"], n, str(e)))
            continue
        ds.sites[s.site] = s


def _accounts(rows: list[dict[str, str]], ds: Dataset) -> None:
    for n, r in enumerate(rows, start=2):
        try:
            _need(r, "account", "site", "commodity", "utility", "meter", "rate_schedule",
                  "multiplier", "tax_exempt")
            if r["account"] in ds.accounts:
                raise _Bad(f"account {r['account']} is repeated")
            if r["commodity"] not in UNITS:
                raise _Bad(f"commodity {r['commodity']!r} is not one of {', '.join(UNITS)}")
            if r["site"] not in ds.sites:
                raise _Bad(f"site {r['site']} is not in sites.csv")
            versions = ds.tariffs.get(r["rate_schedule"])
            if not versions:
                raise _Bad(f"rate_schedule {r['rate_schedule']} is not in tariffs.csv")
            if versions[0].commodity != r["commodity"]:
                raise _Bad(f"rate_schedule {r['rate_schedule']} is for "
                           f"{versions[0].commodity}, not {r['commodity']}")
            if r["tax_exempt"] not in ("yes", "no"):
                raise _Bad("tax_exempt must be yes or no")
            a = Account(n, r["account"], r["site"], r["commodity"], r["utility"], r["meter"],
                        r["rate_schedule"], _int(r, "multiplier", 1, 100000),
                        r["tax_exempt"] == "yes",
                        _date(r, "closed_on") if r["closed_on"] else None)
        except _Bad as e:
            ds.problems.append(Problem(FILES["accounts"], n, str(e)))
            continue
        ds.accounts[a.account] = a
    for s in ds.sites.values():
        listed = set(s.accounts)
        actual = {a.account for a in ds.accounts.values() if a.site == s.site}
        for a in sorted(listed - actual):
            ds.problems.append(Problem(FILES["sites"], s.line,
                                       f"site {s.site} lists account {a}, which is not in "
                                       "accounts.csv for this site"))
        for a in sorted(actual - listed):
            ds.problems.append(Problem(FILES["sites"], s.line,
                                       f"site {s.site} does not list its account {a}"))


def _bills(rows: list[dict[str, str]], ds: Dataset) -> None:
    seen: set[str] = set()
    for n, r in enumerate(rows, start=2):
        try:
            _need(r, "bill_id", "account", "period_start", "period_end", "read_type", "usage",
                  "units", "multiplier", "energy_cents", "demand_cents", "fixed_cents",
                  "tax_cents", "fees_cents", "late_fee_cents", "credit_cents", "total_cents")
            if r["bill_id"] in seen:
                raise _Bad(f"bill_id {r['bill_id']} is repeated")
            if r["account"] not in ds.accounts:
                raise _Bad(f"account {r['account']} is not in accounts.csv")
            start, end = _date(r, "period_start"), _date(r, "period_end")
            if end < start:
                raise _Bad("period_end is before period_start")
            if r["read_type"] not in READ_TYPES:
                raise _Bad(f"read_type {r['read_type']!r} is not actual or estimated")
            b = Bill(n, r["bill_id"], r["account"], start, end, r["read_type"],
                     _int(r, "usage", 0), r["units"], _int(r, "multiplier", 1, 100000),
                     _int(r, "demand_kw", 0) if r["demand_kw"] else None,
                     _cents(r, "energy_cents", -10 ** 12), _cents(r, "demand_cents"),
                     _cents(r, "fixed_cents"), _cents(r, "tax_cents"),
                     _cents(r, "fees_cents", -10 ** 12), _cents(r, "late_fee_cents"),
                     _cents(r, "credit_cents"), _cents(r, "total_cents", -10 ** 12))
        except _Bad as e:
            ds.problems.append(Problem(FILES["bills"], n, str(e)))
            continue
        seen.add(b.bill_id)
        ds.bills.append(b)
    ds.bills.sort(key=lambda b: (b.account, b.start, b.end, b.bill_id))


def _weather(rows: list[dict[str, str]], ds: Dataset) -> None:
    for n, r in enumerate(rows, start=2):
        try:
            _need(r, "date", "temp_f")
            d = _date(r, "date")
            if d in ds.weather:
                raise _Bad(f"date {d} is repeated")
            ds.weather[d] = _int(r, "temp_f", -60, 130, " of degrees Fahrenheit")
        except _Bad as e:
            ds.problems.append(Problem(FILES["weather"], n, str(e)))


def load_text(texts: dict[str, str]) -> Dataset:
    """Load from file contents keyed sites, accounts, bills, tariffs and weather."""
    missing = [k for k in COLUMNS if k not in texts]
    if missing:
        raise InputError(f"{FILES[missing[0]]} is missing")
    parsed = {k: _rows(k, texts[k]) for k in COLUMNS}
    ds = Dataset()
    _tariffs(parsed["tariffs"], ds)
    _sites(parsed["sites"], ds)
    _accounts(parsed["accounts"], ds)
    _bills(parsed["bills"], ds)
    _weather(parsed["weather"], ds)
    ds.problems.sort(key=lambda p: (list(FILES.values()).index(p.file), p.line, p.text))
    return ds


def load(folder: str | Path) -> Dataset:
    root = Path(folder)
    if not root.is_dir():
        raise InputError(f"{folder} is not a folder")
    texts = {}
    for k, name in FILES.items():
        p = root / name
        if not p.is_file():
            raise InputError(f"{name} is missing from {folder}")
        try:
            texts[k] = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as e:
            raise InputError(f"cannot read {name}: {e}") from e
    return load_text(texts)
