"""Column names, gift types, record types, findings and input problems."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from donor_retention.rules import RULES

DONOR_COLUMNS = ("donor_id", "first_gift_date", "household_id", "channel", "region")
GIFT_COLUMNS = ("gift_id", "donor_id", "date", "amount_cents", "type", "campaign", "fund",
                "appeal", "refund_of", "pledge_id", "soft_credit_from")
PLEDGE_COLUMNS = ("pledge_id", "donor_id", "date", "amount_cents", "campaign")
CAMPAIGN_COLUMNS = ("campaign", "kind", "start_date", "end_date")
FILES = {"donors": "donors.csv", "gifts": "gifts.csv", "pledges": "pledges.csv",
         "campaigns": "campaigns.csv"}
OPTIONAL = ("pledges",)
COLUMNS = {"donors": DONOR_COLUMNS, "gifts": GIFT_COLUMNS, "pledges": PLEDGE_COLUMNS,
           "campaigns": CAMPAIGN_COLUMNS}
GIFT_TYPES = {"one-time": "a single cash gift",
              "recurring": "one payment of a monthly gift",
              "pledge-payment": "a payment on a pledge in pledges.csv",
              "in-kind": "goods or services at their stated value",
              "soft-credit": "credit to a donor for a gift another donor paid",
              "refund": "money returned on an earlier gift (negative amount)"}
CASH = ("one-time", "recurring", "pledge-payment")


@dataclass(frozen=True)
class Donor:
    line: int
    id: str
    first: date
    household: str
    channel: str
    region: str


@dataclass(frozen=True)
class Gift:
    line: int
    id: str
    donor: str
    date: date
    amount: int
    type: str
    campaign: str
    fund: str
    appeal: str
    refund_of: str
    pledge: str
    soft_from: str


@dataclass(frozen=True)
class Pledge:
    line: int
    id: str
    donor: str
    date: date
    amount: int
    campaign: str


@dataclass(frozen=True)
class Campaign:
    line: int
    id: str
    kind: str
    start: date
    end: date | None


@dataclass(frozen=True)
class Problem:
    file: str
    line: int
    text: str


@dataclass(frozen=True)
class Finding:
    rule: str
    donor: str
    ref: str
    date: str
    text: str

    @property
    def scope(self) -> str:
        return RULES[self.rule].scope

    @property
    def line(self) -> int:
        return int(self.ref.rsplit(":", 1)[1])


@dataclass
class Dataset:
    donors: dict[str, Donor] = field(default_factory=dict)
    # Later donors.csv rows for a donor already listed, with a different household: (first
    # row, later row).
    conflicts: list[tuple[Donor, Donor]] = field(default_factory=list)
    gifts: list[Gift] = field(default_factory=list)
    pledges: dict[str, Pledge] = field(default_factory=dict)
    campaigns: dict[str, Campaign] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    rows: dict[str, int] = field(default_factory=dict)
    has_pledges: bool = False
    as_of: date | None = None
