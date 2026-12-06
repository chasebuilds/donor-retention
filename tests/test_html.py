"""The HTML report: well formed, self-contained, accessible charts, every tab, the story, and
the chart builders on edge cases."""

import re
from html import escape
from html.parser import HTMLParser

import pytest
from demo_data import AN, T
from helpers import gift, run

from donor_retention.html_report import (
    ASKS_SHOWN,
    LIST_SHOWN,
    TABS,
    grouped,
    hbar,
    to_html,
    waterfall,
)
from donor_retention.reports import CAVEAT, NOTE, story_lines
from donor_retention.rules import RULES

HTML = to_html(AN)
VOID = ("meta", "line", "rect", "circle", "polyline", "br", "input")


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
    assert HTML.count("<section id=\"overview\">") == 1
    assert HTML.count(" hidden>") >= len(TABS) - 1


def test_every_chart_is_an_accessible_image():
    assert len(PARSED.svgs) >= 10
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
    assert "<title>donor-retention report</title>" in HTML and HTML.endswith("</html>\n")


@pytest.mark.parametrize("line", story_lines(AN))
def test_story_lines_appear(line):
    assert escape(line, quote=True) in HTML


def test_note_and_caveat():
    assert escape(NOTE, quote=True) in HTML and escape(CAVEAT, quote=True) in HTML


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_in_method_and_filter(rid):
    assert f"<td>{rid}</td>" in HTML or f'<td class="">{rid}</td>' in HTML
    assert f'data-k="{rid}"' in HTML


def test_lists_are_capped_and_say_so():
    assert f"Showing the first {min(LIST_SHOWN, T['lybunt'])} by last year" in FLAT
    assert f"Showing {min(ASKS_SHOWN, len(AN.upgrades))} of {len(AN.upgrades):,}" in FLAT


def test_waterfall_labels_carry_signs():
    assert re.search(r">\+\$\d", HTML) and re.search(r">-\$\d", HTML)
    assert ">gain</text>" in HTML and ">loss</text>" in HTML


def test_cohort_cells_are_shaded_and_labeled():
    assert 'class="n h5">100%</td>' in HTML and re.search(r'class="n h[1-4]">\d', HTML)


def test_report_with_tiny_data():
    html = to_html(run(gifts=[gift()]))
    assert "Nothing to show." in html and parse(html).bad == []


def test_report_with_no_story():
    html = to_html(run(gifts=[gift(cents=0)]))
    assert parse(html).bad == []


def test_hbar_empty_and_zero():
    assert "Nothing to show" in hbar([], "x") and "Nothing to show" in hbar([("a", 0, 1)], "x")


def test_hbar_labels_every_bar():
    svg = hbar([("a", 3, 1), ("b", 5, 2)], "two bars")
    assert ">3</text>" in svg and ">5</text>" in svg and 'aria-label="two bars"' in svg


def test_grouped_marks_missing_and_series():
    svg = grouped([("FY1", [("a", 10, 1), ("b", None, 2)])], "g")
    assert ">n/a</text>" in svg and ">a</text>" in svg and ">b</text>" in svg
    assert "Nothing to show" in grouped([], "g") and "Nothing to show" in grouped(
        [("x", [("a", None, 1)])], "g")


def test_waterfall_runs_from_start_to_end():
    svg = waterfall(("A", 100), [("up", 50), ("down", -30)], ("B", 120), "w")
    assert ">+50</text>" in svg and ">-30</text>" in svg and svg.count('class="total"') == 2
    assert "Nothing to show" in waterfall(("A", 0), [], ("B", 0), "w")


def test_no_inline_event_handlers():
    assert not re.search(r"\son[a-z]+=", HTML)


def test_filters_have_pressed_state():
    assert HTML.count('aria-pressed="true"') == 2
