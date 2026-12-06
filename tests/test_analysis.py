"""The metrics on hand-built gift histories: retention, categories, gains and losses,
cohorts, LYBUNT and SYBUNT, monthly giving, RFM, asks, households and what is left out."""

from datetime import date
from fractions import Fraction

import pytest
from helpers import (
    POLICY,
    campaign,
    donor,
    donors,
    gift,
    monthly,
    pledge,
    run,
    with_policy,
)

from donor_retention.analysis import MOVES
from donor_retention.loader import InputError, load_text


def gave(did, *fys, cents=5000, day="09-01"):
    """One gift per fiscal year, on day of the first calendar year of that FY (Jul start)."""
    return [gift(f"{fy - 1}-{day}", cents, did) for fy in fys]


def history(plan, first="2021-07-01"):
    """plan: {donor: [fiscal years]} or {donor: {fy: cents}}."""
    ds_, gs = [], []
    for did, fys in plan.items():
        ds_.append(donor(did, first))
        if isinstance(fys, dict):
            gs += [g for fy, c in fys.items() for g in gave(did, fy, cents=c)]
        else:
            gs += gave(did, *fys)
    return ds_, gs


def an_of(plan, policy=POLICY, first="2021-07-01"):
    d, g = history(plan, first)
    return run(donors=d, gifts=g, policy=policy)


# Retention


def test_donor_retention():
    an = an_of({"D1": [2022, 2023], "D2": [2022, 2023], "D3": [2022, 2023], "D4": [2022]})
    p = an.pairs[0]
    assert (p.prev, p.cur, p.prev_donors, p.retained) == (2022, 2023, 4, 3)
    assert p.donor_rate == Fraction(3, 4)


def test_dollar_retention_uses_returning_donors_dollars_over_all_last_year_dollars():
    an = an_of({"D1": {2022: 10000, 2023: 20000}, "D2": {2022: 10000}, "D3": {2023: 99900}})
    p = an.pairs[0]
    assert p.dollar_rate == Fraction(20000, 20000) and p.prev_dollars == 20000
    assert p.retained_dollars == 20000 and p.cur_dollars == 119900


def test_gift_retention():
    d, g = history({"D1": [2022, 2023], "D2": [2022]})
    g += [gift("2022-02-01", 100, "D1"), gift("2022-11-01", 100, "D1"),
          gift("2022-12-01", 100, "D1")]
    p = run(donors=d, gifts=g).pairs[0]
    assert (p.prev_gifts, p.retained_gifts) == (3, 3) and p.gift_rate == 1


def test_no_pairs_with_one_year():
    an = an_of({"D1": [2022]}, with_policy(as_of=date(2022, 6, 30)))
    assert an.fys == [2022] and an.pairs == [] and an.headline is None
    assert set(an.story) == {"year"}


def test_fiscal_years_run_from_first_gift_to_as_of():
    assert an_of({"D1": [2023]}).fys == [2023, 2024, 2025, 2026]


# Categories


def test_categories_new_repeat_reactivated_and_returning():
    an = an_of({"D1": [2022, 2023, 2024], "D2": [2022, 2024], "D3": [2024]},
               first="2021-07-01")
    an2 = an_of({"D9": [2022]}, first="2019-01-01")
    assert an.year(2022).cats == {"new": 2, "repeat": 0, "reactivated": 0, "returning": 0}
    # D3's first gift date is in FY2022, so a first gift in FY2024 is a reactivation.
    assert an.year(2024).cats == {"new": 0, "repeat": 1, "reactivated": 2, "returning": 0}
    assert an2.year(2022).cats["returning"] == 1


def test_new_donor_in_later_year():
    d = [donor("D1", "2021-07-01"), donor("D2", "2022-09-01")]
    g = gave("D1", 2022, 2023) + gave("D2", 2023)
    assert run(donors=d, gifts=g).year(2023).cats == {"new": 1, "repeat": 1,
                                                      "reactivated": 0, "returning": 0}


def test_first_year_versus_repeat_retention():
    d = [donor("D1", "2019-01-01"), donor("D2", "2019-01-01"), donor("N1", "2022-08-01"),
         donor("N2", "2022-08-01"), donor("N3", "2022-08-01")]
    g = gave("D1", 2022, 2023, 2024) + gave("D2", 2022, 2023, 2024) + gave("N1", 2023, 2024) \
        + gave("N2", 2023) + gave("N3", 2023)
    p = run(donors=d, gifts=g).pairs[1]
    assert p.by_cat["new"] == (3, 1) and p.by_cat["repeat"] == (2, 2)
    assert p.cat_rate("new") == Fraction(1, 3) and p.cat_rate("reactivated") is None


