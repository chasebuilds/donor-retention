"""The generator: deterministic, plants each rule exactly, and looks like a real gift history."""

import re
from collections import Counter

import pytest
from demo_data import AN, CAMPAIGNS, COUNTS, DONORS, DS, GIFTS, INPUTS, PLEDGES, POLICY, T

from donor_retention.analysis import analyze
from donor_retention.demo import AS_OF, FYS, PLANTED, SEED, demo_inputs
from donor_retention.loader import load_text
from donor_retention.model import CAMPAIGN_COLUMNS, DONOR_COLUMNS, GIFT_COLUMNS, PLEDGE_COLUMNS
from donor_retention.rules import RULES


@pytest.mark.parametrize("rid", list(RULES))
def test_every_rule_fires_exactly_its_planted_count(rid):
    assert COUNTS[rid] == PLANTED[rid] > 0


def test_nothing_else_fires():
    assert set(COUNTS) == set(PLANTED) == set(RULES)
    assert sum(COUNTS.values()) == len(AN.findings) == sum(PLANTED.values()) == 45


def test_no_input_problems():
    assert DS.problems == [] and T["problems"] == 0


def test_generator_is_deterministic():
    assert demo_inputs(SEED) == INPUTS


def _shape(an):
    for p in an.pairs:
        new, rep = p.cat_rate("new"), p.cat_rate("repeat")
        if rep is not None:
            assert new is not None and rep - new > 0.3, (p.prev, new, rep)
        assert 0.4 < p.donor_rate < 0.65 and 0.4 < p.dollar_rate < 0.95


@pytest.mark.parametrize("seed", [7, 11, 2026, 99991])
def test_other_seeds_differ_but_still_plant_exactly(seed):
    other = demo_inputs(seed)
    assert other["gifts"] != INPUTS["gifts"]
    d = load_text(other, POLICY.as_of)
    an = analyze(d, POLICY)
    assert d.problems == [] and dict(Counter(f.rule for f in an.findings)) == PLANTED
    assert 3000 <= len(d.donors) <= 5000
    _shape(an)


@pytest.mark.parametrize("key,cols", [("donors", DONOR_COLUMNS), ("gifts", GIFT_COLUMNS),
                                      ("pledges", PLEDGE_COLUMNS),
                                      ("campaigns", CAMPAIGN_COLUMNS)])
def test_headers(key, cols):
    assert INPUTS[key].splitlines()[0] == ",".join(cols)


def test_size_of_the_demo():
    assert 3000 <= len(DS.donors) <= 5000
    assert 15000 <= len(GIFTS) <= 30000
    assert sum(len(v.encode("utf-8")) for v in INPUTS.values()) < 5_000_000


def test_five_fiscal_years_to_the_as_of_date():
    assert AN.fys == list(FYS) and AN.as_of == AS_OF and not any(y.partial for y in AN.years)
    assert min(r["date"] for r in GIFTS) >= "2021-07-01"


def test_first_year_retention_is_clearly_lower_than_repeat():
    _shape(AN)


def test_demo_dollar_retention_beats_donor_retention():
    assert all(p.dollar_rate > p.donor_rate for p in AN.pairs)


def test_every_year_has_new_donors_major_gifts_in_kind_soft_credits_and_refunds():
    for y in AN.years:
        assert y.cats["new"] > 500 and y.major_gifts >= 1
        assert y.inkind[0] > 0 and y.soft[0] > 0 and y.refunds[0] > 0


def test_a_monthly_program_with_churn():
    last = AN.monthly_years[-1]
    assert last["donors"] >= 100 and 0.05 < last["churn"] < 0.3 and last["missed"] > 0
    assert all(T["monthly"][s] > 0 for s in ("active", "lagging", "stopped"))


def test_a_few_campaigns_of_each_kind():
    kinds = Counter(r["kind"] for r in CAMPAIGNS)
    assert len(CAMPAIGNS) <= 25
    assert {"event", "year-end", "appeal", "giving-day", "capital", "general",
            "monthly"} == set(kinds)


def test_pledges_paid_in_installments():
    p = AN.pledges
    assert 10 <= p["count"] <= 40 and 0 < p["fully_paid"] < p["count"] and p["open"] > 0


def test_households_exist_but_are_off_by_default():
    assert T["households"] > 200 and not T["merge_households"]


@pytest.mark.parametrize("col,pattern,rows", [
    ("donor_id", r"D\d{5}", DONORS), ("donor_id", r"D\d{5}", GIFTS),
    ("gift_id", r"G\d{7}", GIFTS), ("pledge_id", r"P\d{4}", PLEDGES),
    ("household_id", r"(H\d{5})?", DONORS), ("region", r"R[1-5]", DONORS),
    ("amount_cents", r"-?\d+", GIFTS), ("date", r"\d{4}-\d{2}-\d{2}", GIFTS)])
def test_id_and_value_formats(col, pattern, rows):
    assert all(re.fullmatch(pattern, r[col]) for r in rows), col


def test_gifts_sorted_by_date_and_donors_by_id():
    dates = [r["date"] for r in GIFTS]
    assert dates == sorted(dates)
    ids = [r["donor_id"] for r in DONORS]
    assert ids == sorted(ids)


def test_only_planted_gifts_are_after_as_of():
    late = [r for r in GIFTS if r["date"] > str(AS_OF)]
    assert len(late) == PLANTED["DR007"]


def test_refunds_are_negative_and_point_back():
    ids = {r["gift_id"] for r in GIFTS}
    refunds = [r for r in GIFTS if r["type"] == "refund"]
    assert refunds and all(int(r["amount_cents"]) < 0 for r in refunds)
    assert sum(1 for r in refunds if r["refund_of"] not in ids) == 2  # planted DR003


def test_amounts_are_mostly_round_dollars():
    one_time = [int(r["amount_cents"]) for r in GIFTS if r["type"] == "one-time"]
    assert sum(1 for c in one_time if c % 100 == 0) / len(one_time) > 0.99


def test_planted_constants_cover_every_rule():
    assert set(PLANTED) == set(RULES)
