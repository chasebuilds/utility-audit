"""The synthetic demo: eight made-up sites, three utilities, 36 months of bills and daily
weather for one made-up location, with an exact number of bills planted for each rule.

Nothing here describes a real utility, tariff, site or city. Usage follows a simple truth
model per account (base load plus heating and cooling slopes on degree days) with a few
percent of noise; charges come from the same rating engine the audit uses, so a bill only
differs from its tariff where a rule was planted on purpose.
"""

from __future__ import annotations

import csv
import io
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

from utility_audit.model import COLUMNS, FILES, UNITS, Tariff
from utility_audit.policy import POLICY_TOML
from utility_audit.stats import round_half_up
from utility_audit.tariff import prior_demands, rate, version_on
from utility_audit.weather import cdd, hdd

SEED = 2026
FIRST_MONTH = (2023, 7)
MONTHS = 36
WEATHER_START = date(2023, 5, 1)
WEATHER_END = date(2026, 6, 30)
PLANTED = {"UA001": 5, "UA002": 3, "UA003": 3, "UA004": 2, "UA005": 3, "UA006": 2,
           "UA007": 4, "UA008": 3, "UA009": 4, "UA010": 2, "UA011": 3, "UA012": 2}
# Mid-month normal daily mean temperatures, January first, degrees Fahrenheit.
NORMALS = (34, 38, 46, 56, 65, 74, 79, 77, 70, 58, 47, 38)
UTILITY = {"electric": "Example Electric Co-op", "gas": "Example Gas Utility",
           "water": "Example Water District"}
TARIFFS = (
    ("ELEC-A", "electric", "2023-01-01", 2500, "2000", "14200;13100", 0, 0, 0, 600),
    ("ELEC-A", "electric", "2024-07-01", 2700, "2000", "14900;13800", 0, 0, 0, 600),
    ("ELEC-A", "electric", "2025-07-01", 2900, "2000", "15400;14300", 0, 0, 0, 600),
    ("ELEC-B", "electric", "2023-01-01", 9500, "10000", "7600;7000", 1350, 80, 11, 600),
    ("ELEC-B", "electric", "2024-07-01", 9500, "10000", "8000;7400", 1420, 80, 11, 600),
    ("ELEC-B", "electric", "2025-07-01", 9900, "10000", "8300;7700", 1480, 80, 11, 600),
    ("GAS-A", "gas", "2023-01-01", 1800, "200", "118000;104000", 0, 0, 0, 400),
    ("GAS-A", "gas", "2024-11-01", 1800, "200", "125000;110000", 0, 0, 0, 400),
    ("GAS-A", "gas", "2025-11-01", 2000, "200", "129000;113000", 0, 0, 0, 400),
    ("GAS-B", "gas", "2023-01-01", 12500, "1000", "96000;82000", 0, 0, 0, 400),
    ("GAS-B", "gas", "2024-11-01", 12500, "1000", "101000;86000", 0, 0, 0, 400),
    ("GAS-B", "gas", "2025-11-01", 13000, "1000", "104000;89000", 0, 0, 0, 400),
    ("WATER-A", "water", "2023-01-01", 3500, "20;80", "520000;610000;740000", 0, 0, 0, 0),
    ("WATER-A", "water", "2025-01-01", 3800, "20;80", "550000;650000;790000", 0, 0, 0, 0),
)
# site, name, type, floor area, tax exempt, accounts:
# (commodity, schedule, multiplier, base per day, slope, load factor percent).
# Electric: kWh/day, kWh per cooling degree day (65F). Gas: therms/day, therms per heating
# degree day (60F). Water: gallons/day, no weather term.
SITES = (
    ("S01", "Main office", "office", 42000, False,
     (("electric", "ELEC-B", 40, 1300, 70, 50), ("gas", "GAS-A", 1, 5, Fraction(8, 5), 0),
      ("water", "WATER-A", 1, 900, 0, 0))),
    ("S02", "North warehouse", "warehouse", 85000, False,
     (("electric", "ELEC-B", 80, 1100, 25, 60), ("gas", "GAS-A", 1, 3, Fraction(7, 2), 0),
      ("water", "WATER-A", 1, 1000, 0, 0))),
    ("S03", "Retail store", "retail", 18000, False,
     (("electric", "ELEC-B", 40, 900, 45, 45), ("gas", "GAS-A", 1, 2, Fraction(9, 10), 0),
      ("water", "WATER-A", 1, 600, 0, 0))),
    ("S04", "Clinic", "clinic", 12000, False,
     (("electric", "ELEC-A", 1, 700, 30, 0), ("gas", "GAS-A", 1, 3, Fraction(4, 5), 0),
      ("water", "WATER-A", 1, 900, 0, 0))),
    ("S05", "Community center", "community", 24000, True,
     (("electric", "ELEC-B", 40, 600, 40, 40), ("gas", "GAS-A", 1, 2, Fraction(3, 2), 0),
      ("water", "WATER-A", 1, 800, 0, 0))),
    ("S06", "Restaurant", "restaurant", 6500, False,
     (("electric", "ELEC-A", 1, 550, 20, 0), ("gas", "GAS-A", 1, 45, Fraction(3, 5), 0),
      ("water", "WATER-A", 1, 1500, 0, 0))),
    ("S07", "Branch office", "office", 5000, False,
     (("electric", "ELEC-A", 1, 180, 12, 0), ("gas", "GAS-A", 1, Fraction(1, 2),
                                               Fraction(7, 20), 0))),
    ("S08", "Distribution center", "warehouse", 120000, False,
     (("electric", "ELEC-B", 120, 3200, 60, 60), ("gas", "GAS-B", 1, 10, Fraction(9, 2), 0),
      ("water", "WATER-A", 1, 2200, 0, 0))),
)
CLOSED = ("A0702", 27)  # account, index of its last real bill