# Gains and losses


def test_every_move():
    d, g = history({"UP": {2022: 1000, 2023: 3000}, "SAME": {2022: 1000, 2023: 1000},
                    "DOWN": {2022: 3000, 2023: 1000}, "LAPSE": {2022: 2000}})
    d += [donor("NEW", "2022-08-01"), donor("BACK", "2019-01-01")]
    g += gave("NEW", 2023, cents=500) + gave("BACK", 2023, cents=700)
    an = run(donors=d, gifts=g)
    p = an.pairs[0]
    assert p.moves == {"new": 1, "reactivated": 1, "upgraded": 1, "same": 1, "downgraded": 1,
                       "lapsed": 1}
    assert p.move_dollars == {"new": 500, "reactivated": 700, "upgraded": 2000, "same": 0,
                              "downgraded": -2000, "lapsed": -2000}


def test_waterfall_adds_up():
    an = an_of({"A": {2022: 100, 2023: 900}, "B": {2022: 5000}, "C": {2023: 50, 2024: 70},
                "D": {2022: 10, 2023: 10, 2024: 5}})
    for p in an.pairs:
        assert p.prev_dollars + sum(p.move_dollars.values()) == p.cur_dollars
        assert p.prev_donors + p.moves["new"] + p.moves["reactivated"] - p.moves["lapsed"] \
            == p.cur_donors
        assert set(p.moves) == set(MOVES)


# Cohorts


def test_cohort_triangle():
    d = [donor("A", "2021-08-01"), donor("B", "2021-08-01"), donor("C", "2022-08-01")]
    g = gave("A", 2022, 2024) + gave("B", 2022, 2023) + gave("C", 2023)
    an = run(donors=d, gifts=g)
    assert an.cohorts == [(2022, 2, [2, 1, 1, 0, 0]), (2023, 1, [1, 0, 0, 0])]


def test_donors_acquired_before_the_data_are_in_no_cohort():
    assert an_of({"A": [2022, 2023]}, first="2018-01-01").cohorts == []


# LYBUNT and SYBUNT


def test_lybunt_is_last_year_not_this_year():
    an = an_of({"A": {2025: 5000}, "B": {2025: 9000, 2026: 100}, "C": {2025: 7000},
                "D": {2024: 100}})
    assert [r["unit"] for r in an.lybunt] == ["C", "A"]
    assert an.lybunt[0]["last_fy_cents"] == 7000 and an.totals["lybunt_cents"] == 12000


def test_lybunt_row_fields():
    d = [donor("A")]
    g = gave("A", 2023, cents=1000) + [gift("2025-03-01", 4000, "A"),
                                       gift("2025-05-01", 2500, "A")]
    r = run(donors=d, gifts=g).lybunt[0]
    assert r == {"unit": "A", "last_fy_cents": 6500, "last_gift": "2025-05-01",
                 "last_gift_cents": 2500, "lifetime_cents": 7500, "years": 2,
                 "largest_cents": 4000}


def test_sybunt_window_follows_policy():
    plan = {"A": [2022], "B": [2023], "C": [2024], "D": [2025], "E": [2024, 2026]}
    an = an_of(plan)
    assert [r["unit"] for r in an.sybunt] == ["C", "B", "A"]
    assert [r["unit"] for r in an_of(plan, with_policy(sybunt_years=1)).sybunt] == ["C"]
    assert an.sybunt[0]["last_fy"] == 2024


# Monthly giving


def test_monthly_missed_payments_and_active_status():
    an = run(gifts=monthly(2025, 7, 12, skip=(3, 4)), policy=with_policy(
        as_of=date(2026, 6, 30)))
    m = an.monthly[0]
    assert (m.payments, m.missed, m.status, m.missed_now) == (10, 2, "active", 0)
    assert an.monthly_years[-1]["missed"] == 2


@pytest.mark.parametrize("last_month,status,missed", [(6, "active", 0), (5, "active", 0),
                                                      (4, "lagging", 1), (3, "lagging", 2),
                                                      (2, "stopped", 3), (1, "stopped", 4)])
def test_monthly_status_as_of(last_month, status, missed):
    an = run(gifts=monthly(2026, 1, last_month))
    assert (an.monthly[0].status, an.monthly[0].missed_now) == (status, missed)


