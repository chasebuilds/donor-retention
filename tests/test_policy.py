"""The policy file: the built-in example, defaults, and every kind of bad value."""

from datetime import date

import pytest

from donor_retention.policy import (
    POLICY_TOML,
    PolicyError,
    default_policy,
    load_policy,
    parse_policy,
)


def test_built_in_policy_values():
    p = default_policy()
    assert p.as_of == date(2026, 6, 30) and p.start_month == 7 and p.sybunt_years == 4
    assert p.merge_households is False and p.major_gift_cents == 1000000
    assert p.stopped_after_missed == 3 and p.cap_pct == 150 and p.window_years == 3
    assert p.ladder == (2500, 5000, 10000, 15000, 25000, 50000, 100000, 250000, 500000)
    assert p.recency_max == (24, 12, 6, 3) and p.frequency_min == (2, 3, 5, 8)
    assert p.monetary_min == (5000, 25000, 100000, 500000)


def test_empty_policy_uses_defaults():
    p = parse_policy("")
    d = default_policy()
    assert p.name == "Unnamed policy" and p.as_of is None
    assert (p.start_month, p.ladder, p.recency_max) == (d.start_month, d.ladder, d.recency_max)


def test_policy_says_it_is_illustrative():
    assert "ILLUSTRATIVE EXAMPLE" in POLICY_TOML and "not\n# financial, tax or legal" in \
        POLICY_TOML


def test_as_of_as_toml_date():
    assert parse_policy("[policy]\nas_of = 2025-12-31\n").as_of == date(2025, 12, 31)


def test_merge_households_switch():
    assert parse_policy("[donors]\nmerge_households = true\n").merge_households is True


@pytest.mark.parametrize("text,msg", [
    ("[policy\n", "not valid TOML"),
    ("[other]\n", "unknown policy section 'other'"),
    ("policy = 3\n", "must be a table"),
    ("[policy]\ncolor = 'x'\n", "unknown key policy.color"),
    ("[policy]\nname = ''\n", "non-empty string"),
    ("[policy]\nname = 5\n", "non-empty string"),
    ("[policy]\nas_of = 'June'\n", "policy.as_of"),
    ("[policy]\nas_of = 5\n", "YYYY-MM-DD string"),
    ("[fiscal]\nstart_month = 13\n", "outside 1 to 12"),
    ("[fiscal]\nstart_month = 0\n", "outside 1 to 12"),
    ("[fiscal]\nstart_month = 'July'\n", "must be a whole number"),
    ("[fiscal]\nstart_month = true\n", "must be a whole number"),
    ("[fiscal]\nyear = 1\n", "unknown key fiscal.year"),
    ("[lapse]\nsybunt_years = 0\n", "outside 1 to 20"),
    ("[donors]\nmerge_households = 'yes'\n", "true or false"),
    ("[donors]\nmajor_gift_cents = 0\n", "outside"),
    ("[recurring]\nstopped_after_missed = 0\n", "outside 1 to 24"),
    ("[asks]\ncap_pct = 99\n", "outside 100 to 1000"),
    ("[asks]\nladder_cents = []\n", "non-empty list"),
    ("[asks]\nladder_cents = 5\n", "non-empty list"),
    ("[asks]\nladder_cents = [100, 100]\n", "strictly increasing"),
    ("[asks]\nladder_cents = [500, 100]\n", "strictly increasing"),
    ("[asks]\nladder_cents = [0, 100]\n", "outside"),
    ("[asks]\nladder_cents = [1.5]\n", "whole number"),
    ("[rfm]\nrecency_max_months = [3, 6, 12, 24]\n", "strictly decreasing"),
    ("[rfm]\nrecency_max_months = [24, 12, 6]\n", "exactly 4 values"),
    ("[rfm]\nfrequency_min = [8, 5, 3, 2]\n", "strictly increasing"),
    ("[rfm]\nmonetary_min_cents = [1, 2, 3, 4, 5]\n", "exactly 4 values"),
    ("[rfm]\nwindow_years = 21\n", "outside 1 to 20"),
    ("[rfm]\nbins = 3\n", "unknown key rfm.bins")])
def test_bad_policies(text, msg):
    with pytest.raises(PolicyError, match=msg):
        parse_policy(text)


def test_load_policy(tmp_path):
    p = tmp_path / "p.toml"
    p.write_text("[fiscal]\nstart_month = 1\n", encoding="utf-8")
    assert load_policy(p).start_month == 1
    assert load_policy(None) == default_policy()
    with pytest.raises(PolicyError, match="cannot read policy"):
        load_policy(tmp_path / "missing.toml")
