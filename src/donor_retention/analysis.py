"""Apply DR001 to DR012, net refunds, group donors into giving units, and compute fiscal-year
retention, gains and losses, cohorts, LYBUNT and SYBUNT lists, recurring churn, RFM segments
and upgrade asks.

Money is integer cents and every rate is an exact fraction.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction
from typing import Any

from donor_retention.dates import fiscal_year, fy_end, fy_label, month_index, months_between
from donor_retention.loader import InputError
from donor_retention.model import CASH, Dataset, Finding, Gift
from donor_retention.policy import Policy
from donor_retention.rules import RULES
from donor_retention.stats import median, money, pct, show

# What a donor was in the year they gave, by the year before.
CATEGORIES = ("new", "repeat", "reactivated", "returning")
CATEGORY_NAMES = {"new": "first-year (new)", "repeat": "repeat",
                  "reactivated": "reactivated", "returning": "earlier donor"}
# Gains and losses from one fiscal year to the next.
MOVES = ("new", "reactivated", "upgraded", "same", "downgraded", "lapsed")
GAINS = ("new", "reactivated", "upgraded")
LOSSES = ("downgraded", "lapsed")
ACTIONS = ("personal ask", "upgrade", "renew")
STATUSES = ("active", "lagging", "stopped")
SEGMENTS = ("champions", "loyal", "recent one-gift", "promising", "at risk", "slipping",
            "lapsed loyal", "lapsed")
SEGMENT_RULES = {
    "champions": "R 4 or 5 and F 4 or 5",
    "loyal": "R 3 or more and F 3 or more",
    "recent one-gift": "R 4 or 5 and F 1",
    "promising": "any other R 3 or more",
    "at risk": "R 2 and F 3 or more",
    "slipping": "any other R 2",
    "lapsed loyal": "R 1 and F 3 or more",
    "lapsed": "any other R 1"}


@dataclass
class Unit:
    """A giving unit: one donor, or a household when households are merged."""
    id: str
    members: tuple[str, ...]
    acquired: date
    dollars: dict[int, int] = field(default_factory=dict)
    gifts: dict[int, int] = field(default_factory=dict)
    history: list[tuple[date, int, str]] = field(default_factory=list)  # counted gifts
    acquired_fy: int = 0

    def gave(self, fy: int) -> bool:
        return self.dollars.get(fy, 0) > 0

    @property
    def lifetime(self) -> int:
        return sum(self.dollars.values())

    @property
    def count(self) -> int:
        return len(self.history)

    @property
    def last(self) -> tuple[date, int, str] | None:
        return self.history[-1] if self.history else None

    @property
    def largest(self) -> int:
        return max((n for _, n, _ in self.history), default=0)

    @property
    def years(self) -> int:
        return sum(1 for v in self.dollars.values() if v > 0)


@dataclass
class Year:
    fy: int
    partial: bool
    donors: int
    dollars: int
    gifts: int
    median: Fraction
    cats: dict[str, int]
    cat_dollars: dict[str, int]
    major_gifts: int
    major_dollars: int
    soft: tuple[int, int]
    inkind: tuple[int, int]
    refunds: tuple[int, int]

    @property
    def average(self) -> Fraction:
        return Fraction(self.dollars, self.gifts) if self.gifts else Fraction(0)

    @property
    def frequency(self) -> Fraction:
        return Fraction(self.gifts, self.donors) if self.donors else Fraction(0)

    @property
    def per_donor(self) -> Fraction:
        return Fraction(self.dollars, self.donors) if self.donors else Fraction(0)


@dataclass
class Pair:
    prev: int
    cur: int
    partial: bool
    prev_donors: int
    cur_donors: int
    retained: int
    prev_dollars: int
    cur_dollars: int
    retained_dollars: int
    prev_gifts: int
    retained_gifts: int
    by_cat: dict[str, tuple[int, int]]
    moves: dict[str, int]
    move_dollars: dict[str, int]

    @property
    def donor_rate(self) -> Fraction:
        return Fraction(self.retained, self.prev_donors) if self.prev_donors else Fraction(0)

    @property
    def dollar_rate(self) -> Fraction:
        return Fraction(self.retained_dollars, self.prev_dollars) if self.prev_dollars \
            else Fraction(0)

    @property
    def gift_rate(self) -> Fraction:
        return Fraction(self.retained_gifts, self.prev_gifts) if self.prev_gifts \
            else Fraction(0)

    def cat_rate(self, cat: str) -> Fraction | None:
        n, kept = self.by_cat.get(cat, (0, 0))
        return Fraction(kept, n) if n else None


@dataclass
class Monthly:
    donor: str
    first: date
    last: date
    payments: int
    missed: int
    amount: int
    missed_now: int
    status: str


@dataclass
class Analysis:
    ds: Dataset
    policy: Policy
    as_of: date
    findings: list[Finding]
    units: dict[str, Unit]
    fys: list[int]
    years: list[Year]
    pairs: list[Pair]
    cohorts: list[tuple[int, int, list[int]]]
    lybunt: list[dict[str, Any]]
    sybunt: list[dict[str, Any]]
    monthly: list[Monthly]
    monthly_years: list[dict[str, Any]]
    rfm: list[dict[str, Any]]
    upgrades: list[dict[str, Any]]
    campaigns: list[dict[str, Any]]
    funds: list[dict[str, Any]]
    pledges: dict[str, Any]
    totals: dict[str, Any]
    story: dict[str, Any]

    @property
    def headline(self) -> Pair | None:
        done = [p for p in self.pairs if not p.partial]
        return (done or self.pairs or [None])[-1]

    def year(self, fy: int) -> Year | None:
        return next((y for y in self.years if y.fy == fy), None)


def _rules(ds: Dataset, as_of: date) -> tuple[list[Finding], set[int], dict[int, int]]:
    """Every finding, the lines left out, and each kept cash gift's net amount by line."""
    findings: list[Finding] = []
    flagged: set[int] = set()
    out: set[int] = set()

    def flag(g: Gift, rule: str, text: str) -> None:
        flagged.add(g.line)
        if not RULES[rule].keeps:
            out.add(g.line)
        findings.append(Finding(rule, g.donor, f"gifts.csv:{g.line}", g.date.isoformat(),
                                text))

    first: dict[str, Gift] = {}
    for g in ds.gifts:
        orig = first.setdefault(g.id, g)
        if g.date > as_of:
            flag(g, "DR007", f"dated {g.date}, after the as-of date {as_of}")
        elif orig is not g:
            flag(g, "DR004", f"gift id {g.id} is already on gifts.csv:{orig.line}")
        elif g.donor not in ds.donors:
            flag(g, "DR005", f"donor {g.donor} is not in donors.csv")
        elif g.amount == 0:
            flag(g, "DR008", f"{g.type} gift of $0")
        elif g.amount < 0 and g.type != "refund":
            flag(g, "DR002", f"{g.type} gift of {money(g.amount)} is not marked refund")
        elif g.type == "soft-credit" and g.soft_from == g.donor:
            flag(g, "DR010", f"soft credit of {money(g.amount)} from {g.donor} to itself")
    left: dict[str, int] = {}
    for r in sorted((g for g in ds.gifts if g.type == "refund" and g.line not in flagged),
                    key=lambda g: (g.date, g.line)):
        o = first.get(r.refund_of)
        amt = abs(r.amount)
        why = ""
        if not r.refund_of:
            why = "refund_of is blank"
        elif o is None:
            why = f"refund_of {r.refund_of} is not a gift id in gifts.csv"
        elif o.line in out or o.type not in CASH:
            why = f"{o.id} is not a counted cash gift"
        elif o.donor != r.donor:
            why = f"{o.id} belongs to {o.donor}"
        elif amt > left.get(o.id, o.amount):
            why = (f"refund of {money(amt)} is more than the {money(left.get(o.id, o.amount))} "
                   f"left on {o.id}")
        if why:
            flag(r, "DR003", why)
        else:
            left[o.id] = left.get(o.id, o.amount) - amt
    for g in ds.gifts:
        if g.line in flagged:
            continue
        if g.type in CASH and g.date < ds.donors[g.donor].first:
            flag(g, "DR001", f"{g.type} gift on {g.date}, before the first gift date "
                 f"{ds.donors[g.donor].first}")
        elif g.campaign and g.campaign not in ds.campaigns:
            flag(g, "DR011", f"campaign {g.campaign} is not in campaigns.csv")
    net = {g.line: left.get(g.id, g.amount) for g in ds.gifts
           if g.type in CASH and g.line not in out}
    paid: Counter[str] = Counter()
    for g in sorted((g for g in ds.gifts if g.line in net and g.type == "pledge-payment"
                     and g.pledge in ds.pledges), key=lambda g: (g.date, g.line)):
        paid[g.pledge] += net[g.line]
        p = ds.pledges[g.pledge]
        if paid[g.pledge] > p.amount and g.line not in flagged:
            flag(g, "DR009", f"payments on {p.id} reach {money(paid[g.pledge])}, over the "
                 f"pledge of {money(p.amount)}")
    runs: dict[str, list[Gift]] = defaultdict(list)
    for g in ds.gifts:
        if g.line in net and g.type == "recurring":
            runs[g.donor].append(g)
    for donor in sorted(runs):
        run = sorted(runs[donor], key=lambda g: (g.date, g.line))
        for a, g, b in zip(run, run[1:], run[2:], strict=False):
            if a.amount == b.amount != g.amount and g.line not in flagged:
                flag(g, "DR006", f"monthly gift of {money(g.amount)} between gifts of "
                     f"{money(a.amount)}")
    seen: set[str] = set()
    for orig, again in ds.conflicts:
        if again.id not in seen:
            seen.add(again.id)
            findings.append(Finding("DR012", again.id, f"donors.csv:{again.line}", "",
                                    f"household {again.household} here, {orig.household} on "
                                    f"donors.csv:{orig.line}"))
    findings.sort(key=lambda f: (f.rule, f.ref.split(":")[0], f.line))
    return findings, out, net


