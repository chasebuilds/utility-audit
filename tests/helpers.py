"""Small builders shared by the tests: a one-site world with clean, correctly rated monthly
bills, which a test then bends to trigger one rule.

Weather is a fixed pattern (no randomness). Accounts: A1 electric on ELEC (demand, 80%
ratchet), A2 gas on GAS, A3 water on WATER. Bills are calendar months from July 2023, and
their charges come from the rating engine, so a clean series has no findings.
"""

import csv
import io
from dataclasses import replace
from datetime import date, timedelta

from utility_audit.analysis import analyze
from utility_audit.loader import load_text
from utility_audit.model import COLUMNS, Tariff
from utility_audit.policy import default_policy
from utility_audit.tariff import prior_demands, rate, version_on
from utility_audit.weather import cdd, hdd

POLICY = default_policy()
NORMALS = (34, 38, 46, 56, 65, 74, 79, 77, 70, 58, 47, 38)


def temp(d):
    return NORMALS[d.month - 1] + (d.day * 7 + d.month * 3) % 9 - 4


WEATHER = {date(2023, 1, 1) + timedelta(i): temp(date(2023, 1, 1) + timedelta(i))
           for i in range(365 * 4)}


def csv_text(cols, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, "") for c in cols})
    return buf.getvalue()


def tariff(sched="ELEC", commodity="electric", eff="2020-01-01", fixed=2000, limits="1000",
           rates="10000;8000", demand=1000, rpct=80, rmonths=11, tax=500):
    return {"rate_schedule": sched, "commodity": commodity, "utility": "Example Co-op",
            "effective": eff, "fixed_cents": str(fixed), "block_limits": limits,
            "block_rates_mc": rates, "demand_cents_per_kw": str(demand),
            "ratchet_pct": str(rpct), "ratchet_months": str(rmonths), "tax_bp": str(tax)}


TARIFFS = [tariff(),
           tariff("GAS", "gas", limits="100", rates="100000;90000", demand=0, rpct=0,
                  rmonths=0, tax=400, fixed=1500),
           tariff("WATER", "water", limits="10;50", rates="500000;600000;700000", demand=0,
                  rpct=0, rmonths=0, tax=0, fixed=3000)]


def account(aid="A1", commodity="electric", sched="ELEC", site="S01", mult=1, exempt="no",
            closed=""):
    return {"account": aid, "site": site, "commodity": commodity, "utility": "Example Co-op",
            "meter": "M" + aid, "rate_schedule": sched, "multiplier": str(mult),
            "tax_exempt": exempt, "closed_on": closed}


ACCOUNTS = [account(), account("A2", "gas", "GAS"), account("A3", "water", "WATER")]
UNIT = {"electric": "kWh", "gas": "therms", "water": "kgal"}


def site(sid="S01", accounts=("A1", "A2", "A3"), area=10000, kind="office"):
    return {"site": sid, "name": "Test site", "type": kind, "floor_area_sqft": str(area),
            "accounts": ";".join(accounts)}


def month_end(y, m):
    return date(y + (m == 12), m % 12 + 1, 1) - timedelta(1)


def truth(commodity, start, end):
    days = [start + timedelta(i) for i in range((end - start).days + 1)]
    ts = [WEATHER[d] for d in days]
    if commodity == "electric":
        return 300 * len(ts) + 10 * sum(cdd(t, 65) for t in ts), 20 + sum(
            cdd(t, 65) for t in ts) // len(ts)
    if commodity == "gas":
        return 2 * len(ts) + sum(hdd(t, 60) for t in ts) // 2, None
    return len(ts), None


def periods(n=24, y=2023, m=7):
    out = []
    for _ in range(n):
        out.append((date(y, m, 1), month_end(y, m)))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def bills(aid="A1", commodity="electric", n=24, mult=1):
    rows = []
    for i, (s, e) in enumerate(periods(n)):
        use, kw = truth(commodity, s, e)
        rows.append({"bill_id": f"{aid}-{i:03d}", "account": aid, "period_start": str(s),
                     "period_end": str(e), "read_type": "actual", "usage": use,
                     "units": UNIT[commodity], "multiplier": str(mult),
                     "demand_kw": "" if kw is None else kw, "fees_cents": 0,
                     "late_fee_cents": 0, "credit_cents": 0})
    return rows


def _versions(tariffs, sched):
    out = []
    for i, t in enumerate(tariffs):
        if t["rate_schedule"] != sched:
            continue
        y, m, d = (int(x) for x in t["effective"].split("-"))
        out.append(Tariff(i, sched, t["commodity"], t["utility"], date(y, m, d),
                          int(t["fixed_cents"]),
                          tuple(int(x) for x in t["block_limits"].split(";") if x),
                          tuple(int(x) for x in t["block_rates_mc"].split(";")),
                          int(t["demand_cents_per_kw"]), int(t["ratchet_pct"]),
                          int(t["ratchet_months"]), int(t["tax_bp"])))
    return sorted(out, key=lambda v: v.effective)


def charge(rows, sched="ELEC", exempt=False, tariffs=None, skip=()):
    """Fill in charges from the rating engine, in order, with the ratchet from earlier rows
    (rows whose bill_id is in skip are rated but left out of the ratchet history)."""
    vs = _versions(tariffs or TARIFFS, sched)
    history = []
    for r in rows:
        end = date(*(int(x) for x in r["period_end"].split("-")))
        v = version_on(vs, end)
        kw = int(r["demand_kw"]) if r.get("demand_kw", "") != "" else None
        rt = rate(v, int(r["usage"]), kw, prior_demands(history, end, v.ratchet_months),
                  exempt)
        r.update(energy_cents=rt.energy, demand_cents=rt.demand, fixed_cents=rt.fixed,
                 tax_cents=rt.tax)
        total(r)
        if r["bill_id"] not in skip:
            history.append((end, kw))
    return rows


def total(r):
    r["total_cents"] = (int(r["energy_cents"]) + int(r["demand_cents"]) + int(r["fixed_cents"])
                        + int(r["tax_cents"]) + int(r["fees_cents"]) + int(r["late_fee_cents"])
                        - int(r["credit_cents"]))
    return r


def clean(aid="A1", commodity="electric", sched="ELEC", n=24, exempt=False):
    return charge(bills(aid, commodity, n), sched, exempt)


def weather_rows(weather=None):
    w = WEATHER if weather is None else weather
    return [{"date": str(d), "temp_f": str(t)} for d, t in sorted(w.items())]


def texts(bill_rows=None, accounts=None, sites=None, tariffs=None, weather=None):
    accounts = ACCOUNTS if accounts is None else accounts
    sites = [site(accounts=[a["account"] for a in accounts])] if sites is None else sites
    return {"sites": csv_text(COLUMNS["sites"], sites),
            "accounts": csv_text(COLUMNS["accounts"], accounts),
            "bills": csv_text(COLUMNS["bills"], clean() if bill_rows is None else bill_rows),
            "tariffs": csv_text(COLUMNS["tariffs"], TARIFFS if tariffs is None else tariffs),
            "weather": csv_text(COLUMNS["weather"], weather_rows(weather))}


def ds(*a, **kw):
    return load_text(texts(*a, **kw))


def run(*a, policy=POLICY, **kw):
    return analyze(ds(*a, **kw), policy)


def rules_of(*a, **kw):
    return [f.rule for f in run(*a, **kw).findings]


def with_policy(**kw):
    return replace(POLICY, **kw)


def problems(*a, **kw):
    return [(p.file, p.text) for p in ds(*a, **kw).problems]
