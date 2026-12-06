"""Dates and fiscal years: parse YYYY-MM-DD, name fiscal years, count calendar months."""

from __future__ import annotations

import re
from datetime import date, timedelta

_DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


class ParseError(ValueError):
    """A date that cannot be read."""


def parse_date(text: str) -> date:
    m = _DATE.fullmatch(text.strip())
    if not m:
        raise ParseError(f"{text!r} is not YYYY-MM-DD")
    try:
        return date(*(int(g) for g in m.groups()))
    except ValueError as e:
        raise ParseError(f"{text!r} is not a real date: {e}") from e


def fiscal_year(day: date, start_month: int) -> int:
    """A fiscal year is named by the calendar year it ends in: with a July start, 2025-07-01
    to 2026-06-30 is FY2026. A January start makes the fiscal year the calendar year."""
    return day.year + (1 if start_month > 1 and day.month >= start_month else 0)


def fy_start(fy: int, start_month: int) -> date:
    return date(fy if start_month == 1 else fy - 1, start_month, 1)


def fy_end(fy: int, start_month: int) -> date:
    return fy_start(fy + 1, start_month) - timedelta(1)


def fy_label(fy: int) -> str:
    return f"FY{fy}"


def month_index(day: date) -> int:
    """Months since year 0, so two dates' difference is whole calendar months."""
    return day.year * 12 + day.month - 1


def months_between(a: date, b: date) -> int:
    return month_index(b) - month_index(a)


def month_label(day: date) -> str:
    return f"{MONTHS[day.month - 1]} {day.year}"