def segment_of(r: int, f: int) -> str:
    if r >= 4 and f >= 4:
        return "champions"
    if r >= 3 and f >= 3:
        return "loyal"
    if r >= 4 and f == 1:
        return "recent one-gift"
    if r >= 3:
        return "promising"
    if r == 2:
        return "at risk" if f >= 3 else "slipping"
    return "lapsed loyal" if f >= 3 else "lapsed"


def score(value: int, edges: tuple[int, ...], lower_is_better: bool = False) -> int:
    """1 plus the number of edges passed: at most each edge for recency, at least each edge
    otherwise."""
    return 1 + sum(1 for e in edges if (value <= e if lower_is_better else value >= e))


def suggest_ask(last: int, largest: int, policy: Policy) -> tuple[str, int | None, str]:
    """The ask rule: (action, ask in cents or None, reason)."""
    if largest >= policy.major_gift_cents:
        return ("personal ask", None, f"largest gift {money(largest)} is at least the major "
                f"gift level {money(policy.major_gift_cents)}: plan a personal conversation, "
                "not a ladder ask")
    cap = Fraction(largest * policy.cap_pct, 100)
    rung = next((x for x in policy.ladder if x > last), None)
    if rung is not None and rung <= cap:
        return ("upgrade", rung, f"next rung above the last gift {money(last)} is "
                f"{money(rung)}, within {policy.cap_pct}% of the largest gift "
                f"{money(largest)} ({money(cap)})")
    if rung is None:
        return ("renew", last, f"no rung above the last gift {money(last)}: ask to renew at "
                "it")
    return ("renew", last, f"next rung {money(rung)} is above {policy.cap_pct}% of the "
            f"largest gift {money(largest)} ({money(cap)}): ask to renew at {money(last)}")


