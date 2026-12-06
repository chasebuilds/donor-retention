"""Small pure functions: rounding, money, medians, dates, fiscal years, scores, segments,
the ask rule and chart ticks."""

from datetime import date
from fractions import Fraction

import pytest
from helpers import POLICY, with_policy

from donor_retention.analysis import SEGMENTS, score, segment_of, suggest_ask
from donor_retention.dates import (
    ParseError,
    fiscal_year,
    fy_end,
    fy_label,
    fy_start,
    month_index,
    month_label,
    months_between,
    parse_date,
)
from donor_retention.html_report import _d, _heat
from donor_retention.stats import median, money, pct, show


@pytest.mark.parametrize("f,places,want", [
    (Fraction(1, 3), 2, "0.33"), (Fraction(2, 3), 2, "0.67"), (Fraction(1, 2), 0, "1"),
    (Fraction(-1, 2), 0, "-1"), (Fraction(5, 1), 2, "5"), (Fraction(1, 8), 2, "0.13"),
    (Fraction(-1, 8), 2, "-0.13"), (Fraction(0), 1, "0"), (Fraction(-1, 1000), 2, "0"),
    (Fraction(1234567, 100), 1, "12345.7"), (Fraction(25, 2), 0, "13"), (7, 1, "7")])
def test_show_rounds_half_away_from_zero(f, places, want):
    assert show(f, places) == want


@pytest.mark.parametrize("cents,want", [
    (0, "$0"), (5, "$0.05"), (100, "$1"), (2550, "$25.50"), (123456789, "$1,234,567.89"),
    (-2500, "-$25"), (-1, "-$0.01"), (Fraction(1, 2), "$0.01"), (Fraction(-1, 3), "$0"),
    (100000000, "$1,000,000"), (Fraction(299, 2), "$1.50")])
def test_money(cents, want):
    assert money(cents) == want


@pytest.mark.parametrize("values,want", [
    ([], Fraction(0)), ([5], Fraction(5)), ([1, 3], Fraction(2)), ([3, 1, 2], Fraction(2)),
    ([1, 2, 3, 10], Fraction(5, 2)), ([2500, 2500, 10000], Fraction(2500))])
def test_median(values, want):
    assert median(values) == want


def test_pct():
    assert pct(1, 4) == 25 and pct(0, 0) == 0 and pct(1, 3) == Fraction(100, 3)


@pytest.mark.parametrize("text,want", [("2025-07-01", date(2025, 7, 1)),
                                       (" 2024-02-29 ", date(2024, 2, 29))])
def test_parse_date(text, want):
    assert parse_date(text) == want


@pytest.mark.parametrize("text", ["2025-7-1", "07/01/2025", "2025-02-30", "2023-02-29", "",
                                  "2025-13-01", "20250701", "2025-07-01T00:00"])
def test_parse_date_rejects(text):
    with pytest.raises(ParseError):
        parse_date(text)


@pytest.mark.parametrize("day,start,fy", [
    (date(2025, 7, 1), 7, 2026), (date(2025, 6, 30), 7, 2025), (date(2026, 6, 30), 7, 2026),
    (date(2025, 12, 31), 1, 2025), (date(2025, 1, 1), 1, 2025), (date(2025, 10, 1), 10, 2026),
    (date(2025, 9, 30), 10, 2025), (date(2025, 4, 1), 4, 2026), (date(2025, 3, 31), 4, 2025),
    (date(2025, 12, 1), 12, 2026), (date(2025, 11, 30), 12, 2025),
    (date(2025, 2, 1), 2, 2026)])
def test_fiscal_year_is_named_by_the_year_it_ends(day, start, fy):
    assert fiscal_year(day, start) == fy


@pytest.mark.parametrize("start", range(1, 13))
def test_fy_start_and_end_bracket_the_year(start):
    s, e = fy_start(2026, start), fy_end(2026, start)
    assert fiscal_year(s, start) == fiscal_year(e, start) == 2026
    assert (e - s).days in (364, 365)
    assert fy_start(2027, start) == date.fromordinal(e.toordinal() + 1)


def test_fy_label():
    assert fy_label(2026) == "FY2026"


