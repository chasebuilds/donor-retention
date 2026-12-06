"""Each data-quality rule on hand-built rows: it fires, it stays quiet, its effect on the
numbers is what the rule table says, and precedence gives one finding per row."""

from datetime import date

import pytest
from helpers import (
    campaign,
    donor,
    donors,
    gift,
    monthly,
    pledge,
    rules_of,
    run,
    with_policy,
)

from donor_retention.rules import GIFT_PRECEDENCE, RULES


def dollars(an, fy, uid="D00001"):
    return an.units[uid].dollars.get(fy, 0)


def test_clean_rows_are_quiet():
    assert rules_of(gifts=[gift(), gift("2022-09-01"), *monthly(2022, 1, 5)]) == []


def test_every_gift_rule_is_in_the_precedence_once():
    assert sorted(GIFT_PRECEDENCE) == sorted(r for r in RULES if RULES[r].scope == "gift")


@pytest.mark.parametrize("rid", list(RULES))
def test_rule_text_fields(rid):
    r = RULES[rid]
    assert r.title and r.definition.endswith(".") and r.effect
    assert r.keeps == r.effect.startswith("kept")


# DR001 gift before first gift date


@pytest.mark.parametrize("kind", ["one-time", "recurring", "pledge-payment"])
def test_cash_gift_before_first_gift_date_is_dr001(kind):
    assert rules_of(gifts=[gift("2021-06-30", kind=kind)]) == ["DR001"]


@pytest.mark.parametrize("kind,extra", [("in-kind", {}), ("soft-credit", {"soft": "D00002"})])
def test_non_cash_before_first_gift_date_is_quiet(kind, extra):
    assert rules_of(donors=donors("D00001", "D00002"),
                    gifts=[gift("2021-06-30", kind=kind, **extra)]) == []


def test_gift_on_first_gift_date_is_quiet():
    assert rules_of(gifts=[gift("2021-07-01")]) == []


def test_dr001_keeps_the_gift_and_moves_the_first_gift_earlier():
    an = run(gifts=[gift("2021-06-30"), gift("2021-09-01")])
    u = an.units["D00001"]
    assert u.acquired == date(2021, 6, 30) and u.acquired_fy == 2021
    assert dollars(an, 2021) == 5000 and an.findings[0].text.startswith("one-time gift on")


# DR002 negative amount not marked refund


@pytest.mark.parametrize("kind,extra", [("one-time", {}), ("recurring", {}),
                                        ("pledge-payment", {}), ("in-kind", {}),
                                        ("soft-credit", {"soft": "D00002"})])
def test_negative_amount_not_refund_is_dr002(kind, extra):
    an = run(donors=donors("D00001", "D00002"),
             gifts=[gift(cents=-5000, kind=kind, **extra), gift(cents=7000)])
    assert [f.rule for f in an.findings] == ["DR002"] and dollars(an, 2022) == 7000


# DR003 refund without a matching original


def test_valid_refund_nets_against_its_gift():
    an = run(gifts=[gift(cents=10000, gid="A"), gift("2021-09-10", -4000, kind="refund",
                                                     refund_of="A")])
    assert an.findings == [] and dollars(an, 2022) == 6000


def test_full_refund_removes_the_donor_from_the_year():
    an = run(gifts=[gift(cents=10000, gid="A"), gift("2021-09-10", -10000, kind="refund",
                                                     refund_of="A")])
    assert an.findings == [] and not an.units["D00001"].gave(2022)


def test_refund_in_the_next_year_nets_the_original_year():
    an = run(gifts=[gift("2022-06-20", 10000, gid="A"),
                    gift("2022-07-10", -2500, kind="refund", refund_of="A")])
    assert dollars(an, 2022) == 7500 and an.year(2023).refunds == (1, 2500)


def test_refund_amount_sign_does_not_matter():
    an = run(gifts=[gift(cents=10000, gid="A"), gift("2021-09-10", 4000, kind="refund",
                                                     refund_of="A")])
    assert an.findings == [] and dollars(an, 2022) == 6000


@pytest.mark.parametrize("refund_of,text", [("", "refund_of is blank"),
                                            ("ZZ", "not a gift id"),
                                            ("B", "belongs to D00002"),
                                            ("K", "not a counted cash gift"),
                                            ("Z0", "not a counted cash gift")])
def test_unmatched_refund_is_dr003(refund_of, text):
    an = run(donors=donors("D00001", "D00002"),
             gifts=[gift(cents=10000, gid="A"), gift(cents=10000, donor="D00002", gid="B"),
                    gift(cents=3000, kind="in-kind", gid="K"), gift(cents=0, gid="Z0"),
                    gift("2021-09-10", -1000, kind="refund", refund_of=refund_of)])
    f = [f for f in an.findings if f.rule == "DR003"]
    assert len(f) == 1 and text in f[0].text and dollars(an, 2022) == 10000


