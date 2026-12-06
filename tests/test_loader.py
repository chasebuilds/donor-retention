"""Reading the CSVs: missing columns stop the run, unreadable rows become problems, readable
rows are kept as given."""

from datetime import date

import pytest
from helpers import campaign, donor, ds, gift, pledge, problems, texts

from donor_retention.loader import InputError, load, load_text, read_folder
from donor_retention.model import COLUMNS, FILES


@pytest.mark.parametrize("name,col", [(n, c) for n, cols in COLUMNS.items() for c in cols])
def test_missing_column_stops_the_run(name, col):
    t = texts(gifts=[gift()], pledges=[pledge()])
    head, rest = t[name].split("\n", 1)
    t[name] = ",".join(h for h in head.split(",") if h != col) + "\n"
    with pytest.raises(InputError, match=f"{FILES[name]} is missing column {col}"):
        load_text(t)


@pytest.mark.parametrize("name", ["donors", "gifts", "campaigns"])
def test_required_files(name):
    t = texts()
    del t[name]
    with pytest.raises(InputError, match="is required"):
        load_text(t)


def test_pledges_file_is_optional():
    d = ds(gifts=[gift(kind="pledge-payment", pledge="P9")])
    assert not d.has_pledges and d.problems == [] and d.gifts[0].pledge == "P9"


def test_extra_columns_and_column_order_are_fine():
    t = texts(gifts=[gift()])
    head, rest = t["donors"].split("\n", 1)
    cols = head.split(",")
    t["donors"] = ",".join(reversed(cols)) + ",note\n" + "\n".join(
        ",".join(reversed(r.split(","))) + ",x" for r in rest.strip().split("\n")) + "\n"
    d = load_text(t)
    assert d.donors["D00001"].first == date(2021, 7, 1) and d.problems == []


def test_bom_and_whitespace_are_stripped():
    t = texts(gifts=[gift()])
    t["gifts"] = "﻿" + t["gifts"].replace("D00001", " D00001 ")
    d = load_text(t)
    assert d.gifts[0].donor == "D00001"


@pytest.mark.parametrize("field,value,text", [
    ("donor_id", "", "donor_id is blank"), ("date", "", "date is blank"),
    ("amount_cents", "", "amount_cents is blank"), ("type", "", "type is blank"),
    ("gift_id", "", "gift_id is blank"), ("date", "2025-02-30", "not a real date"),
    ("date", "9/1/2025", "is not YYYY-MM-DD"), ("amount_cents", "25.00", "whole number of cents"),
    ("amount_cents", "$25", "whole number of cents"), ("amount_cents", "1e3", "whole number"),
    ("type", "cash", "must be one of"), ("type", "pledge", "must be one of")])
def test_unreadable_gift_rows_are_problems(field, value, text):
    g = gift()
    g[field] = value
    if field == "gift_id":
        g["gift_id"] = ""
        t = texts(gifts=[g])
        t["gifts"] = t["gifts"].replace("G00001", "")
        d = load_text(t)
    else:
        d = ds(gifts=[g])
    assert len(d.problems) == 1 and text in d.problems[0].text and d.gifts == []
    assert d.problems[0].file == "gifts.csv" and d.problems[0].line == 2


def test_negative_and_zero_amounts_load():
    d = ds(gifts=[gift(cents=-500), gift(cents=0)])
    assert [g.amount for g in d.gifts] == [-500, 0] and d.problems == []


def test_gift_type_is_case_insensitive():
    assert ds(gifts=[gift(kind="One-Time")]).gifts[0].type == "one-time"


def test_soft_credit_needs_a_source():
    assert problems(gifts=[gift(kind="soft-credit")]) == ["a soft credit needs soft_credit_from"]


def test_soft_credit_and_refund_fields_only_kept_for_their_type():
    d = ds(gifts=[gift(soft="D00002", pledge="P1"), gift(kind="soft-credit", soft="D00002")])
    assert d.gifts[0].soft_from == "" and d.gifts[0].pledge == ""
    assert d.gifts[1].soft_from == "D00002"


