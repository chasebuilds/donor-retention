"""Text, JSON and CSV output, and story lines that appear only when the data supports them."""

import csv
import io
import json
from datetime import date

import pytest
from demo_data import AN
from helpers import donor, donors, gift, monthly, run, with_policy

from donor_retention.reports import (
    CAVEAT,
    FINDING_COLUMNS,
    LYBUNT_COLUMNS,
    NOTE,
    SEGMENT_COLUMNS,
    SYBUNT_COLUMNS,
    UPGRADE_COLUMNS,
    findings_csv,
    lybunt_csv,
    problems_csv,
    segments_csv,
    story_lines,
    sybunt_csv,
    to_dict,
    to_json,
    to_text,
    upgrades_csv,
)


def run23(**kw):
    """The small scenarios end in FY2023, so the headline pair is FY2022 to FY2023."""
    return run(policy=with_policy(as_of=date(2023, 6, 30)), **kw)


def rows(text):
    return list(csv.DictReader(io.StringIO(text)))


@pytest.mark.parametrize("fn,cols", [(findings_csv, FINDING_COLUMNS),
                                     (lybunt_csv, LYBUNT_COLUMNS),
                                     (sybunt_csv, SYBUNT_COLUMNS),
                                     (upgrades_csv, UPGRADE_COLUMNS),
                                     (segments_csv, SEGMENT_COLUMNS)])
def test_csv_headers_and_row_counts(fn, cols):
    text = fn(AN)
    assert text.splitlines()[0] == ",".join(cols) and "\r" not in text
    n = {findings_csv: len(AN.findings), lybunt_csv: len(AN.lybunt),
         sybunt_csv: len(AN.sybunt), upgrades_csv: len(AN.upgrades),
         segments_csv: len(AN.rfm)}[fn]
    assert len(rows(text)) == n


def test_money_columns_are_integer_cents():
    for r in rows(lybunt_csv(AN)) + rows(upgrades_csv(AN)):
        for k, v in r.items():
            if k.endswith("_cents") and v:
                assert v.lstrip("-").isdigit(), (k, v)


def test_upgrade_rows_ranked_and_flagged():
    r = rows(upgrades_csv(AN))
    assert [int(x["rank"]) for x in r] == list(range(1, len(r) + 1))
    assert {x["lybunt"] for x in r} <= {"Y", "N"}
    assert all(x["ask_cents"] == "" for x in r if x["action"] == "personal ask")


def test_problems_csv():
    from donor_retention.model import Problem

    assert problems_csv([Problem("gifts.csv", 3, "bad")]) == "file,line,problem\ngifts.csv,3,bad\n"


def test_json_is_valid_and_complete():
    data = json.loads(to_json(AN))
    assert data["tool"] == "donor-retention" and data["note"] == NOTE
    assert len(data["years"]) == 5 and len(data["retention"]) == 4
    assert data["story_lines"] == story_lines(AN)
    assert set(data["rules"]) == {f"DR{n:03d}" for n in range(1, 13)}


def test_json_fractions_are_strings():
    d = json.loads(to_json(AN))
    assert isinstance(d["retention"][0]["donor_pct"], str)
    assert isinstance(d["monthly"]["years"][0]["churn"], str)


def test_to_dict_keeps_cents_as_integers():
    d = to_dict(AN)
    assert all(isinstance(y["dollars_cents"], int) for y in d["years"])


def test_text_report():
    text = to_text(AN)
    assert text.startswith("donor-retention ") and NOTE in text and CAVEAT in text
    for line in story_lines(AN):
        assert f"- {line}" in text
    assert "Gains and losses, FY2025 to FY2026:" in text and "DR012" in text


def _first_year(new_kept, repeat_kept):
    """20 first-year donors and 20 repeat donors in FY2022; the given counts give again."""
    d, g = [], []
    for i in range(20):
        d += [donor(f"N{i:02d}", "2021-08-01"), donor(f"R{i:02d}", "2019-01-01")]
        g += [gift("2021-09-01", 5000, f"N{i:02d}"), gift("2020-09-01", 5000, f"R{i:02d}"),
              gift("2021-09-01", 5000, f"R{i:02d}")]
        if i < new_kept:
            g.append(gift("2022-09-01", 5000, f"N{i:02d}"))
        if i < repeat_kept:
            g.append(gift("2022-09-01", 5000, f"R{i:02d}"))
    return [ln for ln in story_lines(run23(donors=d, gifts=g)) if ln.startswith("First-year")]


def test_first_year_story_lower():
    (line,) = _first_year(4, 15)
    assert "renewed at 20% (20 donors), against 75% for repeat donors (20)" in line
    assert "first renewal is where most donors are lost" in line


def test_first_year_story_close():
    assert _first_year(10, 10) == ["First-year donors renewed at 50%, close to the 50% for "
                                   "repeat donors."]


def test_first_year_story_higher():
    (line,) = _first_year(15, 5)
    assert "above the 25% for repeat donors, which is unusual" in line


def test_first_year_story_needs_twenty_of_each():
    d = donors("A", "B")
    g = [gift("2021-09-01", 5000, "A"), gift("2022-09-01", 5000, "A")]
    assert not [ln for ln in story_lines(run23(donors=d, gifts=g)) if "First-year" in ln]


def test_story_skips_monthly_major_and_quality_without_data():
    an = run23(gifts=[gift("2021-09-01"), gift("2022-09-01")])
    text = " ".join(story_lines(an))
    assert "donor retention of 100%" in text
    for word in ("monthly", "or more made up", "data-quality", "In-kind", "LYBUNT", "SYBUNT"):
        assert word not in text, word


def test_story_monthly_line():
    an = run(gifts=monthly(2025, 7, 12) + [gift("2022-09-01")])
    (line,) = [ln for ln in story_lines(an) if "monthly donor" in ln]
    assert line.startswith("1 monthly donor gave in FY2026; 0 of them")
    assert "0 monthly payments were missed" in line


def test_story_waterfall_wording_tracks_the_numbers():
    gain = run23(gifts=[gift("2021-09-01", 100), gift("2022-09-01", 900)])
    loss = run23(gifts=[gift("2021-09-01", 900), gift("2022-09-01", 100)])
    assert "so the gains covered the losses" in " ".join(story_lines(gain))
    assert "did not cover the losses" in " ".join(story_lines(loss))


def test_story_singular_finding():
    an = run23(gifts=[gift("2021-09-01"), gift("2022-09-01"), gift(cents=0)])
    assert "1 data-quality finding needs a look; 1 of them left a row out" in \
        " ".join(story_lines(an))


def test_partial_year_story_says_through():
    an = run(gifts=[gift("2021-09-01"), gift("2022-09-01")],
             policy=with_policy(as_of=date(2022, 12, 31)))
    assert "In FY2023, 1 donor gave $50 in 1 gifts through 2022-12-31" in story_lines(an)[0]