def test_refunds_beyond_the_gift_are_dr003():
    an = run(gifts=[gift(cents=10000, gid="A"),
                    gift("2021-09-10", -6000, kind="refund", refund_of="A"),
                    gift("2021-09-11", -6000, kind="refund", refund_of="A")])
    assert [f.rule for f in an.findings] == ["DR003"] and an.findings[0].line == 4
    assert "more than the $40 left on A" in an.findings[0].text and dollars(an, 2022) == 4000


def test_refunds_apply_in_date_order_not_line_order():
    an = run(gifts=[gift(cents=10000, gid="A"),
                    gift("2021-09-20", -6000, kind="refund", refund_of="A"),
                    gift("2021-09-10", -5000, kind="refund", refund_of="A")])
    assert [f.line for f in an.findings] == [3]


# DR004 duplicate gift id


def test_duplicate_gift_id_keeps_the_first_row():
    an = run(gifts=[gift(cents=5000, gid="A"), gift("2021-10-01", 9000, gid="A"),
                    gift("2021-11-01", 1000, gid="A")])
    assert [f.rule for f in an.findings] == ["DR004", "DR004"] and dollars(an, 2022) == 5000
    assert an.findings[0].text == "gift id A is already on gifts.csv:2"


def test_duplicate_of_a_left_out_row_is_still_dr004():
    an = run(gifts=[gift("2026-07-05", gid="A"), gift(gid="A")])
    assert [f.rule for f in an.findings] == ["DR004", "DR007"]


# DR005 unknown donor


def test_gift_to_unknown_donor_is_dr005():
    an = run(gifts=[gift(donor="D99999"), gift()])
    assert [f.rule for f in an.findings] == ["DR005"] and "D99999" not in an.units


# DR006 recurring with irregular amount


def test_blip_in_a_monthly_run_is_dr006():
    g = monthly(2022, 1, 5)
    g[2] = dict(g[2], amount_cents="25000")
    an = run(gifts=g)
    assert [f.rule for f in an.findings] == ["DR006"] and an.findings[0].line == 4
    assert dollars(an, 2022) == 4 * 2500 + 25000


def test_step_change_is_not_a_blip():
    assert rules_of(gifts=monthly(2022, 1, 3) + monthly(2022, 4, 3, cents=5000)) == []


@pytest.mark.parametrize("index", [0, 4])
def test_change_at_either_end_is_not_a_blip(index):
    g = monthly(2022, 1, 5)
    g[index] = dict(g[index], amount_cents="9900")
    assert rules_of(gifts=g) == []


def test_alternating_amounts_flag_each_middle_gift():
    g = [dict(x, amount_cents=str(2500 if i % 2 else 5000))
         for i, x in enumerate(monthly(2022, 1, 5))]
    assert rules_of(gifts=g) == ["DR006"] * 3


def test_one_time_gifts_do_not_break_a_run():
    g = monthly(2022, 1, 5)
    g.insert(2, gift("2022-02-20", 99900))
    assert rules_of(gifts=g) == []


def test_runs_are_per_donor():
    a = monthly(2022, 1, 2)
    b = monthly(2022, 3, 1, cents=9000, donor="D00002")
    c = monthly(2022, 4, 1)
    assert rules_of(donors=donors("D00001", "D00002"), gifts=a + b + c) == []


# DR007 after as-of


def test_gift_after_as_of_is_dr007():
    an = run(gifts=[gift("2026-07-01"), gift("2026-06-30")])
    assert [f.rule for f in an.findings] == ["DR007"] and dollars(an, 2026) == 5000


def test_as_of_from_policy_moves_dr007():
    pol = with_policy(as_of=date(2022, 3, 31))
    assert rules_of(gifts=[gift("2022-04-01")], policy=pol) == ["DR007"]


# DR008 zero amount


@pytest.mark.parametrize("kind", ["one-time", "recurring", "in-kind", "refund"])
def test_zero_amount_is_dr008(kind):
    assert rules_of(gifts=[gift(cents=0, kind=kind, refund_of="X")]) == ["DR008"]


# DR009 pledge payment over the pledge


def test_payments_over_the_pledge_flag_each_payment_past_it():
    an = run(pledges=[pledge(cents=10000)],
             gifts=[gift("2021-09-01", 6000, kind="pledge-payment", pledge="P0001"),
                    gift("2021-10-01", 6000, kind="pledge-payment", pledge="P0001"),
                    gift("2021-11-01", 100, kind="pledge-payment", pledge="P0001")])
    assert [f.rule for f in an.findings] == ["DR009", "DR009"]
    assert dollars(an, 2022) == 12100 and "reach $120" in an.findings[0].text