def test_stopped_after_missed_follows_policy():
    an = run(gifts=monthly(2026, 1, 2), policy=with_policy(stopped_after_missed=5))
    assert an.monthly[0].status == "lagging"


def test_monthly_churn_by_year():
    g = monthly(2022, 1, 4) + monthly(2022, 1, 60, donor="D2") + monthly(2023, 1, 3,
                                                                          donor="D3")
    an = run(donors=donors("D00001", "D2", "D3"), gifts=g)
    rows = {r["fy"]: r for r in an.monthly_years}
    assert (rows[2022]["donors"], rows[2022]["stopped"], rows[2022]["starters"]) == (2, 1, 2)
    assert rows[2022]["churn"] == Fraction(1, 2)
    assert (rows[2023]["donors"], rows[2023]["stopped"], rows[2023]["starters"]) == (2, 1, 1)
    assert an.totals["monthly"] == {"active": 1, "lagging": 0, "stopped": 2}


# RFM


def test_rfm_scores_and_segment():
    g = [gift(f"2026-0{m}-01", 30000) for m in range(1, 7)] + [gift("2025-02-01", 30000)]
    r = run(gifts=g).rfm[0]
    assert (r["months"], r["gifts"], r["cents"]) == (0, 7, 210000)
    assert (r["r"], r["f"], r["m"], r["segment"]) == (5, 4, 4, "champions")


def test_rfm_window_drops_old_gifts():
    an = run(donors=donors("A", "B"), gifts=[gift("2022-01-01", 5000, "A"),
                                               gift("2024-01-01", 5000, "B")])
    assert [r["unit"] for r in an.rfm] == ["B"]
    assert an.rfm[0]["months"] == 29 and an.rfm[0]["segment"] == "lapsed"


def test_rfm_rows_sorted_by_segment_then_m():
    g = [gift("2026-06-01", 100, "A"), gift("2026-06-01", 900000, "B"),
         gift("2024-01-01", 100, "C")]
    an = run(donors=donors("A", "B", "C"), gifts=g)
    assert [r["unit"] for r in an.rfm] == ["B", "A", "C"]


# Asks


def test_asks_are_for_donors_who_gave_last_year_or_this_year():
    g = [gift("2025-03-01", 5000, "A"), gift("2026-03-01", 2500, "B"),
         gift("2024-03-01", 5000, "C")]
    an = run(donors=donors("A", "B", "C"), gifts=g)
    rows = {r["unit"]: r for r in an.upgrades}
    assert set(rows) == {"A", "B"} and rows["A"]["lybunt"] and not rows["B"]["lybunt"]
    assert rows["A"]["action"] == "renew" and rows["A"]["ask_cents"] == 5000


def test_ask_uses_last_gift_and_largest_gift():
    g = [gift("2025-03-01", 10000, "A"), gift("2026-03-01", 5000, "A")]
    r = run(donors=donors("A"), gifts=g).upgrades[0]
    assert (r["action"], r["ask_cents"], r["last_gift_cents"], r["largest_cents"]) == (
        "upgrade", 10000, 5000, 10000)


def test_major_donor_gets_personal_ask_and_comes_first():
    g = [gift("2026-03-01", 2500, "A"), gift("2026-03-01", 1000000, "B")]
    an = run(donors=donors("A", "B"), gifts=g)
    assert [(r["unit"], r["action"], r["ask_cents"]) for r in an.upgrades] == [
        ("B", "personal ask", None), ("A", "renew", 2500)]


def test_monthly_donor_is_left_to_a_monthly_increase():
    an = run(gifts=monthly(2026, 1, 6))
    assert an.upgrades == [] and an.totals["monthly_skipped_asks"] == 1


# Households


def test_households_merge_into_one_unit():
    d = [donor("A", "2021-08-01", "H1"), donor("B", "2020-01-01", "H1"), donor("C")]
    g = [gift("2022-01-01", 5000, "A"), gift("2022-02-01", 2500, "B"),
         gift("2022-03-01", 100, "C")]
    an = run(donors=d, gifts=g, policy=with_policy(merge_households=True))
    assert an.units["H1"].members == ("A", "B") and an.units["H1"].dollars[2022] == 7500
    assert an.units["H1"].acquired == date(2020, 1, 1) and an.year(2022).donors == 2
    off = run(donors=d, gifts=g)
    assert off.year(2022).donors == 3 and "H1" not in off.units