@dataclass
class _Bill:
    acct: str
    start: date
    end: date
    read: str = "actual"
    usage: int = 0
    kw: int | None = None
    units: str = ""
    mult: int = 1
    tags: set[str] = field(default_factory=set)
    charges: dict[str, int] = field(default_factory=dict)
    bill_id: str = ""


@dataclass
class _Acct:
    account: str
    site: str
    commodity: str
    schedule: str
    mult: int
    base: Fraction
    slope: Fraction
    lf: int
    exempt: bool
    read_day: int
    bills: list[_Bill] = field(default_factory=list)


def _weather(rng: random.Random) -> dict[date, int]:
    anomaly = {(y, m): rng.randint(-3, 3) for y in range(2023, 2027) for m in range(1, 13)}
    out, noise = {}, 0
    d = WEATHER_START
    while d <= WEATHER_END:
        mid = date(d.year, d.month, 15)
        other = mid.month + (1 if d >= mid else -1)
        oy = mid.year + (1 if other == 13 else -1 if other == 0 else 0)
        om = (other - 1) % 12 + 1
        omid = date(oy, om, 15)
        w = Fraction(abs((d - mid).days), abs((omid - mid).days))
        normal = NORMALS[d.month - 1] * (1 - w) + NORMALS[om - 1] * w
        noise = noise * 2 // 3 + rng.randint(-6, 6)
        out[d] = round_half_up(normal) + anomaly[(d.year, d.month)] + noise
        d += timedelta(1)
    return out


def _month(k: int) -> tuple[int, int]:
    y, m = FIRST_MONTH
    t = y * 12 + m - 1 + k
    return t // 12, t % 12 + 1


def _per_day(a: _Acct, t: int) -> Fraction:
    if a.commodity == "electric":
        return a.base + a.slope * cdd(t, 65)
    if a.commodity == "gas":
        return a.base + a.slope * hdd(t, 60)
    return Fraction(a.base, 1000)