def analyze(ds: Dataset, policy: Policy) -> Analysis:
    as_of = policy.as_of or ds.as_of
    if as_of is None:
        raise InputError("there are no gifts to read and no as_of date in the policy")
    sm = policy.start_month
    findings, out, net = _rules(ds, as_of)
    by_line = {g.line: g for g in ds.gifts}
    conflicted = {orig.id for orig, _ in ds.conflicts}

    def unit_of(donor: str) -> str:
        d = ds.donors[donor]
        return d.household if policy.merge_households and d.household and \
            donor not in conflicted else donor

    members: dict[str, list[str]] = defaultdict(list)
    for did in sorted(ds.donors):
        members[unit_of(did)].append(did)
    counted = sorted((by_line[line] for line, n in net.items() if n > 0),
                     key=lambda g: (g.date, g.line))
    units: dict[str, Unit] = {}
    for uid in sorted(members):
        units[uid] = Unit(uid, tuple(members[uid]),
                          min(ds.donors[m].first for m in members[uid]))
    for g in counted:
        u = units[unit_of(g.donor)]
        fy = fiscal_year(g.date, sm)
        u.dollars[fy] = u.dollars.get(fy, 0) + net[g.line]
        u.gifts[fy] = u.gifts.get(fy, 0) + 1
        u.history.append((g.date, net[g.line], g.type))
        u.acquired = min(u.acquired, g.date)
    for u in units.values():
        u.acquired_fy = fiscal_year(u.acquired, sm)
    cur_fy = fiscal_year(as_of, sm)
    first_fy = min((fiscal_year(g.date, sm) for g in counted), default=cur_fy)
    fys = list(range(first_fy, cur_fy + 1))
    givers = {y: sorted(u.id for u in units.values() if u.gave(y)) for y in fys}

    def cat(u: Unit, y: int) -> str:
        if u.acquired_fy == y:
            return "new"
        if y - 1 < first_fy:
            return "returning"
        return "repeat" if u.gave(y - 1) else "reactivated"

    major = policy.major_gift_cents
    years = []
    for y in fys:
        gs = [g for g in counted if fiscal_year(g.date, sm) == y]
        kept = [g for g in ds.gifts if g.line not in out and fiscal_year(g.date, sm) == y]
        refunds = [g for g in kept if g.type == "refund"]
        cats: Counter[str] = Counter()
        cat_dollars: Counter[str] = Counter()
        for uid in givers[y]:
            c = cat(units[uid], y)
            cats[c] += 1
            cat_dollars[c] += units[uid].dollars[y]
        years.append(Year(
            y, as_of < fy_end(y, sm), len(givers[y]), sum(net[g.line] for g in gs), len(gs),
            median([net[g.line] for g in gs]), {c: cats[c] for c in CATEGORIES},
            {c: cat_dollars[c] for c in CATEGORIES},
            sum(1 for g in gs if net[g.line] >= major),
            sum(net[g.line] for g in gs if net[g.line] >= major),
            (sum(1 for g in kept if g.type == "soft-credit"),
             sum(g.amount for g in kept if g.type == "soft-credit")),
            (sum(1 for g in kept if g.type == "in-kind"),
             sum(g.amount for g in kept if g.type == "in-kind")),
            (len(refunds), sum(abs(g.amount) for g in refunds))))
    pairs = []
    for y in fys[1:]:
        prev, cur = set(givers[y - 1]), set(givers[y])
        kept_ids = prev & cur
        by_cat: dict[str, tuple[int, int]] = {}
        for c in CATEGORIES:
            group = [uid for uid in prev if cat(units[uid], y - 1) == c]
            by_cat[c] = (len(group), sum(1 for uid in group if uid in cur))
        moves: Counter[str] = Counter()
        md: Counter[str] = Counter()
        for uid in sorted(prev | cur):
            u = units[uid]
            a, b = u.dollars.get(y - 1, 0), u.dollars.get(y, 0)
            if uid not in prev:
                m = "new" if u.acquired_fy == y else "reactivated"
            elif uid not in cur:
                m = "lapsed"
            else:
                m = "upgraded" if b > a else "downgraded" if b < a else "same"
            moves[m] += 1
            md[m] += b - a
        pairs.append(Pair(
            y - 1, y, as_of < fy_end(y, sm), len(prev), len(cur), len(kept_ids),
            sum(units[i].dollars[y - 1] for i in prev), sum(units[i].dollars[y] for i in cur),
            sum(units[i].dollars[y] for i in kept_ids),
            sum(units[i].gifts[y - 1] for i in prev), sum(units[i].gifts[y] for i in kept_ids),
            by_cat, {m: moves[m] for m in MOVES}, {m: md[m] for m in MOVES}))
    cohorts = []
    for c in fys:
        group = [uid for uid in givers[c] if units[uid].acquired_fy == c]
        if group:
            cohorts.append((c, len(group), [sum(1 for uid in group if units[uid].gave(y))
                                            for y in fys if y >= c]))
    last_fy = cur_fy - 1
    lybunt = []
    if last_fy in givers:
        for uid in givers[last_fy]:
            u = units[uid]
            if u.gave(cur_fy):
                continue
            ld = u.last
            assert ld is not None
            lybunt.append({"unit": uid, "last_fy_cents": u.dollars[last_fy],
                           "last_gift": ld[0].isoformat(), "last_gift_cents": ld[1],
                           "lifetime_cents": u.lifetime, "years": u.years,
                           "largest_cents": u.largest})
    lybunt.sort(key=lambda r: (-r["last_fy_cents"], r["unit"]))
    window = [y for y in range(last_fy - policy.sybunt_years, last_fy) if y in givers]
    sybunt = []
    for u in units.values():
        if u.gave(cur_fy) or u.gave(last_fy):
            continue
        gave = [y for y in window if u.gave(y)]
        if not gave:
            continue
        ld = u.last
        assert ld is not None
        sybunt.append({"unit": u.id, "last_fy": gave[-1], "last_fy_cents": u.dollars[gave[-1]],
                       "last_gift": ld[0].isoformat(), "last_gift_cents": ld[1],
                       "lifetime_cents": u.lifetime, "years": u.years})
    sybunt.sort(key=lambda r: (-r["last_fy"], -r["last_fy_cents"], r["unit"]))
    monthly, monthly_years = _monthly(ds, counted, net, as_of, policy, fys)
    rfm = _rfm(units, as_of, cur_fy, policy)
    upgrades = []
    for u in units.values():
        ld = u.last
        if ld is None or fiscal_year(ld[0], sm) < last_fy:
            continue
        if ld[2] == "recurring" and u.largest < major:
            continue
        action, ask, why = suggest_ask(ld[1], u.largest, policy)
        upgrades.append({"unit": u.id, "action": action, "ask_cents": ask,
                         "last_gift": ld[0].isoformat(), "last_gift_cents": ld[1],
                         "largest_cents": u.largest, "gifts": u.count,
                         "lybunt": not u.gave(cur_fy), "reason": why})
    upgrades.sort(key=lambda r: (ACTIONS.index(r["action"]),
                                 -(r["ask_cents"] or r["largest_cents"]), r["unit"]))
    skipped_monthly = sum(1 for u in units.values() if u.last and u.last[2] == "recurring"
                          and fiscal_year(u.last[0], sm) >= last_fy and u.largest < major)
    campaigns = _by_key(counted, net, lambda g: g.campaign, units, unit_of)
    for row in campaigns:
        c = ds.campaigns.get(row["key"])
        row["kind"] = c.kind if c else "(none)" if row["key"] == "(none)" else "unknown"
    funds = _by_key(counted, net, lambda g: g.fund, units, unit_of)
    pledges = _pledges(ds, net, by_line)
    totals = _totals(ds, policy, as_of, findings, units, fys, years, pairs, lybunt, sybunt,
                     monthly, rfm, upgrades, counted, cur_fy, skipped_monthly, pledges)
    an = Analysis(ds, policy, as_of, findings, units, fys, years, pairs, cohorts, lybunt,
                  sybunt, monthly, monthly_years, rfm, upgrades, campaigns, funds, pledges,
                  totals, {})
    an.story = _story(an)
    return an