def test_household_retention_counts_either_member():
    d = [donor("A", hh="H1"), donor("B", hh="H1")]
    g = gave("A", 2022) + gave("B", 2023)
    on = run(donors=d, gifts=g, policy=with_policy(merge_households=True))
    off = run(donors=d, gifts=g)
    assert on.pairs[0].donor_rate == 1 and off.pairs[0].donor_rate == 0


# What counts


def test_in_kind_and_soft_credits_are_shown_but_not_counted():
    d = donors("A", "B")
    g = [gift(cents=5000, donor="A"), gift(cents=70000, donor="A", kind="in-kind"),
         gift(cents=5000, donor="B", kind="soft-credit", soft="A")]
    an = run(donors=d, gifts=g)
    y = an.year(2022)
    assert (y.donors, y.dollars, y.inkind, y.soft) == (1, 5000, (1, 70000), (1, 5000))


def test_major_gifts_counted_at_threshold():
    g = [gift(cents=999999), gift(cents=1000000), gift(cents=2000000)]
    y = run(gifts=g).year(2022)
    assert (y.major_gifts, y.major_dollars) == (2, 3000000)


def test_year_averages():
    g = [gift(cents=1000), gift(cents=3000), gift(cents=11000, donor="B")]
    y = run(donors=donors("D00001", "B"), gifts=g).year(2022)
    assert (y.average, y.median, y.frequency, y.per_donor) == (
        Fraction(5000), Fraction(3000), Fraction(3, 2), Fraction(7500))


def test_partial_year_and_headline():
    pol = with_policy(as_of=date(2025, 12, 31))
    an = an_of({"A": [2023, 2024, 2025, 2026]}, pol)
    assert [p.partial for p in an.pairs] == [False, False, True]
    assert an.headline.cur == 2025 and an.year(2026).partial


def test_calendar_fiscal_year():
    pol = with_policy(start_month=1, as_of=date(2025, 12, 31))
    an = run(gifts=[gift("2024-12-31"), gift("2025-01-01")], policy=pol)
    assert an.fys == [2024, 2025] and an.pairs[0].retained == 1


def test_no_as_of_and_no_gifts_is_an_input_error():
    with pytest.raises(InputError):
        run(policy=with_policy(as_of=None))


def test_as_of_from_data_when_policy_has_none():
    an = run(gifts=[gift("2023-02-01")], policy=with_policy(as_of=None))
    assert an.as_of == date(2023, 2, 1) and an.fys == [2023]


def test_campaign_and_fund_summaries():
    g = [gift(cents=100, campaign="C1", fund="F"), gift(cents=300, campaign="C1"),
         gift(cents=50, donor="B")]
    an = run(donors=donors("D00001", "B"), gifts=g)
    assert an.campaigns == [{"key": "C1", "gifts": 2, "dollars": 400, "donors": 1,
                             "kind": "appeal"},
                            {"key": "(none)", "gifts": 1, "dollars": 50, "donors": 1,
                             "kind": "(none)"}]
    assert [r["key"] for r in an.funds] == ["unrestricted", "F"]


def test_pledge_summary():
    an = run(pledges=[pledge(cents=10000), pledge("P2", cents=5000)],
             gifts=[gift(cents=4000, kind="pledge-payment", pledge="P0001"),
                    gift(cents=5000, kind="pledge-payment", pledge="P2")])
    p = an.pledges
    assert (p["count"], p["pledged"], p["paid"], p["open"], p["fully_paid"]) == (
        2, 15000, 9000, 6000, 1)


def test_totals_count_rules_and_units():
    an = run(donors=donors("D00001", "B"), gifts=[gift(), gift(cents=0)])
    t = an.totals
    assert t["by_rule"]["DR008"] == 1 and sum(t["by_rule"].values()) == t["findings"] == 1
    assert t["units"] == 1 and t["donor_records"] == 2 and t["counted_gifts"] == 1


def test_analysis_does_not_depend_on_gift_row_order():
    d, g = history({"A": [2022, 2023], "B": [2023, 2024], "C": {2024: 900, 2025: 100}})
    a = run(donors=d, gifts=g)
    b = run(donors=d, gifts=list(reversed(g)))
    assert a.totals == b.totals and a.lybunt == b.lybunt and a.rfm == b.rfm


def test_loader_and_policy_round_trip_with_campaigns():
    from helpers import texts

    t = texts(gifts=[gift(campaign="C1")], campaigns=[campaign()])
    assert load_text(t).campaigns["C1"].kind == "appeal"