@pytest.mark.parametrize("a,b,months", [
    (date(2025, 1, 31), date(2025, 2, 1), 1), (date(2025, 1, 1), date(2025, 1, 31), 0),
    (date(2024, 12, 15), date(2025, 1, 15), 1), (date(2024, 1, 15), date(2025, 1, 14), 12),
    (date(2025, 6, 1), date(2025, 3, 1), -3)])
def test_months_between_counts_calendar_months(a, b, months):
    assert months_between(a, b) == months
    assert month_index(b) - month_index(a) == months


def test_month_label():
    assert month_label(date(2025, 11, 2)) == "Nov 2025"


@pytest.mark.parametrize("value,edges,low,want", [
    (0, (24, 12, 6, 3), True, 5), (3, (24, 12, 6, 3), True, 5), (4, (24, 12, 6, 3), True, 4),
    (12, (24, 12, 6, 3), True, 3), (13, (24, 12, 6, 3), True, 2), (24, (24, 12, 6, 3), True, 2),
    (25, (24, 12, 6, 3), True, 1), (1, (2, 3, 5, 8), False, 1), (2, (2, 3, 5, 8), False, 2),
    (4, (2, 3, 5, 8), False, 3), (8, (2, 3, 5, 8), False, 5), (99, (2, 3, 5, 8), False, 5)])
def test_score_counts_edges_passed(value, edges, low, want):
    assert score(value, edges, lower_is_better=low) == want


@pytest.mark.parametrize("r,f,seg", [
    (5, 5, "champions"), (4, 4, "champions"), (5, 3, "loyal"), (3, 5, "loyal"),
    (3, 3, "loyal"), (5, 1, "recent one-gift"), (4, 1, "recent one-gift"),
    (4, 2, "promising"), (3, 1, "promising"), (3, 2, "promising"), (2, 3, "at risk"),
    (2, 5, "at risk"), (2, 2, "slipping"), (2, 1, "slipping"), (1, 3, "lapsed loyal"),
    (1, 5, "lapsed loyal"), (1, 2, "lapsed"), (1, 1, "lapsed")])
def test_segment_table(r, f, seg):
    assert segment_of(r, f) == seg


def test_every_score_pair_has_a_segment():
    assert {segment_of(r, f) for r in range(1, 6) for f in range(1, 6)} == set(SEGMENTS)


@pytest.mark.parametrize("last,largest,action,ask", [
    (2500, 2500, "renew", 2500),          # next rung $50 is 200% of the largest
    (2500, 5000, "upgrade", 5000),        # $50 within 150% of $50
    (5000, 5000, "renew", 5000),          # $100 above $75
    (5000, 10000, "upgrade", 10000),
    (10000, 10000, "upgrade", 15000),     # $150 is exactly 150% of $100
    (14999, 10000, "upgrade", 15000),
    (15000, 10000, "renew", 15000),
    (1000, 1000, "renew", 1000),          # $25 above $15
    (1000, 2000, "upgrade", 2500),
    (500000, 900000, "renew", 500000),    # no rung above the top
    (100, 1000000, "personal ask", None),
    (2500, 999999, "upgrade", 5000)])
def test_suggest_ask_rule(last, largest, action, ask):
    a, cents, why = suggest_ask(last, largest, POLICY)
    assert (a, cents) == (action, ask) and why


def test_suggest_ask_follows_policy_cap_and_ladder():
    pol = with_policy(cap_pct=300, ladder=(1000, 7000))
    assert suggest_ask(2500, 2500, pol)[:2] == ("upgrade", 7000)
    assert suggest_ask(2500, 2000, pol)[:2] == ("renew", 2500)
    assert suggest_ask(10, 10**9, with_policy(major_gift_cents=10**9))[0] == "personal ask"


@pytest.mark.parametrize("v,want", [(950, "$950"), (1500, "$1.5k"), (35000, "$35k"),
                                    (1234567, "$1.23M"), (-72000, "-$72k"), (0, "$0")])
def test_chart_dollar_labels(v, want):
    assert _d(v) == want


@pytest.mark.parametrize("f,want", [(Fraction(0), 0), (Fraction(1, 100), 1),
                                    (Fraction(1, 4), 2), (Fraction(1, 2), 4), (Fraction(1), 5)])
def test_heat_buckets(f, want):
    assert _heat(f) == want