def _by_key(counted: list[Gift], net: dict[int, int], key: Any, units: dict[str, Unit],
            unit_of: Any) -> list[dict[str, Any]]:
    acc: dict[str, list[Any]] = {}
    for g in counted:
        k = key(g) or "(none)"
        row = acc.setdefault(k, [0, 0, set()])
        row[0] += 1
        row[1] += net[g.line]
        row[2].add(unit_of(g.donor))
    rows = [{"key": k, "gifts": v[0], "dollars": v[1], "donors": len(v[2])}
            for k, v in acc.items()]
    rows.sort(key=lambda r: (-r["dollars"], r["key"]))
    return rows


def _pledges(ds: Dataset, net: dict[int, int], by_line: dict[int, Gift]) -> dict[str, Any]:
    paid: Counter[str] = Counter()
    for line, n in net.items():
        g = by_line[line]
        if g.type == "pledge-payment" and g.pledge in ds.pledges:
            paid[g.pledge] += n
    rows = [{"pledge": p.id, "donor": p.donor, "date": p.date.isoformat(),
             "pledged_cents": p.amount, "paid_cents": paid[p.id],
             "open_cents": max(0, p.amount - paid[p.id])}
            for p in sorted(ds.pledges.values(), key=lambda p: (p.date, p.id))]
    return {"count": len(rows), "pledged": sum(r["pledged_cents"] for r in rows),
            "paid": sum(r["paid_cents"] for r in rows),
            "open": sum(r["open_cents"] for r in rows),
            "fully_paid": sum(1 for r in rows if r["open_cents"] == 0), "rows": rows}


