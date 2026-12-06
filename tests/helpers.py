"""Small builders shared by the tests: rows as dicts, turned into CSV text and analyzed.

The default policy starts fiscal years in July (FY2022 is 2021-07-01 to 2022-06-30) and the
as-of date is 2026-06-30. The default donor D00001 has a first gift date of 2021-07-01.
"""

import csv
import io
from dataclasses import replace
from datetime import date

from donor_retention.analysis import analyze
from donor_retention.loader import load_text
from donor_retention.model import CAMPAIGN_COLUMNS, DONOR_COLUMNS, GIFT_COLUMNS, PLEDGE_COLUMNS
from donor_retention.policy import default_policy

POLICY = replace(default_policy(), as_of=date(2026, 6, 30))


def csv_text(cols, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({c: r.get(c, "") for c in cols})
    return buf.getvalue()


def donor(did="D00001", first="2021-07-01", hh="", channel="mail", region="R1"):
    return {"donor_id": did, "first_gift_date": first, "household_id": hh,
            "channel": channel, "region": region}


def gift(day="2021-09-01", cents=5000, donor="D00001", kind="one-time", gid=None,
         campaign="", fund="unrestricted", appeal="mail", refund_of="", pledge="", soft=""):
    return {"gift_id": gid, "donor_id": donor, "date": day, "amount_cents": str(cents),
            "type": kind, "campaign": campaign, "fund": fund, "appeal": appeal,
            "refund_of": refund_of, "pledge_id": pledge, "soft_credit_from": soft}


def pledge(pid="P0001", donor="D00001", day="2021-08-01", cents=100000, campaign=""):
    return {"pledge_id": pid, "donor_id": donor, "date": day, "amount_cents": str(cents),
            "campaign": campaign}


def campaign(cid="C1", kind="appeal", start="2021-07-01", end=""):
    return {"campaign": cid, "kind": kind, "start_date": start, "end_date": end}


def monthly(start_year, start_month, n, cents=2500, donor="D00001", day=15, skip=()):
    """n monthly gifts from start_year-start_month, skipping the indexes in skip."""
    out = []
    y, m = start_year, start_month
    for i in range(n):
        if i not in skip:
            out.append(gift(f"{y}-{m:02d}-{day:02d}", cents, donor, "recurring"))
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def texts(donors=None, gifts=(), pledges=None, campaigns=None):
    rows = []
    for i, g in enumerate(gifts, start=1):
        g = dict(g)
        if g.get("gift_id") is None:
            g["gift_id"] = f"G{i:05d}"
        rows.append(g)
    out = {"donors": csv_text(DONOR_COLUMNS, [donor()] if donors is None else donors),
           "gifts": csv_text(GIFT_COLUMNS, rows),
           "campaigns": csv_text(CAMPAIGN_COLUMNS, [campaign()] if campaigns is None
                                 else campaigns)}
    if pledges is not None:
        out["pledges"] = csv_text(PLEDGE_COLUMNS, pledges)
    return out


def ds(donors=None, gifts=(), pledges=None, campaigns=None, policy=POLICY):
    return load_text(texts(donors, gifts, pledges, campaigns), policy.as_of)


def run(donors=None, gifts=(), pledges=None, campaigns=None, policy=POLICY):
    return analyze(ds(donors, gifts, pledges, campaigns, policy), policy)


def rules_of(*a, **kw):
    return [f.rule for f in run(*a, **kw).findings]


def with_policy(**kw):
    return replace(POLICY, **kw)


def problems(*a, **kw):
    return [p.text for p in ds(*a, **kw).problems]


def donors(*ids, first="2021-07-01"):
    return [donor(d, first) for d in ids]