def test_pledge_payment_to_unknown_pledge_is_a_problem_when_pledges_given():
    d = ds(gifts=[gift(kind="pledge-payment", pledge="P9")], pledges=[pledge()])
    assert [p.text for p in d.problems] == ["pledge P9 is not in pledges.csv"]


def test_pledge_payment_with_no_pledge_id_is_fine():
    assert ds(gifts=[gift(kind="pledge-payment")], pledges=[pledge()]).problems == []


@pytest.mark.parametrize("row,text", [
    (pledge(cents=0), "must be above 0"), (pledge(cents=-5), "must be above 0"),
    (pledge(day=""), "date is blank"), (pledge(pid=""), "pledge_id is blank")])
def test_bad_pledges(row, text):
    d = ds(pledges=[row])
    assert text in d.problems[0].text and d.problems[0].file == "pledges.csv"


def test_duplicate_pledge():
    d = ds(pledges=[pledge(), pledge()])
    assert [p.text for p in d.problems] == ["duplicate pledge P0001"] and len(d.pledges) == 1


@pytest.mark.parametrize("row,text", [
    (campaign(start=""), "start_date is blank"), (campaign(kind=""), "kind is blank"),
    (campaign(start="2025-07-01", end="2025-06-30"), "end_date is before start_date"),
    (campaign(end="soon"), "end_date")])
def test_bad_campaigns(row, text):
    d = ds(campaigns=[row])
    assert text in d.problems[0].text and d.campaigns == {}


def test_duplicate_campaign():
    d = ds(campaigns=[campaign(), campaign()])
    assert [p.text for p in d.problems] == ["duplicate campaign C1"]


def test_open_ended_campaign():
    assert ds().campaigns["C1"].end is None


@pytest.mark.parametrize("row,text", [(donor(first=""), "first_gift_date is blank"),
                                      (donor(did=""), "donor_id is blank"),
                                      (donor(first="July 2021"), "first_gift_date")])
def test_bad_donors(row, text):
    d = ds(donors=[row])
    assert text in d.problems[0].text and d.donors == {}


@pytest.mark.parametrize("a,b", [("", ""), ("H1", "H1"), ("H1", ""), ("", "H1")])
def test_repeated_donor_without_a_household_conflict_is_a_problem(a, b):
    d = ds(donors=[donor(hh=a), donor(hh=b)])
    assert [p.text for p in d.problems] == ["duplicate donor D00001 (first on line 2)"]
    assert d.conflicts == []


def test_repeated_donor_in_another_household_is_a_conflict_not_a_problem():
    d = ds(donors=[donor(hh="H1"), donor(hh="H2")])
    assert d.problems == [] and len(d.conflicts) == 1 and d.donors["D00001"].household == "H1"


def test_as_of_defaults_to_latest_gift():
    t = texts(gifts=[gift("2022-01-05"), gift("2023-03-01")])
    assert load_text(t).as_of == date(2023, 3, 1)
    assert load_text(texts()).as_of is None
    assert load_text(t, date(2024, 1, 1)).as_of == date(2024, 1, 1)


def test_problems_sorted_by_file_then_line():
    d = ds(donors=[donor(first="x"), donor("D2")], gifts=[gift(cents="x"), gift(kind="bad")],
           campaigns=[campaign(start="")])
    assert [(p.file, p.line) for p in d.problems] == [("donors.csv", 2), ("gifts.csv", 2),
                                                      ("gifts.csv", 3), ("campaigns.csv", 2)]


def test_row_counts():
    d = ds(gifts=[gift(), gift()], pledges=[pledge()])
    assert d.rows == {"donors": 1, "gifts": 2, "pledges": 1, "campaigns": 1}


def test_read_folder_and_load(tmp_path):
    for k, v in texts(gifts=[gift()]).items():
        (tmp_path / FILES[k]).write_text(v, encoding="utf-8")
    assert set(read_folder(tmp_path)) == {"donors", "gifts", "campaigns"}
    assert len(load(tmp_path).gifts) == 1


def test_missing_required_file_in_folder(tmp_path):
    (tmp_path / "donors.csv").write_text("donor_id\n", encoding="utf-8")
    with pytest.raises(InputError, match="cannot read gifts.csv"):
        read_folder(tmp_path)