def _monthly(ds: Dataset, counted: list[Gift], net: dict[int, int], as_of: date,
             policy: Policy, fys: list[int]) -> tuple[list[Monthly], list[dict[str, Any]]]:
    sm = policy.start_month
    runs: dict[str, list[Gift]] = defaultdict(list)
    for g in counted:
        if g.type == "recurring":
            runs[g.donor].append(g)
    monthly = []
    yr: dict[int, Counter[str]] = {y: Counter() for y in fys}
    payers: dict[int, set[str]] = {y: set() for y in fys}
    for donor in sorted(runs):
        run = runs[donor]
        missed = 0
        for a, b in zip(run, run[1:], strict=False):
            gap = max(0, months_between(a.date, b.date) - 1)
            missed += gap
            yr[fiscal_year(b.date, sm)]["missed"] += gap
        for g in run:
            y = fiscal_year(g.date, sm)
            payers[y].add(donor)
            yr[y]["dollars"] += net[g.line]
        now = max(0, months_between(run[-1].date, as_of) - 1)
        status = "stopped" if now >= policy.stopped_after_missed else \
            "lagging" if now else "active"
        monthly.append(Monthly(donor, run[0].date, run[-1].date, len(run), missed,
                               net[run[-1].line], now, status))
        yr[fiscal_year(run[0].date, sm)]["starters"] += 1
        if status == "stopped":
            yr[fiscal_year(run[-1].date, sm)]["stopped"] += 1
    rows = []
    for y in fys:
        donors = len(payers[y])
        rows.append({"fy": y, "donors": donors, "starters": yr[y]["starters"],
                     "stopped": yr[y]["stopped"], "missed": yr[y]["missed"],
                     "dollars": yr[y]["dollars"], "churn": Fraction(yr[y]["stopped"], donors)
                     if donors else Fraction(0)})
    return monthly, rows


