"""Invariants checked one item at a time across the whole demo: every finding points at the
row it names, every year and pair adds up, every cohort shrinks, and every ask follows the rule."""

from datetime import date

import pytest
from demo_data import AN, INPUTS, POLICY

from donor_retention.analysis import GAINS, LOSSES, MOVES, suggest_ask
from donor_retention.dates import fiscal_year

LINES = {f"{k}.csv": INPUTS[k].splitlines() for k in ("donors", "gifts")}


def _ids(items, key):
    return [key(x) for x in items]


@pytest.mark.parametrize("f", AN.findings, ids=_ids(AN.findings, lambda f: f"{f.rule}-{f.ref}"))
def test_finding_points_at_its_row(f):
    file, _ = f.ref.split(":")
    row = LINES[file][f.line - 1].split(",")
    assert row[0 if file == "donors.csv" else 1] == f.donor
    if file == "gifts.csv":
        assert row[2] == f.date


@pytest.mark.parametrize("y", AN.years, ids=_ids(AN.years, lambda y: f"FY{y.fy}"))
def test_year_adds_up(y):
    assert sum(y.cats.values()) == y.donors
    assert sum(y.cat_dollars.values()) == y.dollars
    assert y.gifts >= y.donors > 0 and y.major_dollars <= y.dollars
    givers = [u for u in AN.units.values() if u.gave(y.fy)]
    assert len(givers) == y.donors and sum(u.dollars[y.fy] for u in givers) == y.dollars


@pytest.mark.parametrize("p", AN.pairs, ids=_ids(AN.pairs, lambda p: f"FY{p.prev}-FY{p.cur}"))
def test_pair_waterfall_adds_up(p):
    assert p.prev_dollars + sum(p.move_dollars.values()) == p.cur_dollars
    m = p.moves
    assert p.prev_donors + m["new"] + m["reactivated"] - m["lapsed"] == p.cur_donors
    assert m["upgraded"] + m["same"] + m["downgraded"] == p.retained
    assert set(MOVES) == set(GAINS) | set(LOSSES) | {"same"}
    assert all(p.move_dollars[k] >= 0 for k in GAINS)
    assert all(p.move_dollars[k] <= 0 for k in LOSSES)


@pytest.mark.parametrize("p", AN.pairs, ids=_ids(AN.pairs, lambda p: f"FY{p.prev}-FY{p.cur}"))
def test_pair_rates_are_bounded(p):
    assert 0 <= p.retained <= p.prev_donors and 0 < p.donor_rate <= 1
    assert 0 <= p.retained_dollars <= p.cur_dollars
    assert sum(n for _, n in p.by_cat.values()) == p.retained


@pytest.mark.parametrize("c", AN.cohorts, ids=_ids(AN.cohorts, lambda c: f"FY{c[0]}"))
def test_cohort_starts_full_and_never_exceeds_its_size(c):
    fy, size, gave = c
    assert gave[0] == size > 0 and all(0 <= n <= size for n in gave[1:])
    assert len(gave) == AN.fys[-1] - fy + 1


@pytest.mark.parametrize("r", AN.upgrades[:100], ids=_ids(AN.upgrades[:100], lambda r: r["unit"]))
def test_upgrade_follows_the_ask_rule(r):
    action, ask, why = suggest_ask(r["last_gift_cents"], r["largest_cents"], POLICY)
    assert (action, ask, why) == (r["action"], r["ask_cents"], r["reason"])
    u = AN.units[r["unit"]]
    assert u.last[0] == date.fromisoformat(r["last_gift"]) and u.largest == r["largest_cents"]
    if action == "upgrade":
        assert ask > r["last_gift_cents"] and ask * 100 <= r["largest_cents"] * POLICY.cap_pct


@pytest.mark.parametrize("r", AN.lybunt[:100], ids=_ids(AN.lybunt[:100], lambda r: r["unit"]))
def test_lybunt_row_gave_last_year_and_not_this_year(r):
    u = AN.units[r["unit"]]
    cur = fiscal_year(AN.as_of, POLICY.start_month)
    assert u.gave(cur - 1) and not u.gave(cur)
    assert r["last_fy_cents"] == u.dollars[cur - 1] > 0
    assert fiscal_year(date.fromisoformat(r["last_gift"]), POLICY.start_month) == cur - 1
