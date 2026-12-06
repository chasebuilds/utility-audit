"""Text, JSON and CSV output, and the plain-language story lines shared with the HTML."""

from __future__ import annotations

import csv
import io
import json
from fractions import Fraction
from typing import Any

from utility_audit import __version__
from utility_audit.analysis import CATEGORIES, AccountResult, Analysis
from utility_audit.dates import fy_label
from utility_audit.fit import Fit
from utility_audit.model import UNITS, Problem
from utility_audit.rules import RULES
from utility_audit.stats import money, show

NOTE = ("All data is synthetic. Modeled on common utility bill audit and energy management "
        "practice; not an energy audit, not engineering or legal advice.")
CAVEAT = ("A finding is an item to check with the utility, not proof of an overcharge. The "
          "utility may have a reason the bills alone do not show, such as a rider, a "
          "correction or a meter change. Ask before you dispute.")
FINDING_COLUMNS = ("rule", "site", "account", "bill_id", "period_end", "cents", "detail")
RERATE_COLUMNS = ("bill_id", "site", "account", "commodity", "rate_schedule", "version",
                  "period_start", "period_end", "days", "read_type", "usage", "units",
                  "metered_kw", "billed_kw", "ratchet", "billed_cents", "rerated_cents",
                  "difference_cents", "status", "finding")
NORMALIZE_COLUMNS = ("account", "site", "commodity", "unit", "fit", "model", "heat_base_f",
                     "cool_base_f", "bills", "base_per_day", "heat_slope", "cool_slope",
                     "r2_pct", "cv_rmse_pct", "trusted", "normalized_annual", "change_pct")
SAVINGS_COLUMNS = ("rank", "category", "site", "account", "rule", "bill_id", "cents", "item",
                   "reason")


