"""Data-quality rules DR001 to DR012: rows to fix before retention numbers can be trusted.

Gift rules attach to one row of gifts.csv and the donor rule to one donor. None of them says
anything about a donor; they say the record needs a look.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    scope: str
    title: str
    definition: str
    effect: str
    keeps: bool


_ALL = (
    Rule("DR001", "gift", "Gift before the donor's first gift date",
         "A cash gift (one-time, recurring or pledge payment) dated before the donor's "
         "first_gift_date in donors.csv.",
         "kept, the earlier date counts as the first gift", True),
    Rule("DR002", "gift", "Negative amount not marked refund",
         "A gift with a negative amount whose type is not refund.", "row left out", False),
    Rule("DR003", "gift", "Refund without a matching original gift",
         "A refund whose refund_of is blank, is not a gift id, names a gift that is not a "
         "counted cash gift of the same donor, or is more than what is left of that gift.",
         "row left out", False),
    Rule("DR004", "gift", "Duplicate gift id",
         "A gift_id already used by an earlier row of gifts.csv (the first row is kept).",
         "row left out", False),
    Rule("DR005", "gift", "Gift to an unknown donor",
         "A gift whose donor_id is not in donors.csv.", "row left out", False),
    Rule("DR006", "gift", "Recurring gift with an irregular amount",
         "A recurring gift whose amount differs from the donor's recurring gifts just before "
         "and just after it, which agree with each other.", "kept, check the amount", True),
    Rule("DR007", "gift", "Gift dated after the as-of date",
         "A gift later than the as-of date of the run.", "row left out", False),
    Rule("DR008", "gift", "Zero amount", "A gift with an amount of 0 cents.",
         "row left out", False),
    Rule("DR009", "gift", "Pledge payment over the pledge",
         "A pledge payment that takes the payments on its pledge above the pledged amount.",
         "kept, check the pledge", True),
    Rule("DR010", "gift", "Soft credit to self",
         "A soft credit whose soft_credit_from is the same donor it credits.",
         "row left out", False),
    Rule("DR011", "gift", "Unknown campaign",
         "A gift whose campaign is not blank and not in campaigns.csv.",
         "kept, shown as an unknown campaign", True),
    Rule("DR012", "donor", "Donor in two households",
         "A donor listed again in donors.csv with a different household_id.",
         "kept, donor not merged into any household", True),
)
RULES: dict[str, Rule] = {r.id: r for r in _ALL}
# One finding per gift row: the first of these that applies.
GIFT_PRECEDENCE = ("DR007", "DR004", "DR005", "DR008", "DR002", "DR010", "DR003", "DR001",
                   "DR011", "DR009", "DR006")
