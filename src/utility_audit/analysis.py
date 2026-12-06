"""The audit: re-rate every bill, run the rules, fit the weather models, and add up energy
use intensity, costs and the savings list.

Order of work for each account: bills sorted by period; bills for a closed account (UA012)
and duplicates (UA005) are left out; every kept bill is re-rated against the version of its
rate schedule in force on its last day, with demand ratchets taken from the account's earlier
kept bills; the baseline weather model is fit on the first baseline_bills usable bills; then
each kept bill gets at most one finding, the first rule in PRECEDENCE that applies. Money is
integer cents and every rate is a Fraction until it is printed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from typing import Any

from utility_audit.dates import fiscal_year, fy_label, month_index, month_label
from utility_audit.fit import Fit, Point, fit_points, normalized_annual
from utility_audit.model import COMMODITIES, UNITS, Account, Bill, Dataset, Tariff
from utility_audit.policy import Policy
from utility_audit.rules import PRECEDENCE, RULES
from utility_audit.stats import money, round_half_up, show
from utility_audit.tariff import Rated, prior_demands, rate, version_on
from utility_audit.weather import (
    DAYS_IN_MONTH,
    degree_days,
    normal_month_dd,
    period_temps,
)

CATEGORIES = ("refund", "avoidable", "rate review", "usage")
CATEGORY_NOTES = {
    "refund": "billing errors to raise with the utility; a refund or credit is possible, "
              "not certain",
    "avoidable": "fees that paying on time avoids; some utilities waive a first late fee",
    "rate review": "ask the utility whether a cheaper schedule applies, or manage peaks",
    "usage": "cost of usage above expectation; find the cause at the site",
}
DEMAND_WINDOW = 12
DEMAND_MIN_PRIOR = 10


@dataclass(frozen=True)
class Finding:
    rule: str
    site: str
    account: str
    bill_id: str
    period_end: date
    cents: int
    text: str


@dataclass
class BillResult:
    bill: Bill
    account: Account
    fy: int
    left_out: str = ""
    version: Tariff | None = None
    rated: Rated | None = None
    post_estimate: bool = False
    units_ok: bool = True
    hdd: dict[int, int] | None = None
    cdd: dict[int, int] | None = None
    expected: Fraction | None = None
    expected_how: str = ""
    finding: Finding | None = None
    period: str = "baseline"

    @property
    def kept(self) -> bool:
        return not self.left_out

    @property
    def usable(self) -> bool:
        """Usable for a weather fit: kept, an actual read that does not follow an estimate,
        the right units and multiplier, and weather for every day."""
        return (self.kept and self.bill.read_type == "actual" and not self.post_estimate
                and self.units_ok and self.hdd is not None)

    def billed_compare(self) -> int:
        return self.bill.tariff_part + (0 if self.account.tax_exempt else self.bill.tax)

    def rated_compare(self) -> int | None:
        if self.rated is None:
            return None
        return self.rated.tariff_part + (0 if self.account.tax_exempt else self.rated.tax)


@dataclass
class AccountResult:
    account: Account
    bills: list[BillResult]
    baseline: Fit | None = None
    latest: Fit | None = None
    nac_baseline: Fraction | None = None
    nac_latest: Fraction | None = None

    @property
    def change(self) -> Fraction | None:
        if self.nac_baseline and self.nac_latest is not None:
            return (self.nac_latest - self.nac_baseline) / self.nac_baseline
        return None


@dataclass
class Analysis:
    policy: Policy
    ds: Dataset
    bills: list[BillResult] = field(default_factory=list)
    accounts: dict[str, AccountResult] = field(default_factory=dict)
    findings: list[Finding] = field(default_factory=list)
    fys: list[int] = field(default_factory=list)
    eui: list[dict[str, Any]] = field(default_factory=list)
    costs: list[dict[str, Any]] = field(default_factory=list)
    unit_costs: list[dict[str, Any]] = field(default_factory=list)
    savings: list[dict[str, Any]] = field(default_factory=list)
    totals: dict[str, Any] = field(default_factory=dict)
    story: dict[str, Any] = field(default_factory=dict)
    chart: dict[str, Any] = field(default_factory=dict)


def _f(n: Fraction | int) -> str:
    return show(n, 0)


def _point(br: BillResult) -> Point:
    assert br.hdd is not None and br.cdd is not None
    return Point(br.bill.bill_id, br.bill.days, br.bill.usage, br.hdd, br.cdd)


def _fit(brs: list[BillResult], pol: Policy) -> Fit | None:
    if len(brs) < 3:
        return None
    return fit_points([_point(b) for b in brs], pol.heating_bases, pol.cooling_bases,
                      pol.min_bills, pol.max_cv_pct, pol.min_r2_pct)


def _streaks(brs: list[BillResult], n: int) -> dict[str, tuple[int, BillResult, BillResult]]:
    """Bill id -> (streak length, first estimated, last estimated) for every run of n or more
    estimated reads, keyed by the true-up bill after it (or the last estimated bill)."""
    out: dict[str, tuple[int, BillResult, BillResult]] = {}
    run: list[BillResult] = []
    for br in brs:
        if br.bill.read_type == "estimated":
            run.append(br)
            continue
        if len(run) >= n:
            out[br.bill.bill_id] = (len(run), run[0], run[-1])
        run = []
    if len(run) >= n:
        out[run[-1].bill.bill_id] = (len(run), run[0], run[-1])
    return out


def _check(br: BillResult, prev: BillResult | None, pol: Policy,
           streak: tuple[int, BillResult, BillResult] | None,
           demand_prior: list[int], spike_ok: bool = True) -> Finding | None:
    b, a = br.bill, br.account
    found: dict[str, tuple[int, str]] = {}
    unit = UNITS[a.commodity]
    if b.units != unit:
        art = "an" if a.commodity[0] in "aeiou" else "a"
        found["UA011"] = (0, f"usage is in {b.units}, but {art} {a.commodity} account bills "
                             f"in {unit}")
    elif b.multiplier != a.multiplier:
        found["UA011"] = (0, f"meter multiplier {b.multiplier} on the bill, {a.multiplier} on "
                             f"file: usage may be off by a factor of "
                             f"{show(Fraction(a.multiplier, b.multiplier), 2)}")
    if prev is not None:
        pb = prev.bill
        if b.start <= pb.end:
            days = (pb.end - b.start).days + 1
            found["UA004"] = (0, f"starts {b.start}, {days} day{'s' * (days != 1)} before the "
                                 f"previous bill ended on {pb.end}")
        gap = (b.start - pb.end).days - 1
        if gap > pol.gap_days:
            found["UA003"] = (0, f"{gap} days with no bill between {pb.end} and {b.start}")
    if "UA003" not in found and not pol.min_days <= b.days <= pol.max_days:
        found["UA003"] = (0, f"a {b.days}-day billing period, outside {pol.min_days} to "
                             f"{pol.max_days} days")
    if b.total != b.line_sum:
        d = b.total - b.line_sum
        found["UA002"] = (max(d, 0), f"total {money(b.total)}, line items add to "
                                     f"{money(b.line_sum)} ({'+' if d > 0 else ''}{money(d)})")
    exp = br.rated_compare()
    if exp is not None and br.version is not None:
        got = br.billed_compare()
        d = got - exp
        tol = max(Fraction(pol.tolerance_cents), Fraction(exp * pol.tolerance_bp, 10000))
        if abs(d) > tol:
            v = br.version
            what = (f"overcharge of {money(d)}" if d > 0 else
                    f"undercharge of {money(-d)}; the utility may back-bill it")
            found["UA001"] = (max(d, 0), f"billed {money(got)}, {v.schedule} effective "
                                         f"{v.effective} gives {money(exp)}: {what}")
    if a.tax_exempt and b.tax > 0:
        found["UA008"] = (b.tax, f"{money(b.tax)} tax on an account marked tax exempt")
    if b.late_fee > 0:
        found["UA007"] = (b.late_fee, f"late fee of {money(b.late_fee)}")
    if streak:
        n, first, last = streak
        tail = (f"; this true-up bill shows {_f(b.usage)} {unit}" if b.read_type == "actual"
                else "; no actual read yet")
        found["UA006"] = (0, f"{n} estimated reads in a row, {month_label(first.bill.end)} to "
                             f"{month_label(last.bill.end)}{tail}")
    rate_kw = br.version.demand_rate if br.version else 0
    if (b.demand_kw is not None and len(demand_prior) >= DEMAND_MIN_PRIOR and br.units_ok
            and b.demand_kw * 100 > max(demand_prior) * (100 + pol.demand_pct)):
        top = max(demand_prior)
        found["UA010"] = ((b.demand_kw - top) * rate_kw,
                          f"metered demand {b.demand_kw} kW, "
                          f"{show(Fraction(100 * (b.demand_kw - top), top), 1)}% above the "
                          f"previous 12-month peak of {top} kW")
    if (spike_ok and br.expected is not None and br.expected > 0 and b.read_type == "actual"
            and not br.post_estimate and br.units_ok
            and b.usage * 100 > br.expected * (100 + pol.usage_pct)):
        extra = b.usage - br.expected
        cents = round_half_up(extra * b.energy / b.usage) if b.usage else 0
        found["UA009"] = (cents, f"{_f(b.usage)} {unit} against an expected "
                                 f"{_f(br.expected)} ({br.expected_how}), "
                                 f"{show(Fraction(b.usage) / br.expected, 2)} times")
    for rid in PRECEDENCE:
        if rid in found:
            cents, text = found[rid]
            return Finding(rid, a.site, a.account, b.bill_id, b.end, cents, text)
    return None


def _account(acct: Account, bills: list[Bill], ds: Dataset, pol: Policy) -> AccountResult:
    brs = [BillResult(b, acct, fiscal_year(b.end, pol.start_month)) for b in bills]
    seen: set[tuple[date, date]] = set()
    for br in brs:
        b = br.bill
        if acct.closed_on is not None and b.start > acct.closed_on:
            br.left_out = "UA012"
            br.finding = Finding("UA012", acct.site, acct.account, b.bill_id, b.end, b.total,
                                 f"period starts {b.start}, after the account closed on "
                                 f"{acct.closed_on}; {money(b.total)} billed")
        elif (b.start, b.end) in seen:
            br.left_out = "UA005"
            br.finding = Finding("UA005", acct.site, acct.account, b.bill_id, b.end, b.total,
                                 f"same period {b.start} to {b.end} as an earlier bill; "
                                 f"{money(b.total)} billed again")
        else:
            seen.add((b.start, b.end))
    kept = [br for br in brs if br.kept]
    versions = ds.tariffs.get(acct.rate_schedule, [])
    history: list[tuple[date, int | None]] = []
    prev_est = False
    for br in kept:
        b = br.bill
        br.version = version_on(versions, b.end)
        if br.version:
            prior = prior_demands(history, b.end, br.version.ratchet_months)
            br.rated = rate(br.version, b.usage, b.demand_kw, prior, acct.tax_exempt)
        history.append((b.end, b.demand_kw))
        br.post_estimate = prev_est and b.read_type == "actual"
        prev_est = b.read_type == "estimated"
        br.units_ok = b.units == acct.unit and b.multiplier == acct.multiplier
        temps = period_temps(ds.weather, b.start, b.end)
        if temps is not None:
            br.hdd = {t: degree_days(temps, t, True)
                      for t in sorted({*pol.heating_bases, pol.base_f})}
            br.cdd = {t: degree_days(temps, t, False)
                      for t in sorted({*pol.cooling_bases, pol.base_f})}
    res = AccountResult(acct, brs)
    usable = [br for br in kept if br.usable]
    base = usable[:pol.baseline_bills]
    res.baseline = _fit(base, pol) if len(base) >= pol.min_bills else None
    base_end = base[-1].bill.end if len(base) == pol.baseline_bills else None
    by_month = {month_index(br.bill.end): br for br in usable}
    for br in kept:
        b = br.bill
        if base_end is None or b.end <= base_end:
            br.period = "baseline"
        else:
            br.period = "reporting"
        if res.baseline is not None and br.hdd is not None and br.cdd is not None:
            if res.baseline.trusted:
                br.expected = res.baseline.predict(b.days, br.hdd, br.cdd)
                br.expected_how = "weather model"
        if br.expected is None:
            last = by_month.get(month_index(b.end) - 12)
            if last is not None:
                br.expected = Fraction(last.bill.usage * b.days, last.bill.days)
                br.expected_how = "same month last year"
    streaks = _streaks(kept, pol.estimated_streak)
    hist: list[tuple[date, int | None]] = []
    prev: BillResult | None = None
    for br in kept:
        prior = prior_demands(hist, br.bill.end, DEMAND_WINDOW) if br.units_ok else []
        # Baseline bills built the weather model, so they are not checked against it.
        spike_ok = not (br.period == "baseline" and br.expected_how == "weather model")
        br.finding = _check(br, prev, pol, streaks.get(br.bill.bill_id), prior, spike_ok)
        if br.units_ok:
            hist.append((br.bill.end, br.bill.demand_kw))
        prev = br
    later = [br for br in usable if br.period == "reporting"
             and not (br.finding and br.finding.rule == "UA009")]
    latest = later[-pol.baseline_bills:]
    res.latest = _fit(latest, pol) if len(latest) >= pol.min_bills else None
    for which in ("baseline", "latest"):
        f = getattr(res, which)
        if f is not None and f.trusted:
            nh = normal_month_dd(ds.weather, f.heat_base, True) if f.heat_base else {}
            nc = normal_month_dd(ds.weather, f.cool_base, False) if f.cool_base else {}
            setattr(res, f"nac_{which}", normalized_annual(f, nh, nc, DAYS_IN_MONTH))
    return res


def _rate_review(res: AccountResult, ds: Dataset, pol: Policy) -> list[dict[str, Any]]:
    acct = res.account
    recent = [br for br in res.bills if br.kept and br.units_ok][-pol.review_bills:]
    if len(recent) < pol.review_bills or any(br.rated is None for br in recent):
        return []
    hist = [(br.bill.end, br.bill.demand_kw) for br in res.bills if br.kept]
    cur = sum(br.rated.with_tax for br in recent if br.rated)
    out = []
    for sched in sorted(ds.tariffs):
        vs = ds.tariffs[sched]
        if sched == acct.rate_schedule or vs[0].commodity != acct.commodity:
            continue
        alt = 0
        for br in recent:
            v = version_on(vs, br.bill.end)
            if v is None or (v.demand_rate and br.bill.demand_kw is None):
                alt = -1
                break
            prior = prior_demands([h for h in hist if h[0] < br.bill.end], br.bill.end,
                                  v.ratchet_months)
            alt += rate(v, br.bill.usage, br.bill.demand_kw, prior, acct.tax_exempt).with_tax
        saving = cur - alt
        if alt >= 0 and saving > 0 and saving * 100 >= pol.rate_review_min_pct * cur:
            out.append(_item("rate review", acct, "", "", saving,
                             f"Move to {sched}?",
                             f"the last {len(recent)} bills re-rated on {sched} come to "
                             f"{money(alt)} against {money(cur)} on {acct.rate_schedule} "
                             f"({show(Fraction(100 * saving, cur), 1)}% less), if the "
                             "account is eligible"))
    ratchet = 0
    for br in recent:
        r, b = br.rated, br.bill
        if r and r.ratchet and br.version:
            ratchet += round_half_up((r.billed_kw - (b.demand_kw or 0)) * br.version.demand_rate)
    if ratchet > 0:
        n = sum(1 for br in recent if br.rated and br.rated.ratchet)
        out.append(_item("rate review", acct, "", "", ratchet, "Demand ratchet charges",
                         f"{n} of the last {len(recent)} bills were billed on the ratchet "
                         f"(a share of an earlier peak) rather than metered demand; "
                         f"{money(ratchet)} above metered demand charges. Lower peaks, or ask "
                         "about ratchet relief"))
    return out


def ratchet_carry(res: AccountResult, bill_id: str) -> tuple[int, int]:
    """Extra demand charges on later bills that come from one bill's peak through the
    ratchet: each later bill re-rated with that peak replaced by the highest other metered
    demand in its window. Returns (cents, bills affected)."""
    kept = [br for br in res.bills if br.kept]
    spike = next((br for br in kept if br.bill.bill_id == bill_id), None)
    if spike is None:
        return 0, 0
    history: list[tuple[date, int | None]] = []
    cents = n = 0
    for br in kept:
        v, r = br.version, br.rated
        if br.bill.end > spike.bill.end and v and r and v.demand_rate:
            prior = prior_demands(history, br.bill.end, v.ratchet_months)
            without = prior_demands([h for h in history if h[0] != spike.bill.end],
                                    br.bill.end, v.ratchet_months)
            if len(prior) != len(without):
                alt = rate(v, br.bill.usage, br.bill.demand_kw, without, res.account.tax_exempt)
                d = r.demand - alt.demand
                if d > 0:
                    cents += d
                    n += 1
        history.append((br.bill.end, br.bill.demand_kw))
    return cents, n


def _item(cat: str, acct: Account, rule: str, bill_id: str, cents: int, item: str,
          reason: str) -> dict[str, Any]:
    return {"category": cat, "site": acct.site, "account": acct.account, "rule": rule,
            "bill_id": bill_id, "cents": cents, "item": item, "reason": reason}


SAVING_FROM_RULE = {"UA001": ("refund", "Overcharge against the tariff"),
                    "UA002": ("refund", "Total above the line items"),
                    "UA005": ("refund", "Duplicate bill"),
                    "UA008": ("refund", "Tax on an exempt account"),
                    "UA012": ("refund", "Bill after the account closed"),
                    "UA007": ("avoidable", "Late fee"),
                    "UA009": ("usage", "Usage above expectation"),
                    "UA010": ("usage", "Demand above the 12-month peak")}


def analyze(ds: Dataset, pol: Policy) -> Analysis:
    an = Analysis(pol, ds)
    by_acct: dict[str, list[Bill]] = {}
    for b in ds.bills:
        by_acct.setdefault(b.account, []).append(b)
    for aid in sorted(ds.accounts):
        res = _account(ds.accounts[aid], by_acct.get(aid, []), ds, pol)
        an.accounts[aid] = res
        an.bills.extend(res.bills)
    an.findings = sorted((br.finding for br in an.bills if br.finding),
                         key=lambda f: (f.rule, f.site, f.account, f.period_end, f.bill_id))
    an.fys = sorted({br.fy for br in an.bills})
    _rollups(an)
    _savings(an)
    _totals(an)
    return an


def _rollups(an: Analysis) -> None:
    pol, ds = an.policy, an.ds
    factor = {"electric": pol.kbtu_per_kwh, "gas": pol.kbtu_per_therm}
    for sid in sorted(ds.sites):
        s = ds.sites[sid]
        for fy in an.fys:
            brs = [br for br in an.bills if br.kept and br.account.site == sid and br.fy == fy]
            kbtu = sum((br.bill.usage * factor[br.account.commodity] for br in brs
                        if br.units_ok and br.account.commodity in factor), Fraction(0))
            by_c = {c: sum(br.bill.total for br in brs if br.account.commodity == c)
                    for c in COMMODITIES}
            an.eui.append({"site": sid, "name": s.name, "type": s.type, "fy": fy,
                           "sqft": s.floor_area, "kbtu": kbtu,
                           "eui": kbtu / s.floor_area, "bills": len(brs)})
            an.costs.append({"site": sid, "name": s.name, "fy": fy, **by_c,
                             "total": sum(by_c.values())})
    for c in COMMODITIES:
        for fy in an.fys:
            brs = [br for br in an.bills if br.kept and br.units_ok and br.fy == fy
                   and br.account.commodity == c]
            usage = sum(br.bill.usage for br in brs)
            cents = sum(br.bill.tariff_part + br.bill.tax + br.bill.fees for br in brs)
            an.unit_costs.append({"commodity": c, "unit": UNITS[c], "fy": fy, "usage": usage,
                                  "cents": cents,
                                  "per_unit": Fraction(cents, usage) if usage else None})


def _savings(an: Analysis) -> None:
    items = []
    for f in an.findings:
        if f.rule in SAVING_FROM_RULE and f.cents > 0:
            cat, item = SAVING_FROM_RULE[f.rule]
            items.append(_item(cat, an.ds.accounts[f.account], f.rule, f.bill_id, f.cents,
                               item, f"{month_label(f.period_end)}: {f.text}"))
    for aid in sorted(an.accounts):
        items += _rate_review(an.accounts[aid], an.ds, an.policy)
    items.sort(key=lambda r: (-r["cents"], CATEGORIES.index(r["category"]), r["account"],
                              r["bill_id"], r["item"]))
    an.savings = items


def _pick_chart(an: Analysis) -> None:
    spikes = [br for br in an.bills if br.finding and br.finding.rule == "UA009"
              and br.expected]
    spikes.sort(key=lambda br: (-(Fraction(br.bill.usage) / (br.expected or 1)),
                                br.bill.bill_id))
    focus = spikes[0].account.account if spikes else None
    if focus is None:
        trusted = [r for r in an.accounts.values() if r.baseline and r.baseline.trusted]
        focus = trusted[0].account.account if trusted else None
    an.chart["usage_account"] = focus
    site = an.accounts[focus].account.site if focus else None
    gas = [r for r in an.accounts.values() if r.account.commodity == "gas" and r.baseline
           and r.baseline.trusted and r.baseline.heat_base is not None]
    gas.sort(key=lambda r: (r.account.site != site, -r.baseline.r2 if r.baseline else 0,
                            r.account.account))
    an.chart["scatter_account"] = gas[0].account.account if gas else None


def _totals(an: Analysis) -> None:
    pol, ds = an.policy, an.ds
    kept = [br for br in an.bills if br.kept]
    by_rule = {r: 0 for r in RULES}
    for f in an.findings:
        by_rule[f.rule] += 1
    rerated = [br for br in kept if br.rated is not None]
    off = [br for br in an.bills if br.finding and br.finding.rule == "UA001"]
    cat_cents = {c: sum(r["cents"] for r in an.savings if r["category"] == c)
                 for c in CATEGORIES}
    cat_n = {c: sum(1 for r in an.savings if r["category"] == c) for c in CATEGORIES}
    fits = [r for r in an.accounts.values() if r.baseline is not None]
    starts = [br.bill.start for br in an.bills]
    ends = [br.bill.end for br in an.bills]
    an.totals = {
        "sites": len(ds.sites), "accounts": len(ds.accounts), "bills": len(an.bills),
        "kept": len(kept), "left_out": len(an.bills) - len(kept),
        "problems": len(ds.problems), "findings": len(an.findings), "by_rule": by_rule,
        "first": str(min(starts)) if starts else "", "last": str(max(ends)) if ends else "",
        "fiscal_years": [fy_label(y) for y in an.fys], "start_month": pol.start_month,
        "billed_cents": sum(br.bill.total for br in kept),
        "by_commodity": {c: sum(br.bill.total for br in kept if br.account.commodity == c)
                         for c in COMMODITIES},
        "rerated": len(rerated), "rerate_off": len(off),
        "rerate_over_cents": sum(br.finding.cents for br in off if br.finding),
        "savings_cents": cat_cents, "savings_n": cat_n,
        "fits": len(fits), "trusted": sum(1 for r in fits if r.baseline and r.baseline.trusted),
        "weather_days": len(ds.weather),
    }
    _pick_chart(an)
    _story(an)


def _story(an: Analysis) -> None:
    """The facts behind the story lines; each key exists only when the data supports it."""
    t, s = an.totals, an.story
    if not an.bills:
        return
    s["scope"] = {"sites": t["sites"], "accounts": t["accounts"], "bills": t["bills"],
                  "first": month_label(min(br.bill.end for br in an.bills)),
                  "last": month_label(max(br.bill.end for br in an.bills)),
                  "total": money(t["billed_cents"]),
                  "by": {c: money(v) for c, v in t["by_commodity"].items() if v}}
    if t["rerated"]:
        s["rerate"] = {"rerated": t["rerated"], "off": t["rerate_off"],
                       "over": sum(1 for f in an.findings if f.rule == "UA001" and f.cents),
                       "over_cents": money(t["rerate_over_cents"])}
    refunds = [r for r in an.savings if r["category"] == "refund"]
    if refunds:
        rules = sorted({r["rule"] for r in refunds})
        s["refund"] = {"n": len(refunds), "cents": money(t["savings_cents"]["refund"]),
                       "rules": rules, "top": refunds[0]}
    dem = [f for f in an.findings if f.rule == "UA010"]
    if dem:
        top = max(dem, key=lambda f: (f.cents, f.bill_id))
        carry, n = ratchet_carry(an.accounts[top.account], top.bill_id)
        s["demand"] = {"site": top.site, "account": top.account,
                       "month": month_label(top.period_end), "text": top.text,
                       "count": len(dem), "carry": money(carry), "carry_bills": n}
    fits = [r for r in an.accounts.values() if r.baseline is not None]
    if fits:
        trusted = [r for r in fits if r.baseline and r.baseline.trusted]
        weather = [r for r in trusted if r.baseline and r.baseline.model != "mean"]
        s["fits"] = {"n": len(fits), "trusted": len(trusted), "weather": len(weather),
                     "max_cv": an.policy.max_cv_pct}
        if trusted:
            worst = max(trusted, key=lambda r: (r.baseline.cv2 if r.baseline else 0,
                                                r.account.account))
            best = max(weather, key=lambda r: (r.baseline.r2 if r.baseline else 0,
                                               r.account.account)) if weather else None
            s["fits"]["worst"] = (worst.account.account, show(worst.baseline.cv * 100, 1)
                                  if worst.baseline else "")
            if best and best.baseline:
                s["fits"]["best"] = (best.account.account, best.account.commodity,
                                     show(best.baseline.r2 * 100, 1), best.baseline.label())
    changes = [(r.change, r) for r in an.accounts.values() if r.change is not None]
    if changes:
        up = max(changes, key=lambda x: (x[0], x[1].account.account))
        down = min(changes, key=lambda x: (x[0], x[1].account.account))
        s["normalized"] = {"n": len(changes),
                           "up": (up[1].account.account, up[1].account.commodity,
                                  show(up[0] * 100, 1)),
                           "down": (down[1].account.account, down[1].account.commodity,
                                    show(down[0] * 100, 1))}
    spikes = [br for br in an.bills if br.finding and br.finding.rule == "UA009"]
    if spikes:
        top = max(spikes, key=lambda br: (Fraction(br.bill.usage) / (br.expected or 1),
                                          br.bill.bill_id))
        s["spikes"] = {"n": len(spikes), "pct": an.policy.usage_pct,
                       "account": top.account.account, "site": top.account.site,
                       "commodity": top.account.commodity,
                       "month": month_label(top.bill.end),
                       "times": show(Fraction(top.bill.usage) / (top.expected or 1), 1),
                       "cents": money(sum(br.finding.cents for br in spikes if br.finding))}
    if an.fys:
        last = an.fys[-1]
        rows = [r for r in an.eui if r["fy"] == last and r["kbtu"]]
        if len(rows) >= 2:
            lo = min(rows, key=lambda r: (r["eui"], r["site"]))
            hi = max(rows, key=lambda r: (r["eui"], r["site"]))
            s["eui"] = {"fy": fy_label(last), "lo": (lo["site"], lo["type"],
                                                     show(lo["eui"], 1)),
                        "hi": (hi["site"], hi["type"], show(hi["eui"], 1))}
    if len(an.fys) >= 2:
        first, last = an.fys[0], an.fys[-1]
        moves = []
        for c in COMMODITIES:
            a = next((r for r in an.unit_costs if r["commodity"] == c and r["fy"] == first),
                     None)
            b = next((r for r in an.unit_costs if r["commodity"] == c and r["fy"] == last),
                     None)
            if a and b and a["per_unit"] and b["per_unit"]:
                moves.append((c, UNITS[c], a["per_unit"], b["per_unit"]))
        if moves:
            s["unit_cost"] = {"first": fy_label(first), "last": fy_label(last),
                              "moves": moves}
    reviews = [r for r in an.savings if r["category"] == "rate review"
               and r["item"].startswith("Move to")]
    if reviews:
        s["review"] = {"n": len(reviews), "top": reviews[0]}
    est = [f for f in an.findings if f.rule == "UA006"]
    late = [f for f in an.findings if f.rule == "UA007"]
    if est or late:
        s["habits"] = {"est": len(est), "late": len(late),
                       "late_cents": money(sum(f.cents for f in late))}
    if an.findings:
        s["findings"] = {"n": len(an.findings),
                         "rules": sum(1 for v in t["by_rule"].values() if v),
                         "left_out": t["left_out"]}