def test_payments_equal_to_the_pledge_are_quiet():
    assert rules_of(pledges=[pledge(cents=10000)],
                    gifts=[gift(cents=5000, kind="pledge-payment", pledge="P0001"),
                           gift("2021-10-01", 5000, kind="pledge-payment",
                                pledge="P0001")]) == []


def test_refunded_payment_does_not_count_toward_the_pledge():
    assert rules_of(pledges=[pledge(cents=10000)],
                    gifts=[gift(cents=10000, kind="pledge-payment", pledge="P0001", gid="A"),
                           gift("2021-09-05", -10000, kind="refund", refund_of="A"),
                           gift("2021-10-01", 10000, kind="pledge-payment",
                                pledge="P0001")]) == []


def test_without_pledges_file_dr009_never_fires():
    assert rules_of(gifts=[gift(cents=10**9, kind="pledge-payment", pledge="P0001")]) == []


# DR010 soft credit to self


def test_soft_credit_to_self_is_dr010():
    assert rules_of(gifts=[gift(kind="soft-credit", soft="D00001")]) == ["DR010"]


def test_soft_credit_to_someone_else_is_quiet_and_not_counted():
    an = run(donors=donors("D00001", "D00002"),
             gifts=[gift(kind="soft-credit", soft="D00002"), gift(donor="D00002")])
    assert an.findings == [] and not an.units["D00001"].gave(2022)
    assert an.year(2022).soft == (1, 5000) and an.year(2022).donors == 1


# DR011 unknown campaign


def test_unknown_campaign_is_dr011_and_kept():
    an = run(gifts=[gift(campaign="NOPE")])
    assert [f.rule for f in an.findings] == ["DR011"] and dollars(an, 2022) == 5000
    assert an.campaigns[0]["key"] == "NOPE" and an.campaigns[0]["kind"] == "unknown"


@pytest.mark.parametrize("camp", ["", "C1"])
def test_blank_or_known_campaign_is_quiet(camp):
    assert rules_of(gifts=[gift(campaign=camp)]) == []


# DR012 donor in two households


def test_donor_in_two_households_is_one_dr012():
    an = run(donors=[donor(hh="H1"), donor(hh="H2"), donor(hh="H3")], gifts=[gift()])
    assert [f.rule for f in an.findings] == ["DR012"] and an.findings[0].ref == "donors.csv:3"
    assert an.findings[0].text == "household H2 here, H1 on donors.csv:2"


def test_dr012_donor_is_not_merged_into_a_household():
    pol = with_policy(merge_households=True)
    an = run(donors=[donor(hh="H1"), donor(hh="H2"), donor("D00002", hh="H1")],
             gifts=[gift(), gift(donor="D00002")], policy=pol)
    assert "D00001" in an.units and an.units["H1"].members == ("D00002",)


# Precedence


@pytest.mark.parametrize("row,rule", [
    (gift("2026-07-01", 0, donor="D99999", gid="G00001"), "DR007"),
    (gift(cents=0, donor="D99999", gid="G00001"), "DR004"),
    (gift(cents=0, donor="D99999"), "DR005"),
    (gift("2021-06-01", 0), "DR008"),
    (gift("2021-06-01", -100, kind="soft-credit", soft="D00001"), "DR002"),
    (gift("2021-06-01", kind="soft-credit", soft="D00001", campaign="X"), "DR010"),
    (gift("2021-06-01", campaign="X"), "DR001"),
    (gift(campaign="X", kind="pledge-payment", pledge="P0001", cents=99999), "DR011")])
def test_precedence_gives_one_finding_per_row(row, rule):
    an = run(pledges=[pledge(cents=10)], gifts=[gift("2021-08-01", 1), row])
    assert [f.rule for f in an.findings if f.line == 3] == [rule]


def test_findings_sorted_by_rule_then_line():
    an = run(gifts=[gift(cents=0), gift(campaign="X"), gift(cents=0), gift("2026-08-01")])
    assert [(f.rule, f.line) for f in an.findings] == [("DR007", 5), ("DR008", 2),
                                                       ("DR008", 4), ("DR011", 3)]


def test_finding_fields():
    f = run(gifts=[gift(cents=0)]).findings[0]
    assert (f.rule, f.scope, f.donor, f.ref, f.date) == ("DR008", "gift", "D00001",
                                                         "gifts.csv:2", "2021-09-01")


def test_campaign_rule_uses_campaigns_file():
    assert rules_of(gifts=[gift(campaign="C2")], campaigns=[campaign("C2")]) == []
