"""Self-contained HTML report: inline SVG charts, tabs, light and dark, no external assets."""

from __future__ import annotations

from fractions import Fraction
from html import escape
from typing import Any

from utility_audit import __version__
from utility_audit._style import CSS as BASE_CSS
from utility_audit.analysis import CATEGORIES, CATEGORY_NOTES, Analysis
from utility_audit.dates import fiscal_year, fy_label, month_label
from utility_audit.model import COMMODITIES, UNITS
from utility_audit.reports import CAVEAT, NOTE, story_lines, unit_price
from utility_audit.rules import PRECEDENCE, RULES
from utility_audit.stats import money, show

TABS = (("overview", "Overview"), ("findings", "Findings"), ("usage", "Usage"),
        ("weather", "Weather"), ("sites", "Sites"), ("savings", "Savings"),
        ("method", "Method"))
CAT_CLASS = {"refund": 4, "avoidable": 3, "rate review": 1, "usage": 0}
COM_CLASS = {"electric": 3, "gas": 0, "water": 1}
COM_SHORT = {"electric": "elec", "gas": "gas", "water": "water"}

EXTRA_CSS = """
.callout{border-left:4px solid var(--accent);padding:8px 14px;margin:0 0 10px;font-size:14px}
.illus{border:1px dashed var(--warn);border-radius:14px;padding:8px 14px;margin:0 0 12px;
font-size:13px}
.tiles{grid-template-columns:repeat(4,minmax(0,1fr))}
@media (max-width:640px){.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}
@media (max-width:860px){.two{grid-template-columns:minmax(0,1fr)}nav{border-radius:22px}}
.act{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11px;font-weight:600;
color:#fff;white-space:nowrap}
.act.a4{background:var(--bad)}.act.a3{background:var(--warn);color:#2b1d16}
.act.a1{background:var(--blue)}.act.a5{background:var(--muted)}.act.a2{background:var(--ok)}
.act.a0{background:var(--accent)}
td.notes{font-size:12px;color:var(--muted);min-width:240px;text-align:left;white-space:normal}
td:first-child{white-space:nowrap}
h3{font-size:14px;margin:0 0 6px}
.fit{fill:none;stroke:var(--ink);stroke-width:1.5;stroke-dasharray:6 4}
.hollow{fill:none;stroke:var(--blue);stroke-width:1.6}
.dash{stroke-dasharray:6 4}
"""

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=%TABS%;
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[href="#'+x+'"]');if(a){a.classList.toggle('on',x===id);
if(x===id)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');}});}
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));window.scrollTo(0,0);
setTimeout(function(){window.scrollTo(0,0);},0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function rows(sel,table){document.querySelectorAll(sel+' button').forEach(function(b){
b.addEventListener('click',function(){var k=b.getAttribute('data-k');
document.querySelectorAll(sel+' button').forEach(function(x){x.classList.toggle('on',x===b);
x.setAttribute('aria-pressed',x===b?'true':'false');});
document.querySelectorAll(table+' tbody tr').forEach(function(tr){
tr.hidden=!(k==='all'||tr.getAttribute('data-g')===k);});});});}
rows('#rfilter','#findingtable');
rows('#sfilter','#savingtable');
})();
""".replace("%TABS%", "[" + ",".join(f"'{k}'" for k, _ in TABS) + "]")


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _fl(x: Fraction | int) -> float:
    x = Fraction(x)
    return x.numerator / x.denominator


def _g(v: float) -> str:
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:.3g}"


def _d(v: float) -> str:
    """Dollars for chart labels: $1.2M, $35k or $950."""
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1_000_000:
        return f"{sign}${a / 1_000_000:.2f}M"
    if a >= 10_000:
        return f"{sign}${a / 1000:.0f}k"
    if a >= 1000:
        return f"{sign}${a / 1000:.1f}k"
    return f"{sign}${a:.0f}"


def _tile(k: str, v: str, hi: bool = False) -> str:
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div></div>')


def _table(headers: list[str], rows: list[list[Any]], left: int = 1,
           keys: list[str] | None = None, table_id: str = "", raw: set[int] | None = None,
           notes: int | None = None) -> str:
    """A table in its own horizontal scroller. Cells in columns listed in raw are already
    HTML; the notes column wraps."""
    def cls(i: int) -> str:
        return "notes" if i == notes else "" if i < left else "n"

    head = "".join(f'<th scope="col" class="{"" if i < left or i == notes else "n"}">'
                   f'{_e(h)}</th>'
                   for i, h in enumerate(headers))
    body = []
    for k, r in enumerate(rows):
        cells = "".join(f'<td class="{cls(i)}">{c if raw and i in raw else _e(c)}</td>'
                        for i, c in enumerate(r))
        attr = f' data-g="{_e(keys[k])}"' if keys else ""
        body.append(f"<tr{attr}>{cells}</tr>")
    tid = f' id="{table_id}"' if table_id else ""
    return (f'<div class="scroll"><table{tid}><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _svg(w: int, h: int, aria: str, body: str) -> str:
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{_e(aria)}" '
            f'xmlns="http://www.w3.org/2000/svg">{body}</svg>')


def _scrolled(w: int, svg: str) -> str:
    """A chart in its own horizontal scroller, so a phone scrolls it instead of shrinking its
    text below legibility."""
    return f'<div class="scroll"><div style="min-width:{w * 4 // 5}px">{svg}</div></div>'


def _none() -> str:
    return '<p class="note">Nothing to show.</p>'


def _legend(items: list[tuple[int, str]]) -> str:
    return '<div class="legend">' + "".join(
        f'<span><span class="sw b{c}"></span>{_e(n)}</span>' for c, n in items) + "</div>"


def hbar(items: list[tuple[str, float, int]], aria: str, left: int = 170, fmt_v: Any = None,
         w: int = 560) -> str:
    """Horizontal bars from zero, each (label, value, color class), every bar labeled."""
    if not items or max(abs(v) for _, v, _ in items) == 0:
        return _none()
    show_v = fmt_v or _g
    right, row = 90, 24
    top = max(abs(v) for _, v, _ in items) * 1.05
    sc = (w - left - right) / top
    p = []
    for i, (label, v, c) in enumerate(items):
        y = 4 + row * i
        bw = abs(v) * sc
        p.append(f'<text class="muted" x="{left - 8}" y="{y + 15}" text-anchor="end">'
                 f'{_e(label)}</text><rect class="bar b{c}" x="{left}" y="{y + 3}" '
                 f'width="{max(bw, 1.5):.1f}" height="{row - 8}" rx="4"><title>{_e(label)}: '
                 f'{_e(show_v(v))}</title></rect><text x="{left + bw + 6:.1f}" y="{y + 15}">'
                 f'{_e(show_v(v))}</text>')
    return _scrolled(w, _svg(w, 8 + row * len(items), aria, "".join(p)))


def grouped(groups: list[tuple[str, list[tuple[str, float | None, int]]]], aria: str,
            fmt_v: Any = None, w: int = 620) -> str:
    """Vertical bars in groups. Each bar is (short series label, value, color class) and
    carries its value above and its series label below, so color is never the only signal.
    A None value leaves a gap marked n/a."""
    vals = [v for _, bars in groups for _, v, _ in bars if v is not None]
    if not groups or not vals or max(vals) <= 0:
        return _none()
    show_v = fmt_v or _g
    h, left, bottom, pad = 240, 10, 44, 20
    plot = h - bottom - pad
    top = max(vals) * 1.12
    gw = (w - left - 8) / len(groups)
    p = [f'<line class="axis" x1="{left}" x2="{w - 8}" y1="{pad + plot}" y2="{pad + plot}"/>']
    for i, (label, bars) in enumerate(groups):
        x0 = left + i * gw
        bw = (gw - 16) / max(1, len(bars))
        for j, (series, v, c) in enumerate(bars):
            x = x0 + 8 + j * bw
            cx = x + bw / 2
            p.append(f'<text class="muted" x="{cx:.1f}" y="{pad + plot + 13}" '
                     f'text-anchor="middle" style="font-size:10px">{_e(series)}</text>')
            if v is None:
                p.append(f'<text class="muted" x="{cx:.1f}" y="{pad + plot - 4}" '
                         f'text-anchor="middle" style="font-size:10px">n/a</text>')
                continue
            bh = plot * max(v, 0) / top
            p.append(f'<rect class="bar b{c}" x="{x + 2:.1f}" y="{pad + plot - bh:.1f}" '
                     f'width="{max(bw - 4, 1):.1f}" height="{bh:.1f}" rx="3"><title>{_e(label)}'
                     f' {_e(series)}: {_e(show_v(v))}</title></rect><text x="{cx:.1f}" '
                     f'y="{pad + plot - bh - 4:.1f}" text-anchor="middle" '
                     f'style="font-size:10px">{_e(show_v(v))}</text>')
        p.append(f'<text x="{x0 + gw / 2:.1f}" y="{h - 8}" text-anchor="middle">'
                 f'{_e(label)}</text>')
    return _scrolled(w, _svg(w, h, aria, "".join(p)))


def _ticks(top: float) -> list[float]:
    if top <= 0:
        return [0.0]
    step = 10 ** len(str(int(top / 4))) / 10 if top >= 4 else 1.0
    for m in (1, 2, 2.5, 5, 10):
        if top / (step * m) <= 5:
            step *= m
            break
    return [i * step for i in range(int(top / step) + 1)]


def lines(labels: list[str], actual: list[float | None], expected: list[float | None],
          marks: set[int], aria: str, unit: str, w: int = 940) -> str:
    """Actual usage (solid line, round markers) against expected usage (dashed line, square
    markers) per bill; flagged bills carry a triangle and the word spike."""
    vals = [v for v in actual + expected if v is not None]
    if not labels or not vals or max(vals) <= 0:
        return _none()
    h, left, bottom, pad = 290, 64, 52, 24
    plot = h - bottom - pad
    top = max(vals) * 1.1
    step = (w - left - 16) / max(1, len(labels) - 1)

    def xy(i: int, v: float) -> tuple[float, float]:
        return left + i * step, pad + plot - plot * v / top

    p = []
    for tk in _ticks(top):
        y = pad + plot - plot * tk / top
        p.append(f'<line class="axis" x1="{left}" x2="{w - 8}" y1="{y:.1f}" y2="{y:.1f}"/>'
                 f'<text class="muted" x="{left - 6}" y="{y + 4:.1f}" text-anchor="end" '
                 f'style="font-size:10px">{_e(_g(tk))}</text>')
    p.append(f'<text class="muted" x="12" y="{pad + plot / 2:.1f}" text-anchor="middle" '
             f'transform="rotate(-90 12 {pad + plot / 2:.1f})" style="font-size:11px">'
             f'{_e(unit)}</text>')
    for i, lab in enumerate(labels):
        if i % 3 == 0:
            x, _ = xy(i, 0)
            p.append(f'<text class="muted" x="{x:.1f}" y="{pad + plot + 16}" '
                     f'text-anchor="middle" style="font-size:10px">{_e(lab)}</text>')
    for vals_, cls, dash in ((expected, "l1", " dash"), (actual, "l0", "")):
        pts = " ".join(f"{xy(i, v)[0]:.1f},{xy(i, v)[1]:.1f}" for i, v in enumerate(vals_)
                       if v is not None)
        if pts:
            p.append(f'<polyline class="ln {cls}{dash}" points="{pts}"/>')
    for i, v in enumerate(expected):
        if v is not None:
            x, y = xy(i, v)
            p.append(f'<rect class="f1" x="{x - 3:.1f}" y="{y - 3:.1f}" width="6" height="6">'
                     f'<title>{_e(labels[i])} expected: {_e(_g(v))} {_e(unit)}</title></rect>')
    for i, v in enumerate(actual):
        if v is None:
            continue
        x, y = xy(i, v)
        if i in marks:
            p.append(f'<path class="f4" d="M{x:.1f} {y - 8:.1f} L{x + 7:.1f} {y + 5:.1f} '
                     f'L{x - 7:.1f} {y + 5:.1f} Z"><title>{_e(labels[i])} actual: '
                     f'{_e(_g(v))} {_e(unit)}, flagged</title></path><text x="{x:.1f}" '
                     f'y="{y - 12:.1f}" text-anchor="middle" style="font-size:11px">spike '
                     f'{_e(_g(v))}</text>')
        else:
            p.append(f'<circle class="f0" cx="{x:.1f}" cy="{y:.1f}" r="3.5"><title>'
                     f'{_e(labels[i])} actual: {_e(_g(v))} {_e(unit)}</title></circle>')
    p.append(f'<text class="muted" x="{left}" y="{h - 8}" style="font-size:11px">Solid line, '
             'round markers: billed usage. Dashed line, square markers: weather-normalized '
             'expectation. Triangle: flagged spike.</text>')
    return _scrolled(w, _svg(w, h, aria, "".join(p)))


def scatter(points: list[tuple[float, float, int]], b0: float, b1: float, aria: str,
            xlab: str, ylab: str, w: int = 1000) -> str:
    """Usage per day against degree days per day with the fitted line. Kind 0: baseline bill
    (filled circle); 1: later bill (hollow square); 2: flagged bill (triangle)."""
    if not points:
        return _none()
    h, left, bottom, pad = 360, 64, 46, 16
    plot_w, plot_h = w - left - 16, h - bottom - pad
    xmax = max(x for x, _, _ in points) * 1.08 or 1
    ymax = max([y for _, y, _ in points] + [b0 + b1 * xmax]) * 1.08 or 1

    def xy(x: float, y: float) -> tuple[float, float]:
        return left + plot_w * x / xmax, pad + plot_h - plot_h * y / ymax

    p = []
    for tk in _ticks(ymax):
        _, y = xy(0, tk)
        p.append(f'<line class="axis" x1="{left}" x2="{w - 8}" y1="{y:.1f}" y2="{y:.1f}"/>'
                 f'<text class="muted" x="{left - 6}" y="{y + 4:.1f}" text-anchor="end" '
                 f'style="font-size:10px">{_e(_g(tk))}</text>')
    for tk in _ticks(xmax):
        x, _ = xy(tk, 0)
        p.append(f'<text class="muted" x="{x:.1f}" y="{pad + plot_h + 15}" '
                 f'text-anchor="middle" style="font-size:10px">{_e(_g(tk))}</text>')
    p.append(f'<text class="muted" x="{left + plot_w / 2:.1f}" y="{h - 8}" '
             f'text-anchor="middle" style="font-size:11px">{_e(xlab)}</text>'
             f'<text class="muted" x="12" y="{pad + plot_h / 2:.1f}" text-anchor="middle" '
             f'transform="rotate(-90 12 {pad + plot_h / 2:.1f})" style="font-size:11px">'
             f'{_e(ylab)}</text>')
    x1, y1 = xy(0, b0)
    x2, y2 = xy(xmax, b0 + b1 * xmax)
    p.append(f'<line class="fit" x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}">'
             f'<title>fitted line: {_e(_g(b0))} + {_e(f"{b1:.3g}")} x</title></line>')
    for x, y, kind in points:
        cx, cy = xy(x, y)
        tip = f"<title>{_e(f'{x:.2f}')}, {_e(_g(y))}</title>"
        if kind == 0:
            p.append(f'<circle class="f0" cx="{cx:.1f}" cy="{cy:.1f}" r="4">{tip}</circle>')
        elif kind == 1:
            p.append(f'<rect class="hollow" x="{cx - 4:.1f}" y="{cy - 4:.1f}" width="8" '
                     f'height="8">{tip}</rect>')
        else:
            p.append(f'<path class="f4" d="M{cx:.1f} {cy - 7:.1f} L{cx + 6:.1f} {cy + 5:.1f} '
                     f'L{cx - 6:.1f} {cy + 5:.1f} Z">{tip}</path>')
    return _scrolled(w, _svg(w, h, aria, "".join(p)))


def _badge(text: str, cls: int) -> str:
    return f'<span class="act a{cls}">{_e(text)}</span>'


def _pct(f: Fraction | None, places: int = 1) -> str:
    return "n/a" if f is None else f"{show(f * 100, places)}%"


def _usage_panel(an: Analysis) -> tuple[str, str]:
    aid = an.chart.get("usage_account")
    if not aid:
        return _none(), ""
    res = an.accounts[aid]
    a = res.account
    brs = [br for br in res.bills if br.kept and br.units_ok]
    labels = [month_label(br.bill.end) for br in brs]
    actual = [float(br.bill.usage) for br in brs]
    expected = [_fl(br.expected) if br.expected_how == "weather model" and br.expected
                is not None else None for br in brs]
    marks = {i for i, br in enumerate(brs) if br.finding and br.finding.rule == "UA009"}
    chart = lines(labels, actual, expected, marks,
                  f"{a.account} {a.commodity} usage per bill against the weather-normalized "
                  "expectation", a.unit)
    rows = [[month_label(br.bill.end), br.bill.read_type, br.period, f"{br.bill.usage:,}",
             "-" if br.expected is None else show(br.expected, 0), br.expected_how or "-",
             br.finding.rule if br.finding else ""] for br in brs]
    head = (f"{a.account} {a.commodity} at {a.site} "
            f"{an.ds.sites[a.site].name if a.site in an.ds.sites else ''}")
    table = _table(["Bill ending", "Read", "Period", "Usage", "Expected", "From", "Finding"],
                   rows, 3)
    return (f'<div class="panel"><h2>Usage against expectation: {_e(head)}</h2><p class="note">'
            f"The account with the largest usage spike. Expected usage is the baseline weather "
            f"model run on each bill's own degree days; baseline bills built the model, later "
            f"bills are checked against it.</p>{chart}</div>"), table


def to_html(an: Analysis) -> str:
    t, pol = an.totals, an.policy
    sv = t["savings_cents"]
    spikes = t["by_rule"]["UA009"]
    tiles = [_tile("Billed", money(t["billed_cents"])),
             _tile("Bills", f"{t['bills']:,}"),
             _tile("Findings", f"{t['findings']:,}", True),
             _tile("Refund candidates", money(sv["refund"]), True),
             _tile("Rate review, overlapping", money(sv["rate review"])),
             _tile("Usage spikes", f"{spikes:,}"),
             _tile("Trusted fits", f"{t['trusted']} of {t['fits']}"),
             _tile("Sites", f"{t['sites']}")]
    stories = "".join(f'<p class="callout">{_e(x)}</p>' for x in story_lines(an)) or (
        '<p class="note">Nothing stands out.</p>')
    caveat = f'<p class="illus"><b>Check, then ask.</b> {_e(CAVEAT)}</p>'
    last = an.fys[-1] if an.fys else None
    site_cols = grouped([(c["site"], [(COM_SHORT[k], _fl(c[k]) / 100 or None, COM_CLASS[k])
                                      for k in COMMODITIES])
                         for c in an.costs if c["fy"] == last],
                        f"Cost by site and commodity, {fy_label(last) if last else ''}", _d,
                        900)
    fy_cols = grouped([(fy_label(fy), [(COM_SHORT[k], _fl(sum(c[k] for c in an.costs
                                                              if c["fy"] == fy)) / 100,
                                        COM_CLASS[k]) for k in COMMODITIES])
                       for fy in an.fys], "Cost by commodity each fiscal year", _d, 560)
    br_ = t["by_rule"]
    rule_bars = hbar([(f"{r.id} {r.title}", br_[r.id], 1 if r.keeps else 4)
                      for r in RULES.values()], "Findings by rule", 330, w=900) + _legend(
        [(1, "bill kept"), (4, "bill left out")])
    rfilt = '<button class="on" aria-pressed="true" data-k="all">all</button>' + "".join(
        f'<button aria-pressed="false" data-k="{r}">{r} ({br_[r]})</button>'
        for r in RULES if br_[r])
    f_rows = [[f.rule, f.site, f.account, f.bill_id, str(f.period_end),
               money(f.cents) if f.cents else "-", f.text] for f in an.findings]
    usage_chart, usage_table = _usage_panel(an)
    spike_rows = [[f.rule, f.account, month_label(f.period_end), money(f.cents), f.text]
                  for f in an.findings if f.rule in ("UA009", "UA010")]
    sa = an.chart.get("scatter_account")
    if sa:
        res = an.accounts[sa]
        fit = res.baseline
        assert fit is not None and fit.heat_base is not None
        base_ids = set(fit.keys)
        pts = []
        for br in res.bills:
            if br.kept and br.units_ok and br.hdd is not None and br.bill.read_type == "actual":
                kind = (2 if br.finding and br.finding.rule == "UA009" else
                        0 if br.bill.bill_id in base_ids else 1)
                if br.post_estimate and kind != 2:
                    continue
                pts.append((_fl(Fraction(br.hdd[fit.heat_base], br.bill.days)),
                            _fl(Fraction(br.bill.usage, br.bill.days)), kind))
        sc = scatter(pts, _fl(fit.b0), _fl(fit.bh),
                     f"{sa} gas usage per day against heating degree days per day, with the "
                     "fitted baseline line", f"heating degree days per day, base "
                     f"{fit.heat_base}F", "therms per day")
        sc_head = (f"{sa} gas at {res.account.site}: {fit.label()}, R squared "
                   f"{_pct(fit.r2)}, CV(RMSE) {_pct(fit.cv)}")
        sc_note = ("Each point is one bill. Filled circles: the baseline bills the line was "
                   "fit on. Hollow squares: later bills. Triangles: flagged spikes. The dashed "
                   "line is the fitted model; its slope is therms per heating degree day.")
        if fit.cool_base is not None:
            sc_note += " The model also has a cooling term, so points can sit off the line."
    else:
        sc, sc_head, sc_note = _none(), "no trusted heating fit", ""
    fit_rows = []
    for aid, res in sorted(an.accounts.items()):
        b, la = res.baseline, res.latest
        fit_rows.append([aid, res.account.site, res.account.commodity,
                         b.label() if b else "no fit", str(b.n) if b else "-",
                         _pct(b.r2_shown) if b else "-", _pct(b.cv) if b else "-",
                         _badge("trusted", 2) if b and b.trusted else _badge("not trusted", 5),
                         _pct(la.cv) if la else "-",
                         "-" if res.nac_baseline is None else
                         f"{show(res.nac_baseline, 0)} {res.account.unit}",
                         "-" if res.change is None else _pct(res.change)])
    dd_rows = []
    for fy in an.fys:
        days = [d for d in an.ds.weather if fiscal_year(d, pol.start_month) == fy]
        hd = sum(max(0, pol.base_f - an.ds.weather[d]) for d in days)
        cd = sum(max(0, an.ds.weather[d] - pol.base_f) for d in days)
        dd_rows.append([fy_label(fy), f"{len(days)}", f"{hd:,}", f"{cd:,}"])
    eui_bars = hbar([(f"{e['site']} {e['name']}", _fl(e["eui"]), 0 if e["type"] in
                      ("restaurant", "clinic") else 1) for e in an.eui if e["fy"] == last],
                    f"Energy use intensity by site, kBtu per sq ft, "
                    f"{fy_label(last) if last else ''}", 190, lambda v: f"{v:.1f}", 640)
    eui_rows = []
    for sid in sorted(an.ds.sites):
        s = an.ds.sites[sid]
        eui_rows.append([sid, s.name, s.type, f"{s.floor_area:,}",
                         *(show(e["eui"], 1) for e in an.eui if e["site"] == sid)])
    cost_rows = [[c["site"], fy_label(c["fy"]), *(money(c[k]) for k in COMMODITIES),
                  money(c["total"])] for c in an.costs]
    unit_rows = [[u["commodity"], fy_label(u["fy"]), f"{u['usage']:,} {u['unit']}",
                  money(u["cents"]), "-" if u["per_unit"] is None else
                  unit_price(u["commodity"], u["per_unit"])] for u in an.unit_costs]
    cat_bars = hbar([(c, _fl(sv[c]) / 100, CAT_CLASS[c]) for c in CATEGORIES],
                    "Savings list dollars by category", 120, _d)
    cat_rows = [[c, f"{t['savings_n'][c]}", money(sv[c]), CATEGORY_NOTES[c]]
                for c in CATEGORIES]
    sfilt = '<button class="on" aria-pressed="true" data-k="all">all</button>' + "".join(
        f'<button aria-pressed="false" data-k="{c.replace(" ", "-")}">{c} '
        f'({t["savings_n"][c]})</button>' for c in CATEGORIES if t["savings_n"][c])
    s_rows = [[i, _badge(r["category"], CAT_CLASS[r["category"]]), r["account"],
               r["rule"] or "-", money(r["cents"]), r["item"], r["reason"]]
              for i, r in enumerate(an.savings, start=1)]
    rule_rows = [[r.id, r.group, r.title, r.definition, r.effect, br_[r.id]]
                 for r in RULES.values()]
    set_rows = [["years.start_month", pol.start_month],
                ["billing.tolerance", f"{money(pol.tolerance_cents)} or "
                                      f"{show(Fraction(pol.tolerance_bp, 100), 2)}%, "
                                      "whichever is larger"],
                ["billing.min_days / max_days", f"{pol.min_days} / {pol.max_days}"],
                ["billing.gap_days", pol.gap_days],
                ["billing.estimated_streak", pol.estimated_streak],
                ["spikes.usage_pct", f"{pol.usage_pct}%"],
                ["spikes.demand_pct", f"{pol.demand_pct}%"],
                ["weather.base_f", f"{pol.base_f}F"],
                ["weather.heating_bases_f", ", ".join(f"{x}F" for x in pol.heating_bases)],
                ["weather.cooling_bases_f", ", ".join(f"{x}F" for x in pol.cooling_bases)],
                ["fit.baseline_bills / min_bills", f"{pol.baseline_bills} / {pol.min_bills}"],
                ["fit.max_cv_rmse_pct", f"{pol.max_cv_pct}%"],
                ["fit.min_r2_pct", f"{pol.min_r2_pct}%"],
                ["eui.kbtu_per_kwh", show(pol.kbtu_per_kwh, 4)],
                ["eui.kbtu_per_therm", show(pol.kbtu_per_therm, 4)],
                ["savings.review_bills", pol.review_bills],
                ["savings.rate_review_min_pct", f"{pol.rate_review_min_pct}%"]]
    tariff_rows = [[v.schedule, v.commodity, v.utility, str(v.effective), money(v.fixed),
                    "; ".join(f"{show(Fraction(r, 1000), 3)}c" for r in v.rates_mc),
                    ", ".join(f"{x:,}" for x in v.limits) or "-",
                    money(v.demand_rate) if v.demand_rate else "-",
                    f"{v.ratchet_pct}% for {v.ratchet_months} months" if v.ratchet_pct else "-",
                    f"{show(Fraction(v.tax_bp, 100), 2)}%"]
                   for s in sorted(an.ds.tariffs) for v in an.ds.tariffs[s]]
    nav = "".join(f'<a href="#{k}">{v}</a>' for k, v in TABS)
    head = ('<header><div><h1>utility-audit report</h1><div class="sub">Synthetic sites, '
            f'{_e(pol.name)}, bills {_e(t["first"])} to {_e(t["last"])}, utility-audit '
            f'{__version__}</div></div><nav aria-label="Report sections">{nav}<button '
            'id="theme" type="button" aria-label="Switch light or dark theme">Theme</button>'
            '</nav></header>')
    none = '<p class="note">None.</p>'
    sections = f"""