class _Gen:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.weather = _weather(self.rng)
        self.tariffs: dict[str, list[Tariff]] = {}
        for i, (s, c, eff, fx, lim, rates, dem, rp, rm, tax) in enumerate(TARIFFS):
            y, m, d = (int(x) for x in eff.split("-"))
            self.tariffs.setdefault(s, []).append(Tariff(
                i + 2, s, c, UTILITY[c], date(y, m, d), fx,
                tuple(int(x) for x in lim.split(";")), tuple(int(x) for x in rates.split(";")),
                dem, rp, rm, tax))
        self.accts: list[_Acct] = []
        for sid, _, _, _, exempt, accts in SITES:
            for k, (c, sched, mult, base, slope, lf) in enumerate(accts, start=1):
                self.accts.append(_Acct(f"A{sid[1:]}{k:02d}", sid, c, sched, mult,
                                        Fraction(base), Fraction(slope), lf, exempt,
                                        self.rng.randint(4, 24)))
        self.used: set[tuple[str, int]] = set()

    def acct(self, account: str) -> _Acct:
        return next(a for a in self.accts if a.account == account)

    def periods(self) -> None:
        for a in self.accts:
            prev = date(*_month(-1), a.read_day)
            for k in range(MONTHS):
                end = date(*_month(k), a.read_day + self.rng.randint(-1, 1))
                a.bills.append(_Bill(a.account, prev + timedelta(1), end,
                                     units=UNITS[a.commodity], mult=a.mult))
                prev = end
        a = self.acct(CLOSED[0])
        a.bills = a.bills[:CLOSED[1] + 1 + PLANTED["UA012"]]
        for b in a.bills[CLOSED[1] + 1:]:
            b.tags.add("UA012")

    def free(self, a: _Acct, k: int, span: int = 1, pad: int = 1) -> bool:
        lo, hi = k - pad, k + span - 1 + pad
        return (0 <= k and k + span <= len(a.bills) and a.account != CLOSED[0]
                and all((a.account, i) not in self.used for i in range(lo, hi + 1)))

    def take(self, a: _Acct, k: int, span: int = 1, pad: int = 1) -> None:
        for i in range(k - pad, k + span + pad):
            self.used.add((a.account, i))

    def choose(self, accts: list[_Acct], lo: int, hi: int, span: int = 1,
               test: object = None) -> tuple[_Acct, int]:
        for _ in range(5000):
            a = self.rng.choice(accts)
            k = self.rng.randint(lo, hi)
            if self.free(a, k, span) and (test is None or test(a, k)):  # type: ignore[operator]
                self.take(a, k, span)
                return a, k
        raise RuntimeError("no room to plant")

    def kinds(self, *cs: str, schedule: str | None = None, exempt: bool | None = None
              ) -> list[_Acct]:
        return [a for a in self.accts if a.commodity in cs and a.account != CLOSED[0]
                and (schedule is None or a.schedule == schedule)
                and (exempt is None or a.exempt == exempt)]

    def structure(self) -> None:
        gw = self.kinds("gas", "water")
        for _ in range(2):
            a, k = self.choose(gw, 3, 33)
            a.bills[k + 1].tags.add("UA003")
            del a.bills[k]
            self.shift(a, k)
        a, k = self.choose(gw, 3, 32, 2)
        first, second = a.bills[k], a.bills[k + 1]
        first.end = second.end
        first.tags.add("UA003")
        del a.bills[k + 1]
        self.shift(a, k + 1)
        for _ in range(2):
            a, k = self.choose(gw, 3, 34)
            b = a.bills[k]
            b.start = a.bills[k - 1].end + timedelta(1 - self.rng.randint(3, 5))
            b.tags.add("UA004")

    def shift(self, a: _Acct, k: int) -> None:
        """Keep the used marks aligned after a bill is removed at index k."""
        moved = {(x, i - 1 if x == a.account and i > k else i) for x, i in self.used}
        self.used = moved | {(a.account, k - 1), (a.account, k)}

    def usage(self) -> None:
        for a in self.accts:
            for b in a.bills:
                temps = [self.weather[b.start + timedelta(i)]
                         for i in range((b.end - b.start).days + 1)]
                truth = sum((_per_day(a, t) for t in temps), Fraction(0))
                b.usage = round_half_up(truth * (1000 + self.rng.randint(-50, 50)) / 1000)
                if a.commodity == "electric" and a.lf:
                    cool = min(Fraction(sum(cdd(t, 65) for t in temps), len(temps)), 12)
                    kw = (a.base + a.slope * cool) / 24 * 100 / a.lf
                    b.kw = round_half_up(kw * (1000 + self.rng.randint(-40, 40)) / 1000)

    def usage_plants(self) -> None:
        for n in (3, 4):
            a, k = self.choose(self.kinds("gas", "water"), 15, 31 - n, n + 1)
            short = 0
            for b in a.bills[k:k + n]:
                est = b.usage * 7 // 10
                short += b.usage - est
                b.usage, b.read = est, "estimated"
            a.bills[k + n].usage += short
            a.bills[k + n].tags.add("UA006")
        for accts, times in ((self.kinds("water"), Fraction(2)),
                             (self.kinds("water"), Fraction(17, 10)),
                             (self.kinds("gas"), Fraction(8, 5)),
                             (self.kinds("electric", schedule="ELEC-A"), Fraction(3, 2))):
            a, k = self.choose(accts, 20, 35)
            a.bills[k].usage = round_half_up(a.bills[k].usage * times)
            a.bills[k].tags.add("UA009")
        for _ in range(2):
            a, k = self.choose(self.kinds("electric", schedule="ELEC-B"), 14, 35,
                               test=lambda a, k: a.bills[k].end.month in (7, 8))
            b = a.bills[k]
            b.kw = round_half_up((b.kw or 0) * Fraction(8, 5))
            b.tags.add("UA010")
        a, k = self.choose(self.kinds("water"), 4, 35)
        b = a.bills[k]
        b.units, b.usage = "ccf", round_half_up(b.usage * Fraction(1337, 1000))
        b.tags.add("UA011")
        a, k = self.choose(self.kinds("electric", schedule="ELEC-B"), 4, 35)
        b = a.bills[k]
        b.mult = 1
        b.usage = round_half_up(Fraction(b.usage, a.mult))
        b.kw = round_half_up(Fraction(b.kw or 0, a.mult))
        b.tags.add("UA011")
        a, k = self.choose(self.kinds("electric", schedule="ELEC-A"), 4, 35)
        b = a.bills[k]
        b.units, b.usage = "MWh", round_half_up(Fraction(b.usage, 1000))
        b.tags.add("UA011")
        for a in self.accts:
            k = 2
            while k < len(a.bills) - 2:
                if (self.rng.randint(1, 40) == 1 and self.free(a, k, 2)
                        and not a.bills[k].tags and not a.bills[k + 1].tags):
                    b, nxt = a.bills[k], a.bills[k + 1]
                    est = round_half_up(b.usage * Fraction(self.rng.randint(90, 110), 100))
                    nxt.usage = max(0, nxt.usage + b.usage - est)
                    b.usage, b.read = est, "estimated"
                    self.take(a, k, 2)
                    k += 3
                k += 1

    def charges(self) -> None:
        for a in self.accts:
            history: list[tuple[date, int | None]] = []
            for b in a.bills:
                b.charges = self.rated(a, b, history)
                if "UA012" not in b.tags:
                    history.append((b.end, b.kw))

    def rated(self, a: _Acct, b: _Bill, history: list[tuple[date, int | None]],
              version: Tariff | None = None) -> dict[str, int]:
        v = version or version_on(self.tariffs[a.schedule], b.end)
        assert v is not None
        r = rate(v, b.usage, b.kw, prior_demands(history, b.end, v.ratchet_months), a.exempt)
        fees = (r.energy * 2 // 100 if a.commodity == "electric" else
                r.energy * 15 // 1000 if a.commodity == "gas" else 400)
        credit = 2500 if self.rng.randint(1, 90) == 1 else 0
        out = {"energy": r.energy, "demand": r.demand, "fixed": r.fixed, "tax": r.tax,
               "fees": fees, "late_fee": 0, "credit": credit}
        out["total"] = self.line_sum(out)
        return out

    @staticmethod
    def line_sum(c: dict[str, int]) -> int:
        return (c["energy"] + c["demand"] + c["fixed"] + c["tax"] + c["fees"] + c["late_fee"]
                - c["credit"])

    def charge_plants(self) -> None:
        def before_change(a: _Acct, k: int) -> bool:
            end = a.bills[k].end
            nxt = [v for v in self.tariffs[a.schedule] if v.effective > end]
            return bool(nxt) and (nxt[0].effective - end).days <= 31 and not a.bills[k].tags

        def plain(a: _Acct, k: int) -> bool:
            return not a.bills[k].tags and a.bills[k].read == "actual"

        def hist(a: _Acct, k: int) -> list[tuple[date, int | None]]:
            return [(b.end, b.kw) for b in a.bills[:k] if "UA012" not in b.tags]

        taxable = [a for a in self.accts if not a.exempt and a.account != CLOSED[0]]
        for _ in range(2):
            a, k = self.choose(taxable, 1, 34, test=before_change)
            b = a.bills[k]
            nxt = next(v for v in self.tariffs[a.schedule] if v.effective > b.end)
            credit = b.charges["credit"]
            b.charges = self.rated(a, b, hist(a, k), nxt)
            b.charges["credit"] = credit
            b.charges["total"] = self.line_sum(b.charges)
            b.tags.add("UA001")
        demand = [a for a in taxable if a.schedule == "ELEC-B"]
        for _ in range(2):
            a, k = self.choose(demand, 1, 34, test=plain)
            b = a.bills[k]
            v = version_on(self.tariffs[a.schedule], b.end)
            assert v is not None
            r = rate(v, b.usage, b.kw, prior_demands(hist(a, k), b.end, v.ratchet_months),
                     a.exempt)
            b.charges["demand"] = round_half_up(r.billed_kw * Fraction(11, 10) * v.demand_rate)
            self.retax(a, b, v)
            b.tags.add("UA001")
        a, k = self.choose(taxable, 1, 34, test=plain)
        b = a.bills[k]
        b.charges["energy"] = b.charges["energy"] * 9 // 10
        self.retax(a, b, version_on(self.tariffs[a.schedule], b.end))
        b.tags.add("UA001")
        for delta in (4500, 12000, -2500):
            a, k = self.choose(taxable, 0, 35, test=plain)
            b = a.bills[k]
            b.charges["total"] += delta
            b.tags.add("UA002")
        exempt = [a for a in self.accts if a.exempt and a.commodity != "water"]
        for _ in range(PLANTED["UA008"]):
            a, k = self.choose(exempt, 0, 35, test=plain)
            b = a.bills[k]
            v = version_on(self.tariffs[a.schedule], b.end)
            assert v is not None
            c = b.charges
            c["tax"] = round_half_up(Fraction((c["energy"] + c["demand"] + c["fixed"])
                                              * v.tax_bp, 10000))
            c["total"] = self.line_sum(c)
            b.tags.add("UA008")
        for _ in range(PLANTED["UA007"]):
            a, k = self.choose(taxable, 1, 35, test=plain)
            b = a.bills[k]
            b.charges["late_fee"] = round_half_up(Fraction(a.bills[k - 1].charges["total"]
                                                           * 15, 1000))
            b.charges["total"] = self.line_sum(b.charges)
            b.tags.add("UA007")

    def retax(self, a: _Acct, b: _Bill, v: Tariff | None) -> None:
        assert v is not None
        c = b.charges
        c["tax"] = 0 if a.exempt else round_half_up(
            Fraction((c["energy"] + c["demand"] + c["fixed"]) * v.tax_bp, 10000))
        c["total"] = self.line_sum(c)

    def rows(self) -> list[list[str]]:
        bills = sorted((b for a in self.accts for b in a.bills),
                       key=lambda b: (b.end, b.acct))
        for i, b in enumerate(bills, start=1):
            b.bill_id = f"B{i:06d}"
        dups = []
        for i in range(PLANTED["UA005"]):
            a, k = self.choose([a for a in self.accts if a.account != CLOSED[0]], 0, 35,
                               test=lambda a, k: not a.bills[k].tags)
            src = a.bills[k]
            dup = _Bill(src.acct, src.start, src.end, src.read, src.usage, src.kw, src.units,
                        src.mult, {"UA005"}, dict(src.charges),
                        f"B{len(bills) + i + 1:06d}")
            dups.append(dup)
        out = []
        for b in sorted(bills + dups, key=lambda b: (b.start, b.acct, b.bill_id)):
            c = b.charges
            out.append([b.bill_id, b.acct, str(b.start), str(b.end), b.read, str(b.usage),
                        b.units, str(b.mult), "" if b.kw is None else str(b.kw),
                        *(str(c[k]) for k in ("energy", "demand", "fixed", "tax", "fees",
                                              "late_fee", "credit", "total"))])
        return out


def _csv(cols: tuple[str, ...], rows: list[list[str]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()


def demo_inputs(seed: int = SEED) -> dict[str, str]:
    """The five input files as text, keyed sites, accounts, bills, tariffs and weather."""
    g = _Gen(seed)
    g.periods()
    g.structure()
    g.usage()
    g.usage_plants()
    g.charges()
    g.charge_plants()
    bills = g.rows()
    closed = g.acct(CLOSED[0]).bills[CLOSED[1]].end
    sites = [[sid, name, kind, str(area), ";".join(a.account for a in g.accts if a.site == sid)]
             for sid, name, kind, area, _, _ in SITES]
    accts = [[a.account, a.site, a.commodity, UTILITY[a.commodity],
              f"M{70000 + int(a.account[1:]) * 7 % 29989:05d}", a.schedule, str(a.mult),
              "yes" if a.exempt else "no", str(closed) if a.account == CLOSED[0] else ""]
             for a in g.accts]
    tariffs = [[s, c, eff, str(fx), lim, rates, str(dem), str(rp), str(rm), str(tax)]
               for s, c, eff, fx, lim, rates, dem, rp, rm, tax in
               sorted(TARIFFS, key=lambda t: (t[0], t[2]))]
    for t in tariffs:
        t.insert(2, UTILITY[t[1]])
    weather = [[str(d), str(t)] for d, t in sorted(g.weather.items())]
    return {"sites": _csv(COLUMNS["sites"], sites),
            "accounts": _csv(COLUMNS["accounts"], accts),
            "bills": _csv(COLUMNS["bills"], bills),
            "tariffs": _csv(COLUMNS["tariffs"], tariffs),
            "weather": _csv(COLUMNS["weather"], weather)}


def write_demo(folder: str | Path, inputs_only: bool = False) -> list[Path]:
    """Write the inputs, policy.toml and (unless inputs_only) every output under out/."""
    from utility_audit.analysis import analyze
    from utility_audit.html_report import to_html
    from utility_audit.loader import load_text
    from utility_audit.policy import default_policy
    from utility_audit.reports import (
        findings_csv,
        normalize_csv,
        rerate_csv,
        savings_csv,
        to_json,
        to_text,
    )

    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    texts = demo_inputs()
    out: dict[Path, str] = {root / FILES[k]: v for k, v in texts.items()}
    out[root / "policy.toml"] = POLICY_TOML
    if not inputs_only:
        an = analyze(load_text(texts), default_policy())
        o = root / "out"
        o.mkdir(exist_ok=True)
        out.update({o / "findings.csv": findings_csv(an), o / "rerate.csv": rerate_csv(an),
                    o / "normalize.csv": normalize_csv(an), o / "savings.csv": savings_csv(an),
                    o / "report.txt": to_text(an), o / "report.json": to_json(an),
                    o / "report.html": to_html(an)})
    for p, text in out.items():
        p.write_text(text, encoding="utf-8", newline="\n")
    return sorted(out)