def _rfm(units: dict[str, Unit], as_of: date, cur_fy: int, policy: Policy
         ) -> list[dict[str, Any]]:
    since = cur_fy - policy.window_years + 1
    rows = []
    for u in units.values():
        hist = [(d, n) for d, n, _ in u.history
                if fiscal_year(d, policy.start_month) >= since]
        if not hist:
            continue
        months = month_index(as_of) - month_index(hist[-1][0])
        total = sum(n for _, n in hist)
        r = score(months, policy.recency_max, lower_is_better=True)
        f = score(len(hist), policy.frequency_min)
        m = score(total, policy.monetary_min)
        rows.append({"unit": u.id, "months": months, "gifts": len(hist), "cents": total,
                     "r": r, "f": f, "m": m, "segment": segment_of(r, f)})
    rows.sort(key=lambda x: (SEGMENTS.index(x["segment"]), -x["m"], -x["cents"], x["unit"]))
    return rows


def _totals(ds: Dataset, policy: Policy, as_of: date, findings: list[Finding],
            units: dict[str, Unit], fys: list[int], years: list[Year], pairs: list[Pair],
            lybunt: list[dict[str, Any]], sybunt: list[dict[str, Any]],
            monthly: list[Monthly], rfm: list[dict[str, Any]], upgrades: list[dict[str, Any]],
            counted: list[Gift], cur_fy: int, skipped_monthly: int,
            pledges: dict[str, Any]) -> dict[str, Any]:
    by_rule = Counter(f.rule for f in findings)
    households = {d.household for d in ds.donors.values() if d.household}
    return {
        "as_of": as_of.isoformat(), "fiscal_years": [fy_label(y) for y in fys],
        "current_fy": fy_label(cur_fy), "start_month": policy.start_month,
        "donor_records": len(ds.donors), "households": len(households),
        "units": sum(1 for u in units.values() if u.history),
        "merge_households": policy.merge_households,
        "gift_rows": len(ds.gifts), "counted_gifts": len(counted),
        "problems": len(ds.problems), "findings": len(findings),
        "by_rule": {r: by_rule[r] for r in RULES},
        "lybunt": len(lybunt), "lybunt_cents": sum(r["last_fy_cents"] for r in lybunt),
        "sybunt": len(sybunt), "sybunt_cents": sum(r["last_fy_cents"] for r in sybunt),
        "monthly": {s: sum(1 for m in monthly if m.status == s) for s in STATUSES},
        "segments": {s: sum(1 for r in rfm if r["segment"] == s) for s in SEGMENTS},
        "upgrades": {a: sum(1 for r in upgrades if r["action"] == a) for a in ACTIONS},
        "monthly_skipped_asks": skipped_monthly,
        "pledges": {k: v for k, v in pledges.items() if k != "rows"},
        "lifetime_cents": sum(y.dollars for y in years),
    }