<section id="overview"><div class="panel"><h2>Overview</h2><div class="tiles">{"".join(tiles)}
</div><p class="note">Billed is every kept bill's total. Refund candidates and rate review are
dollars to raise with the utility, not money already owed. Rate review items overlap (a cheaper
schedule and ratchet relief on one account are alternatives), so that tile is a sum of
overlapping items, not a saving.</p></div>
<div class="panel"><h2>What stands out</h2>{stories}{caveat}</div>
<div class="panel"><h2>Cost by site and commodity, {_e(fy_label(last) if last else "")}</h2>
<p class="note">Kept bills ending in the fiscal year, every line item included. Each bar is
labeled with its commodity below and its dollars above.</p>{site_cols}</div>
<div class="panel"><h2>Cost by commodity each year</h2>{fy_cols}</div></section>
<section id="findings" hidden><div class="panel"><h2>Findings by rule</h2><p class="note">
Rules UA001 to UA012. Each bill gets at most one finding, the first rule that applies in the
order {", ".join(PRECEDENCE)}. {t["problems"]} rows could not be read at all (see validate).
</p>{rule_bars}</div><div class="panel"><h2>Every finding</h2>{caveat}<div class="filters"
id="rfilter">{rfilt}</div>{_table(["Rule", "Site", "Account", "Bill", "Period end", "At stake",
"Detail"], f_rows, 5, [f.rule for f in an.findings], "findingtable", notes=6)}</div>
</section>
<section id="usage" hidden>{usage_chart}<div class="two"><div class="panel"><h2>Usage and
demand spikes</h2><p class="note">Usage spikes (UA009) compare a bill with its expectation;
demand spikes (UA010) compare metered kW with the previous 12 months' peak. Dollars are the
energy or demand charges above expectation.</p>{_table(["Rule", "Account", "Bill ending",
"Cost", "Detail"], spike_rows, 3, notes=4) if spike_rows else none}</div>
<div class="panel"><h2>Bills for this account</h2>{usage_table or none}</div></div></section>
<section id="weather" hidden><div class="panel"><h2>Weather normalization: {_e(sc_head)}</h2>
<p class="note">{_e(sc_note)}</p>{sc}</div><div class="panel"><h2>Every account's fit</h2>
<p class="note">Usage per day = base + heating slope x HDD per day + cooling slope x CDD per
day, fit by ordinary least squares on exact fractions over the first {pol.baseline_bills}
usable bills, with the base temperatures searched (a change-point search in the style of
PRISM-type models). Trusted: at least {pol.min_bills} bills and CV(RMSE) at most
{pol.max_cv_pct}%, in the style of ASHRAE Guideline 14 for monthly data. A weather term is
kept only with R squared of at least {pol.min_r2_pct}%. Normalized annual use runs the
baseline model over a normal year; change compares the latest {pol.baseline_bills} usable
bills' model on the same normal year. R squared is n/a for a base-only model: with no weather
term it explains none of the variation by construction. The demo bills are synthetic and
cleaner than real ones, so these fits (CV(RMSE) of a few percent, R squared near 100%) look
better than monthly fits on real bills usually do.</p>{_table(["Account", "Site", "Commodity",
"Baseline model", "Bills", "R squared", "CV(RMSE)", "Status", "Latest CV(RMSE)",
"Normalized annual", "Change"], fit_rows, 4, raw={7})}</div><div class="panel"><h2>Degree
days each fiscal year</h2><p class="note">Base {pol.base_f}F, from the synthetic daily
temperatures. A partial year has fewer days.</p>{_table(["Year", "Days", "HDD", "CDD"],
dd_rows, 1)}</div></section>
<section id="sites" hidden><div class="two"><div class="panel"><h2>Energy use intensity</h2>
<p class="note">Site energy in kBtu per square foot: kWh x {show(pol.kbtu_per_kwh, 4)} plus
therms x {show(pol.kbtu_per_therm, 4)}, over kept bills ending in the year. Water is not
energy. Restaurants and clinics (orange) run far higher than offices and warehouses (blue).
</p>{eui_bars}</div><div class="panel"><h2>By year</h2>{_table(["Site", "Name", "Type",
"Sq ft", *(fy_label(y) for y in an.fys)], eui_rows, 3)}</div></div><div class="two"><div
class="panel"><h2>Cost per unit</h2><p class="note">Energy, demand, fixed charges, tax and
fees over usage, kept bills with the right units.</p>{_table(["Commodity", "Year", "Usage",
"Cost", "Per unit"], unit_rows, 2)}</div><div class="panel"><h2>Cost by site</h2>
{_table(["Site", "Year", "Electric", "Gas", "Water", "Total"], cost_rows, 2)}</div></div>
</section>
<section id="savings" hidden><div class="two"><div class="panel"><h2>Savings list</h2>
<p class="note">Every item is a reason to call the utility or walk the site, with the dollars
at stake. Categories do not add to a promise of savings, and rate review items overlap: on one
account, a cheaper schedule and ratchet relief are alternatives, so that category's dollars are
a sum of overlapping items.</p>{cat_bars}</div><div
class="panel"><h2>Categories</h2>{_table(["Category", "Items", "Dollars", "What to do"],
cat_rows, 1, notes=3)}</div></div><div class="panel"><h2>Every item</h2>{caveat}<div
class="filters" id="sfilter">{sfilt}</div>{_table(["#", "Category", "Account", "Rule",
"Dollars", "Item", "Why"], s_rows, 4, [r["category"].replace(" ", "-") for r in an.savings],
"savingtable", raw={1}, notes=6)}</div></section>
<section id="method" hidden><div class="panel"><h2>Method</h2><p class="illus"><b>Modeled on
common utility bill audit and energy management practice.</b> Not an energy audit, not
engineering or legal advice, and no claim of compliance with any standard or guideline.
Findings are items to check with the utility.</p><p class="note">Each kept bill is re-rated
against the version of its rate schedule in force on the last day of its period: block energy
charges in millicents per unit, demand on the higher of metered kW and the ratchet share of
the earlier peak (bills ending 1 to ratchet-months months before), the fixed charge once per
bill with no proration for period length, and tax on energy, demand and fixed charges (not on
fees, none on an exempt account). Money is whole cents;
rates and fits are exact fractions.</p>{_table(["Rule", "Group", "Title", "Definition",
"Effect", "Count"], rule_rows, 5, notes=3)}</div><div class="two"><div class="panel"><h2>
Settings in this run</h2><p class="note">Illustrative examples set in policy.toml.</p>
{_table(["Setting", "Value"], set_rows, 1)}</div><div class="panel"><h2>Tariffs on file</h2>
<p class="note">Synthetic rate schedules. Energy rates in cents per unit by block.</p>
{_table(["Schedule", "Commodity", "Utility", "Effective", "Fixed", "Rates", "Block limits",
"Demand per kW", "Ratchet", "Tax"], tariff_rows, 4)}</div></div></section>"""
    unit_note = ", ".join(f"{c} in {u}" for c, u in UNITS.items())
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>utility-audit report</title><style>{BASE_CSS}{EXTRA_CSS}</style>"
            f'</head><body><div class="wrap">{head}{sections}<footer>{_e(NOTE)} Units: '
            f"{_e(unit_note)}.</footer></div><script>{JS}</script></body></html>\n")
