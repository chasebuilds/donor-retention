"""The policy: fiscal year, lapse window, households, major gifts, recurring, asks and RFM bins.

The defaults are illustrative examples for a made-up organization, modeled on common
fundraising-effectiveness definitions. They are not financial, tax or legal advice.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from donor_retention.dates import ParseError, parse_date

POLICY_TOML = """\
# donor-retention policy. Every number here is an ILLUSTRATIVE EXAMPLE for a made-up
# organization, modeled on common fundraising-effectiveness definitions. It is not
# financial, tax or legal advice. Set it with your own development staff.

[policy]
name = "Example donor retention policy"
# The last day of data. Gifts after it are DR007. The fiscal year holding it is "this year"
# for the LYBUNT and SYBUNT lists. Leave it out to use the latest gift date.
as_of = "2026-06-30"

[fiscal]
# First month of the fiscal year, 1 to 12. A fiscal year is named by the calendar year it
# ends in: with start_month = 7, FY2026 runs from 2025-07-01 to 2026-06-30.
start_month = 7

[lapse]
# A donor who gave last fiscal year and not this one is lapsed (LYBUNT). SYBUNT donors gave
# in one of the sybunt_years fiscal years before last year, but not last year or this year.
sybunt_years = 4

[donors]
# Merge donors who share a household_id into one giving unit. Off by default.
merge_households = false
# A gift of at least this many cents is a major gift. A donor whose largest gift reaches it
# gets a personal ask instead of a ladder ask.
major_gift_cents = 1000000

[recurring]
# A monthly donor with this many calendar months or more missed since the latest monthly
# gift, as of the as-of month, has stopped; fewer missed months is lagging.
stopped_after_missed = 3

[asks]
# The ask ladder in cents, lowest first. Suggested ask: the next rung above the last gift,
# unless that is more than cap_pct percent of the donor's largest gift; then renew at the
# last gift.
ladder_cents = [2500, 5000, 10000, 15000, 25000, 50000, 100000, 250000, 500000]
cap_pct = 150

[rfm]
# Gifts in the last window_years fiscal years, this one included.
window_years = 3
# Scores 2, 3, 4 and 5. Recency: months since the last gift at most these.
recency_max_months = [24, 12, 6, 3]
# Frequency: at least this many gifts in the window.
frequency_min = [2, 3, 5, 8]
# Monetary: at least this many cents in the window.
monetary_min_cents = [5000, 25000, 100000, 500000]
"""

SECTIONS = {"policy", "fiscal", "lapse", "donors", "recurring", "asks", "rfm"}


class PolicyError(ValueError):
    """The policy file is missing, unreadable or has a bad value."""


@dataclass(frozen=True)
class Policy:
    name: str
    as_of: date | None
    start_month: int
    sybunt_years: int
    merge_households: bool
    major_gift_cents: int
    stopped_after_missed: int
    ladder: tuple[int, ...]
    cap_pct: int
    window_years: int
    recency_max: tuple[int, ...]
    frequency_min: tuple[int, ...]
    monetary_min: tuple[int, ...]


def _table(data: dict[str, Any], key: str) -> dict[str, Any]:
    v = data.get(key, {})
    if not isinstance(v, dict):
        raise PolicyError(f"[{key}] must be a table")
    return v


def _whole(v: Any, name: str, lo: int, hi: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int):
        raise PolicyError(f"{name} must be a whole number, not {v!r}")
    if not lo <= v <= hi:
        raise PolicyError(f"{name} = {v} is outside {lo} to {hi}")
    return v


def _int(t: dict[str, Any], key: str, where: str, lo: int, hi: int, default: int) -> int:
    return _whole(t.get(key, default), f"{where}.{key}", lo, hi)


def _list(t: dict[str, Any], key: str, where: str, default: list[int], size: int | None,
          rising: bool) -> tuple[int, ...]:
    v = t.get(key, default)
    name = f"{where}.{key}"
    if not isinstance(v, list) or not v:
        raise PolicyError(f"{name} must be a non-empty list of whole numbers")
    if size is not None and len(v) != size:
        raise PolicyError(f"{name} must have exactly {size} values")
    out = tuple(_whole(x, name, 1, 10 ** 12) for x in v)
    pairs = list(zip(out, out[1:], strict=False))
    if not all((a < b) if rising else (a > b) for a, b in pairs):
        raise PolicyError(f"{name} must be strictly {'increasing' if rising else 'decreasing'}")
    return out


def _known(t: dict[str, Any], where: str, keys: set[str]) -> None:
    extra = sorted(set(t) - keys)
    if extra:
        raise PolicyError(f"unknown key {where}.{extra[0]}")


def parse_policy(text: str) -> Policy:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise PolicyError(f"policy is not valid TOML: {e}") from e
    extra = sorted(set(data) - SECTIONS)
    if extra:
        raise PolicyError(f"unknown policy section {extra[0]!r}")
    p = _table(data, "policy")
    _known(p, "policy", {"name", "as_of"})
    name = p.get("name", "Unnamed policy")
    if not isinstance(name, str) or not name.strip():
        raise PolicyError("policy.name must be a non-empty string")
    as_of = None
    if "as_of" in p:
        raw = p["as_of"]
        if isinstance(raw, date):
            as_of = raw
        elif isinstance(raw, str):
            try:
                as_of = parse_date(raw)
            except ParseError as e:
                raise PolicyError(f"policy.as_of: {e}") from e
        else:
            raise PolicyError("policy.as_of must be a YYYY-MM-DD string")
    fi, la, do, re_, ak, rf = (_table(data, k) for k in
                               ("fiscal", "lapse", "donors", "recurring", "asks", "rfm"))
    _known(fi, "fiscal", {"start_month"})
    _known(la, "lapse", {"sybunt_years"})
    _known(do, "donors", {"merge_households", "major_gift_cents"})
    _known(re_, "recurring", {"stopped_after_missed"})
    _known(ak, "asks", {"ladder_cents", "cap_pct"})
    _known(rf, "rfm", {"window_years", "recency_max_months", "frequency_min",
                       "monetary_min_cents"})
    merge = do.get("merge_households", False)
    if not isinstance(merge, bool):
        raise PolicyError("donors.merge_households must be true or false")
    return Policy(
        name=name.strip(), as_of=as_of,
        start_month=_int(fi, "start_month", "fiscal", 1, 12, 7),
        sybunt_years=_int(la, "sybunt_years", "lapse", 1, 20, 4),
        merge_households=merge,
        major_gift_cents=_int(do, "major_gift_cents", "donors", 1, 10 ** 12, 1000000),
        stopped_after_missed=_int(re_, "stopped_after_missed", "recurring", 1, 24, 3),
        ladder=_list(ak, "ladder_cents", "asks",
                     [2500, 5000, 10000, 15000, 25000, 50000, 100000, 250000, 500000], None,
                     True),
        cap_pct=_int(ak, "cap_pct", "asks", 100, 1000, 150),
        window_years=_int(rf, "window_years", "rfm", 1, 20, 3),
        recency_max=_list(rf, "recency_max_months", "rfm", [24, 12, 6, 3], 4, False),
        frequency_min=_list(rf, "frequency_min", "rfm", [2, 3, 5, 8], 4, True),
        monetary_min=_list(rf, "monetary_min_cents", "rfm", [5000, 25000, 100000, 500000],
                           4, True))


def default_policy() -> Policy:
    return parse_policy(POLICY_TOML)


def load_policy(path: str | Path | None) -> Policy:
    if path is None:
        return default_policy()
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as e:
        raise PolicyError(f"cannot read policy {path}: {e.strerror or e}") from e
    return parse_policy(text)