def _story(an: Analysis) -> dict[str, Any]:
    """Numbers behind the story lines, each present only when the data supports it."""
    s: dict[str, Any] = {}
    p = an.headline
    y = an.year(p.cur) if p else (an.years[-1] if an.years else None)
    if y and y.donors:
        s["year"] = {"fy": fy_label(y.fy), "donors": y.donors, "dollars": money(y.dollars),
                     "gifts": y.gifts, "average": money(y.average), "median": money(y.median),
                     "partial": y.partial, "as_of": an.as_of.isoformat()}
    if p and p.prev_donors:
        s["retention"] = {"prev": fy_label(p.prev), "cur": fy_label(p.cur),
                          "prev_donors": p.prev_donors, "retained": p.retained,
                          "pct": show(p.donor_rate * 100, 1),
                          "dollar_pct": show(p.dollar_rate * 100, 1),
                          "gift_pct": show(p.gift_rate * 100, 1)}
        new, rep = p.cat_rate("new"), p.cat_rate("repeat")
        if new is not None and rep is not None and min(p.by_cat["new"][0],
                                                       p.by_cat["repeat"][0]) >= 20:
            gap = (rep - new) * 100
            s["first_year"] = {"new_pct": show(new * 100, 1), "repeat_pct": show(rep * 100, 1),
                               "new_n": p.by_cat["new"][0], "repeat_n": p.by_cat["repeat"][0],
                               "gap": show(gap, 1), "shape": "lower" if gap >= 5
                               else "higher" if gap <= -5 else "close"}
        gains = sum(p.move_dollars[m] for m in GAINS)
        losses = -sum(p.move_dollars[m] for m in LOSSES)
        s["waterfall"] = {"new": p.moves["new"], "reactivated": p.moves["reactivated"],
                          "lapsed": p.moves["lapsed"],
                          "net_donors": p.cur_donors - p.prev_donors,
                          "gains": money(gains), "losses": money(losses),
                          "net": money(p.cur_dollars - p.prev_dollars),
                          "covered": gains >= losses}
    if an.lybunt:
        top = an.lybunt[:max(1, len(an.lybunt) // 10)]
        tot = an.totals["lybunt_cents"]
        s["lybunt"] = {"n": len(an.lybunt), "cents": money(tot), "top_n": len(top),
                       "top_pct": show(pct(sum(r["last_fy_cents"] for r in top), tot), 0),
                       "last": fy_label(an.fys[-1] - 1), "cur": fy_label(an.fys[-1])}
    if an.sybunt:
        s["sybunt"] = {"n": len(an.sybunt), "cents": money(an.totals["sybunt_cents"])}
    done = [c for c in an.cohorts if len(c[2]) >= 3 and c[1] >= 20]
    if done:
        fy, size, gave = done[0]
        s["cohort"] = {"fy": fy_label(fy), "size": size,
                       "next_pct": show(pct(gave[1], size), 1),
                       "last_pct": show(pct(gave[-1], size), 1), "last": fy_label(an.fys[-1])}
    if y is None:
        return s
    mrow = next((r for r in an.monthly_years if r["fy"] == y.fy), None)
    if mrow and mrow["donors"]:
        s["monthly"] = {"fy": fy_label(y.fy), "donors": mrow["donors"],
                        "stopped": mrow["stopped"], "churn": show(mrow["churn"] * 100, 1),
                        "missed": mrow["missed"], "active": an.totals["monthly"]["active"],
                        "lagging": an.totals["monthly"]["lagging"]}
    if y.major_gifts:
        s["major"] = {"fy": fy_label(y.fy), "n": y.major_gifts,
                      "level": money(an.policy.major_gift_cents),
                      "pct": show(pct(y.major_dollars, y.dollars), 1),
                      "gifts_pct": show(pct(y.major_gifts, y.gifts), 1)}
    if y.soft[0] or y.inkind[0]:
        s["excluded"] = {"fy": fy_label(y.fy), "inkind": money(y.inkind[1]),
                         "inkind_n": y.inkind[0], "soft": money(y.soft[1]),
                         "soft_n": y.soft[0]}
    if an.findings:
        s["quality"] = {"n": len(an.findings),
                        "left_out": sum(1 for f in an.findings if not RULES[f.rule].keeps)}
    return s
