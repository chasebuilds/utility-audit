"""The HTML report: well formed, self-contained, accessible charts, every tab, the story,
and the chart builders on edge cases."""

import re
from html import escape
from html.parser import HTMLParser

import pytest
from demo_data import AN, T
from helpers import clean, run

from utility_audit.html_report import TABS, grouped, hbar, lines, scatter, to_html
from utility_audit.reports import CAVEAT, NOTE, story_lines
from utility_audit.rules import RULES

HTML = to_html(AN)
VOID = ("meta", "line", "rect", "circle", "polyline", "path", "br", "input")


class Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.stack, self.ids, self.bad, self.svgs = [], [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if tag == "svg":
            self.svgs.append(a)
        if tag == "p" and "p" in self.stack:
            self.bad.append("p in p")
        if tag == "div" and self.stack and self.stack[-1] == "p":
            self.bad.append("div in p")
        if tag not in VOID:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if not self.stack or self.stack[-1] != tag:
            self.bad.append(f"close {tag} with {self.stack[-1:]}")
            return
        self.stack.pop()


def parse(html):
    p = Tags()
    p.feed(html)
    return p


PARSED = parse(HTML)
FLAT = " ".join(HTML.split())


def test_well_formed():
    assert PARSED.bad == [] and PARSED.stack == []


def test_ids_unique():
    assert len(PARSED.ids) == len(set(PARSED.ids))


@pytest.mark.parametrize("tab", [k for k, _ in TABS])
def test_every_tab_has_a_section_and_a_pill(tab):
    assert f'<section id="{tab}"' in HTML and f'<a href="#{tab}">' in HTML


def test_only_overview_visible_without_script():
    assert HTML.count("<section id=") == len(TABS)
    assert HTML.count('<section id="overview">') == 1
    assert HTML.count(" hidden>") == len(TABS) - 1


def test_every_chart_is_an_accessible_image():
    assert len(PARSED.svgs) >= 7
    for a in PARSED.svgs:
        assert a.get("role") == "img" and a.get("aria-label")


def test_every_chart_sits_in_its_own_scroller():
    assert HTML.count('<div class="scroll"><div style="min-width:') == len(PARSED.svgs)


def test_tables_scroll():
    assert HTML.count("<table") == HTML.count('<div class="scroll"><table')


def test_self_contained():
    assert "<link" not in HTML and "src=" not in HTML and "@import" not in HTML
    assert re.findall(r"https?://[^\"' )]+", HTML) == ["http://www.w3.org/2000/svg"] * len(
        PARSED.svgs)


def test_theme_switch_and_query():
    assert "p.get('theme')" in HTML and 'id="theme"' in HTML
    assert ":root[data-theme=dark]" in HTML and "prefers-color-scheme:dark" in HTML


def test_viewport_and_title():
    assert '<meta name="viewport" content="width=device-width,initial-scale=1">' in HTML
    assert "<title>utility-audit report</title>" in HTML and HTML.endswith("</html>\n")


@pytest.mark.parametrize("line", story_lines(AN))
def test_story_lines_appear(line):
    assert escape(line, quote=True) in HTML


def test_note_and_caveat():
    assert escape(NOTE, quote=True) in HTML and escape(CAVEAT, quote=True) in HTML


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_in_method_and_filter(rid):
    assert f'<td class="">{rid}</td>' in HTML and f'data-k="{rid}"' in HTML


def test_charts_named_in_the_brief_are_present():
    labels = [a["aria-label"] for a in PARSED.svgs]
    assert any("against the weather-normalized expectation" in x for x in labels)
    assert any("against heating degree days per day" in x for x in labels)
    assert any(x.startswith("Cost by site and commodity") for x in labels)
    assert any(x == "Findings by rule" for x in labels)


def test_usage_chart_marks_the_spike_with_a_shape_and_word():
    assert ">spike " in HTML and 'class="f4" d="M' in HTML


def test_scatter_has_three_point_kinds_and_a_fitted_line():
    assert 'class="fit"' in HTML and 'class="hollow"' in HTML and 'class="f0" cx=' in HTML


def test_tiles():
    for k in ("Billed", "Refund candidates", "Rate review, overlapping",
              "Trusted fits"):
        assert f'<div class="k">{k}</div>' in HTML
    assert f'{T["trusted"]} of {T["fits"]}' in HTML


def test_report_with_tiny_data():
    html = to_html(run(clean()))
    assert parse(html).bad == [] and "no trusted heating fit" in html


def test_report_with_no_bills():
    html = to_html(run([]))
    assert parse(html).bad == [] and "Nothing to show." in html


def test_hbar_empty_and_zero():
    assert "Nothing to show" in hbar([], "x") and "Nothing to show" in hbar([("a", 0, 1)], "x")


def test_hbar_labels_every_bar():
    svg = hbar([("a", 3, 1), ("b", 5, 2)], "two bars")
    assert ">3</text>" in svg and ">5</text>" in svg and 'aria-label="two bars"' in svg


def test_grouped_marks_missing_and_series():
    svg = grouped([("S1", [("a", 10, 1), ("b", None, 2)])], "g")
    assert ">n/a</text>" in svg and ">a</text>" in svg and ">b</text>" in svg
    assert "Nothing to show" in grouped([], "g")


def test_lines_and_scatter_edge_cases():
    assert "Nothing to show" in lines([], [], [], set(), "x", "kWh")
    assert "Nothing to show" in scatter([], 0, 0, "x", "a", "b")
    svg = lines(["Jan", "Feb"], [1.0, 5.0], [1.0, None], {1}, "l", "kWh")
    assert ">spike 5</text>" in svg and "<polyline" in svg


def test_no_inline_event_handlers():
    assert not re.search(r"\son[a-z]+=", HTML)


def test_filters_have_pressed_state():
    assert HTML.count('aria-pressed="true"') == 2


def test_footer_names_units():
    assert "electric in kWh, gas in therms, water in kgal" in HTML