def _write(cols: tuple[str, ...], rows: list[list[Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()


def _n(n: int, word: str) -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def _signed(text: str) -> str:
    return text if text.startswith("-") or text == "0" else "+" + text


def _per(commodity: str) -> str:
    return "cents per kWh" if commodity == "electric" else (
        f"per {UNITS[commodity][:-1] if commodity == 'gas' else UNITS[commodity]}")


def _price(commodity: str, per_unit: Fraction) -> str:
    return show(per_unit, 2) if commodity == "electric" else money(per_unit)


def unit_price(commodity: str, per_unit: Fraction) -> str:
    """Electricity in cents per kWh, gas and water in dollars per unit."""
    return f"{_price(commodity, per_unit)} {_per(commodity)}"


def story_lines(an: Analysis) -> list[str]:
    s, out = an.story, []
    sc = s.get("scope")
    if sc:
        by = ", ".join(f"{c} {v}" for c, v in sc["by"].items())
        out.append(f"Across {_n(sc['sites'], 'site')} and {_n(sc['accounts'], 'account')}, "
                   f"{sc['bills']:,} bills ending {sc['first']} to {sc['last']} came to "
                   f"{sc['total']}: {by}.")
    r = s.get("rerate")
    if r:
        tail = (f"; {r['over']} of them overcharged, by {r['over_cents']} in all" if r["over"]
                else "; none of them overcharged")
        out.append(f"Re-rating {r['rerated']:,} kept bills against their tariffs found "
                   f"{r['off']} off by more than the tolerance{tail}." if r["off"] else
                   f"Re-rating {r['rerated']:,} kept bills against their tariffs found none "
                   "off by more than the tolerance.")
    f = s.get("refund")
    if f:
        top = f["top"]
        out.append(f"Refund candidates from billing errors come to {f['cents']} across "
                   f"{_n(f['n'], 'item')} ({', '.join(f['rules'])}); the largest: "
                   f"{top['item'].lower()} on {top['account']}, {money(top['cents'])}.")
    d = s.get("demand")
    if d:
        tail = (f" Through the demand ratchet it added {d['carry']} to the demand charges "
                f"of {_n(d['carry_bills'], 'later bill')}." if d["carry_bills"] else "")
        out.append(f"A demand spike at {d['site']} ({d['account']}) in {d['month']}: "
                   f"{d['text']}.{tail}")
    ft = s.get("fits")
    if ft:
        line = (f"{ft['trusted']} of {ft['n']} accounts have a trusted baseline weather fit "
                f"(CV(RMSE) at most {ft['max_cv']}%)")
        if "best" in ft:
            acct, com, r2, label = ft["best"]
            line += (f"; {ft['weather']} use a weather term, the strongest {acct} {com} "
                     f"({label}, R squared {r2}%)")
        if "worst" in ft:
            line += f"; the loosest trusted fit is {ft['worst'][0]} at {ft['worst'][1]}%"
        out.append(line + ".")
    nz = s.get("normalized")
    if nz:
        out.append(f"Weather-normalized annual use, baseline year against the latest 12 "
                   f"bills, moved between {_signed(nz['down'][2])}% ({nz['down'][0]} "
                   f"{nz['down'][1]}) and {_signed(nz['up'][2])}% ({nz['up'][0]} "
                   f"{nz['up'][1]}) across {_n(nz['n'], 'account')}.")
    sp = s.get("spikes")
    if sp:
        out.append(f"{_n(sp['n'], 'bill')} used more than {sp['pct']}% above expectation; the "
                   f"largest, {sp['account']} {sp['commodity']} at {sp['site']} in "
                   f"{sp['month']}, was {sp['times']} times expected. The excess cost about "
                   f"{sp['cents']} in energy charges.")
    e = s.get("eui")
    if e:
        out.append(f"In {e['fy']}, energy use intensity ranged from {e['lo'][2]} kBtu per sq "
                   f"ft ({e['lo'][0]}, {e['lo'][1]}) to {e['hi'][2]} ({e['hi'][0]}, "
                   f"{e['hi'][1]}).")
    u = s.get("unit_cost")
    if u:
        parts = [f"{_price(c, a)} to {_price(c, b)} {_per(c)}" for c, _, a, b in u["moves"]]
        out.append(f"From {u['first']} to {u['last']}, cost per unit went from "
                   + ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]
                   + ".")
    rv = s.get("review")
    if rv:
        top = rv["top"]
        out.append(f"Rate review: {_n(rv['n'], 'account')} would have cost less on another "
                   f"schedule over the last {an.policy.review_bills} bills; the largest is "
                   f"{top['account']}, {money(top['cents'])} less on "
                   f"{top['item'][8:-1]}, if the account is eligible.")
    h = s.get("habits")
    if h:
        bits = []
        if h["est"]:
            bits.append(f"{_n(h['est'], 'run')} of estimated reads")
        if h["late"]:
            bits.append(f"{_n(h['late'], 'late fee')} ({h['late_cents']})")
        out.append(" and ".join(bits) + " are habits worth fixing: ask for actual reads and "
                   "pay on time.")
    fd = s.get("findings")
    if fd:
        out.append(f"{_n(fd['n'], 'finding')} across {_n(fd['rules'], 'rule')}; "
                   f"{_n(fd['left_out'], 'bill')} left out of the numbers (duplicates and "
                   "bills after an account closed).")
    return out


def findings_csv(an: Analysis) -> str:
    return _write(FINDING_COLUMNS, [[f.rule, f.site, f.account, f.bill_id, f.period_end,
                                     f.cents, f.text] for f in an.findings])


def rerate_csv(an: Analysis) -> str:
    rows = []
    for br in sorted(an.bills, key=lambda br: (br.account.account, br.bill.start,
                                               br.bill.bill_id)):
        b, r, v = br.bill, br.rated, br.version
        exp = br.rated_compare()
        if br.left_out:
            status = "left out"
        elif exp is None:
            status = "no tariff"
        else:
            status = "off" if br.finding and br.finding.rule == "UA001" else "ok"
        rows.append([b.bill_id, br.account.site, br.account.account, br.account.commodity,
                     br.account.rate_schedule, v.effective if v else "", b.start, b.end,
                     b.days, b.read_type, b.usage, b.units,
                     "" if b.demand_kw is None else b.demand_kw,
                     show(r.billed_kw, 2) if r and v and v.demand_rate else "",
                     ("yes" if r.ratchet else "no") if r and v and v.demand_rate else "",
                     br.billed_compare(), "" if exp is None else exp,
                     "" if exp is None else br.billed_compare() - exp, status,
                     br.finding.rule if br.finding else ""])
    return _write(RERATE_COLUMNS, rows)


def _fit_row(res: AccountResult, which: str, f: Fit | None) -> list[Any]:
    a = res.account
    nac = res.nac_baseline if which == "baseline" else res.nac_latest
    change = res.change if which == "latest" else None
    if f is None:
        return [a.account, a.site, a.commodity, a.unit, which, "", "", "", "", "", "", "", "",
                "", "no", "", ""]
    return [a.account, a.site, a.commodity, a.unit, which, f.label(),
            "" if f.heat_base is None else f.heat_base,
            "" if f.cool_base is None else f.cool_base, f.n, show(f.b0, 4),
            show(f.bh, 4) if f.heat_base is not None else "",
            show(f.bc, 4) if f.cool_base is not None else "",
            "" if f.r2_shown is None else show(f.r2_shown * 100, 1),
            show(f.cv * 100, 1), "yes" if f.trusted else "no",
            "" if nac is None else show(nac, 0),
            "" if change is None else show(change * 100, 1)]


def normalize_csv(an: Analysis) -> str:
    rows = []
    for aid in sorted(an.accounts):
        res = an.accounts[aid]
        rows.append(_fit_row(res, "baseline", res.baseline))
        rows.append(_fit_row(res, "latest", res.latest))
    return _write(NORMALIZE_COLUMNS, rows)


def savings_csv(an: Analysis) -> str:
    return _write(SAVINGS_COLUMNS, [[i, r["category"], r["site"], r["account"], r["rule"],
                                     r["bill_id"], r["cents"], r["item"], r["reason"]]
                                    for i, r in enumerate(an.savings, start=1)])


def problems_csv(problems: list[Problem]) -> str:
    return _write(("file", "line", "problem"), [[p.file, p.line, p.text] for p in problems])


def _fit_dict(f: Fit | None) -> dict[str, Any] | None:
    if f is None:
        return None
    return {"model": f.label(), "heat_base_f": f.heat_base, "cool_base_f": f.cool_base,
            "bills": f.n, "base_per_day": f.b0, "heat_slope": f.bh, "cool_slope": f.bc,
            "r2_pct": None if f.r2_shown is None else f.r2_shown * 100,
            "cv_rmse_pct": f.cv * 100, "trusted": f.trusted}


def to_dict(an: Analysis) -> dict[str, Any]:
    t = an.totals
    return {
        "tool": f"utility-audit {__version__}", "note": NOTE, "caveat": CAVEAT,
        "policy": an.policy.name, "totals": t, "story": story_lines(an),
        "findings": [{"rule": f.rule, "site": f.site, "account": f.account,
                      "bill_id": f.bill_id, "period_end": str(f.period_end),
                      "cents": f.cents, "detail": f.text} for f in an.findings],
        "accounts": [{"account": a, "site": r.account.site, "commodity": r.account.commodity,
                      "rate_schedule": r.account.rate_schedule,
                      "baseline": _fit_dict(r.baseline), "latest": _fit_dict(r.latest),
                      "normalized_baseline": r.nac_baseline,
                      "normalized_latest": r.nac_latest,
                      "change_pct": None if r.change is None else r.change * 100}
                     for a, r in sorted(an.accounts.items())],
        "eui": [{**{k: v for k, v in e.items() if k != "fy"}, "fy": fy_label(e["fy"])}
                for e in an.eui],
        "costs": [{**{k: v for k, v in c.items() if k != "fy"}, "fy": fy_label(c["fy"])}
                  for c in an.costs],
        "unit_costs": [{**{k: v for k, v in u.items() if k != "fy"}, "fy": fy_label(u["fy"])}
                       for u in an.unit_costs],
        "savings": an.savings,
        "problems": [{"file": p.file, "line": p.line, "problem": p.text}
                     for p in an.ds.problems],
    }


def _jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_jsonable(x) for x in v]
    if isinstance(v, Fraction):
        return show(v, 4).replace(",", "")
    return v


def to_json(an: Analysis) -> str:
    return json.dumps(_jsonable(to_dict(an)), indent=1) + "\n"


def to_text(an: Analysis, top: int = 15) -> str:
    t = an.totals
    lines = [f"utility-audit {__version__}: {an.policy.name}", NOTE, "",
             f"Data: {t['sites']} sites, {t['accounts']} accounts, {t['bills']:,} bills "
             f"({t['left_out']} left out), periods {t['first']} to {t['last']}, fiscal years "
             f"{', '.join(t['fiscal_years'])}. {t['problems']} input problems, "
             f"{t['findings']} findings.", "", "What stands out:"]
    lines += [f"- {s}" for s in story_lines(an)]
    lines += ["", f"Caveat: {CAVEAT}", "", "Findings by rule:"]
    for r in RULES.values():
        lines.append(f"{r.id} {t['by_rule'][r.id]:>3}  {r.title} ({r.effect})")
    lines += ["", "Weather fits (baseline; latest; normalized change):"]
    for aid, res in sorted(an.accounts.items()):
        b, la = res.baseline, res.latest
        r2 = "n/a" if b is None or b.r2_shown is None else f"{show(b.r2_shown * 100, 1)}%"
        base = (f"{b.label()}, R2 {r2}, CV(RMSE) {show(b.cv * 100, 1)}%"
                f"{'' if b.trusted else ', not trusted'}") if b else "no fit"
        late = f"CV(RMSE) {show(la.cv * 100, 1)}%" if la else "no fit"
        ch = res.change
        lines.append(f"{aid} {res.account.commodity:<8} {base}; {late}; "
                     f"{'n/a' if ch is None else _signed(show(ch * 100, 1)) + '%'}")
    lines += ["", "Energy use intensity, kBtu per sq ft (" + ", ".join(
        fy_label(y) for y in an.fys) + "):"]
    for sid in sorted(an.ds.sites):
        vals = [show(e["eui"], 1) for e in an.eui if e["site"] == sid]
        lines.append(f"{sid} {an.ds.sites[sid].name}: {', '.join(vals)}")
    lines += ["", "Savings list by category (rate review items overlap, so its sum is not a "
                  "saving): " + ", ".join(
                      f"{c} {money(t['savings_cents'][c])} ({t['savings_n'][c]})"
                      for c in CATEGORIES),
              f"Top {min(top, len(an.savings))} of {len(an.savings)}:"]
    for i, r in enumerate(an.savings[:top], start=1):
        lines.append(f"{i:>3}. {money(r['cents']):>12} {r['category']:<11} {r['account']} "
                     f"{r['item']}")
    lines += ["", "Every finding:"]
    for f in an.findings:
        lines.append(f"{f.rule} {f.account} {f.period_end} {f.bill_id}: {f.text}")
    return "\n".join(lines) + "\n"
