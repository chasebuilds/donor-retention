"""Read the input CSVs and keep every row that can be read.

donors.csv, gifts.csv and campaigns.csv are required; pledges.csv is optional. A file with
missing columns stops the run. A row that cannot be read (a blank required field, an
unreadable date or amount, an unknown gift type, a soft credit with no source, a pledge
payment naming a pledge that is not in pledges.csv, a repeated donor, pledge or campaign) becomes
a Problem (file, line, text) and is left out; `validate` lists them. Rows that can be read
but do not make sense together (a gift to an unknown donor, a refund with no original) are
not problems here: the data-quality rules DR001 to DR012 find those.
"""

from __future__ import annotations

import csv
import io
import re
from datetime import date
from pathlib import Path

from donor_retention.dates import ParseError, parse_date
from donor_retention.model import (
    COLUMNS,
    FILES,
    GIFT_TYPES,
    OPTIONAL,
    Campaign,
    Dataset,
    Donor,
    Gift,
    Pledge,
    Problem,
)

_CENTS = re.compile(r"-?\d{1,12}")


class InputError(ValueError):
    """An input file is missing, unreadable or lacks required columns."""


class _Bad(ValueError):
    pass


def _rows(name: str, text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    have = [h.strip() for h in (reader.fieldnames or [])]
    missing = [c for c in COLUMNS[name] if c not in have]
    if missing:
        raise InputError(f"{FILES[name]} is missing column {missing[0]}")
    reader.fieldnames = have
    return [{k: (v or "").strip() for k, v in r.items() if k is not None} for r in reader]


def _need(r: dict[str, str], *keys: str) -> None:
    for k in keys:
        if not r.get(k):
            raise _Bad(f"{k} is blank")


def _date(r: dict[str, str], key: str) -> date:
    try:
        return parse_date(r[key])
    except ParseError as e:
        raise _Bad(f"{key}: {e}") from e


def _cents(r: dict[str, str], key: str) -> int:
    v = r[key]
    if not _CENTS.fullmatch(v):
        raise _Bad(f"{key} {v!r} must be a whole number of cents, such as 2500 for $25")
    return int(v)


def _donors(rows: list[dict[str, str]], ds: Dataset) -> None:
    for n, r in enumerate(rows, start=2):
        try:
            _need(r, "donor_id", "first_gift_date")
            d = Donor(n, r["donor_id"], _date(r, "first_gift_date"), r["household_id"],
                      r["channel"], r["region"])
            first = ds.donors.get(d.id)
            if first is not None:
                if first.household and d.household and first.household != d.household:
                    ds.conflicts.append((first, d))
                    continue
                raise _Bad(f"duplicate donor {d.id} (first on line {first.line})")
        except _Bad as e:
            ds.problems.append(Problem(FILES["donors"], n, str(e)))
            continue
        ds.donors[d.id] = d


def _campaigns(rows: list[dict[str, str]], ds: Dataset) -> None:
    for n, r in enumerate(rows, start=2):
        try:
            _need(r, "campaign", "kind", "start_date")
            start = _date(r, "start_date")
            end = _date(r, "end_date") if r["end_date"] else None
            if end is not None and end < start:
                raise _Bad("end_date is before start_date")
            if r["campaign"] in ds.campaigns:
                raise _Bad(f"duplicate campaign {r['campaign']}")
        except _Bad as e:
            ds.problems.append(Problem(FILES["campaigns"], n, str(e)))
            continue
        ds.campaigns[r["campaign"]] = Campaign(n, r["campaign"], r["kind"], start, end)


def _pledges(rows: list[dict[str, str]], ds: Dataset) -> None:
    for n, r in enumerate(rows, start=2):
        try:
            _need(r, "pledge_id", "donor_id", "date", "amount_cents")
            amount = _cents(r, "amount_cents")
            if amount <= 0:
                raise _Bad("amount_cents must be above 0 for a pledge")
            when = _date(r, "date")
            if r["pledge_id"] in ds.pledges:
                raise _Bad(f"duplicate pledge {r['pledge_id']}")
        except _Bad as e:
            ds.problems.append(Problem(FILES["pledges"], n, str(e)))
            continue
        ds.pledges[r["pledge_id"]] = Pledge(n, r["pledge_id"], r["donor_id"], when, amount,
                                            r["campaign"])


def _gifts(rows: list[dict[str, str]], ds: Dataset) -> None:
    for n, r in enumerate(rows, start=2):
        try:
            _need(r, "gift_id", "donor_id", "date", "amount_cents", "type")
            when = _date(r, "date")
            amount = _cents(r, "amount_cents")
            kind = r["type"].lower()
            if kind not in GIFT_TYPES:
                raise _Bad(f"type {r['type']!r} must be one of {', '.join(GIFT_TYPES)}")
            if kind == "soft-credit" and not r["soft_credit_from"]:
                raise _Bad("a soft credit needs soft_credit_from")
            if kind == "pledge-payment" and r["pledge_id"] and ds.has_pledges \
                    and r["pledge_id"] not in ds.pledges:
                raise _Bad(f"pledge {r['pledge_id']} is not in pledges.csv")
        except _Bad as e:
            ds.problems.append(Problem(FILES["gifts"], n, str(e)))
            continue
        ds.gifts.append(Gift(n, r["gift_id"], r["donor_id"], when, amount, kind,
                             r["campaign"], r["fund"], r["appeal"], r["refund_of"],
                             r["pledge_id"] if kind == "pledge-payment" else "",
                             r["soft_credit_from"] if kind == "soft-credit" else ""))


def load_text(texts: dict[str, str], as_of: date | None = None) -> Dataset:
    """Parse the files given as text, keyed donors, gifts, campaigns and (optional) pledges."""
    rows = {k: _rows(k, texts[k]) for k in FILES if k in texts}
    for k in FILES:
        if k not in rows and k not in OPTIONAL:
            raise InputError(f"{FILES[k]} is required")
    ds = Dataset(rows={k: len(v) for k, v in rows.items()}, has_pledges="pledges" in rows)
    _donors(rows["donors"], ds)
    _campaigns(rows["campaigns"], ds)
    if ds.has_pledges:
        _pledges(rows["pledges"], ds)
    _gifts(rows["gifts"], ds)
    ds.as_of = as_of or (max(g.date for g in ds.gifts) if ds.gifts else None)
    order = list(FILES.values())
    ds.problems.sort(key=lambda p: (order.index(p.file), p.line))
    return ds


def read_folder(folder: str | Path) -> dict[str, str]:
    out = {}
    for k, name in FILES.items():
        p = Path(folder) / name
        if k in OPTIONAL and not p.exists():
            continue
        try:
            out[k] = p.read_text(encoding="utf-8")
        except OSError as e:
            raise InputError(f"cannot read {p.name} in {Path(folder).name}: "
                             f"{e.strerror or e}") from e
    return out


def load(folder: str | Path, as_of: date | None = None) -> Dataset:
    return load_text(read_folder(folder), as_of)
