"""Seeded generator for the synthetic demo: one made-up nonprofit, five fiscal years of gifts
(FY2022 to FY2026, July to June) up to the as-of date 2026-06-30.

Every donor, campaign and amount is invented. Donors are D plus five digits, households H
plus five digits, campaigns are plain ids (FY24-YEAREND, MONTHLY, CAP-BUILD), and channel and
region are random synthetic attributes. There are no names, addresses or contact details.

The baseline is ordinary giving with a realistic shape: donors acquired before the data
starts and a new class each year, first-year donors renewing far less often than donors with
a giving history, upgrades and downgrades from year to year, a monthly giving program with
missed payments and cancellations, an event with in-kind gifts, soft credits between
household members, a few refunds, some major gifts and a capital campaign paid in pledge
installments. On top of that the generator plants an exact number of data-quality problems
for each rule DR001 to DR012 (PLANTED); the tests check that each rule fires exactly that
often and nothing else fires.
"""

from __future__ import annotations

import csv
import io
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from donor_retention.model import (
    CAMPAIGN_COLUMNS,
    DONOR_COLUMNS,
    FILES,
    GIFT_COLUMNS,
    PLEDGE_COLUMNS,
)
from donor_retention.policy import POLICY_TOML

SEED = 20261206
START = date(2021, 7, 1)
AS_OF = date(2026, 6, 30)
FYS = (2022, 2023, 2024, 2025, 2026)
NEW_PER_FY = {2022: 640, 2023: 700, 2024: 610, 2025: 680, 2026: 650}
PRIOR = 1450
MONTHLY_CENTS = (1000, 1500, 2000, 2500, 3000, 5000, 10000)
CHANNELS = (("mail", 42), ("online", 38), ("event", 12), ("phone", 8))
APPEAL = {"mail": "mail", "online": "email", "event": "event", "phone": "phone"}
# Share of a year's one-time gifts by campaign, in percent.
CAMPAIGN_MIX = (("YEAREND", 40), ("SPRING", 20), ("GIVEDAY", 10), ("EVENT", 8),
                ("GENERAL", 22))
PLANTED = {"DR001": 5, "DR002": 4, "DR003": 4, "DR004": 3, "DR005": 4, "DR006": 5,
           "DR007": 3, "DR008": 4, "DR009": 3, "DR010": 3, "DR011": 4, "DR012": 3}
UNKNOWN_CAMPAIGNS = ("FY24-YE", "SPRING24", "GALA", "FY25-GIVE")


@dataclass
class Row:
    date: date
    donor: str
    cents: int
    type: str
    campaign: str
    fund: str
    appeal: str
    seq: int
    refund_of: Any = ""
    pledge: str = ""
    soft: str = ""
    dup: Any = None
    id: str = ""


@dataclass
class Giver:
    id: str
    first: date | None
    channel: str
    region: str
    level: int
    acquired: int | None
    last_fy: int | None = None
    streak: int = 0
    household: str = ""
    partner: str = ""
    monthly: list[date] = field(default_factory=list)
    pledger: bool = False


def fy_of(d: date) -> int:
    return d.year + (1 if d.month >= 7 else 0)


def _day(rng: random.Random, a: date, b: date) -> date:
    return a + timedelta(rng.randint(0, (b - a).days))


def campaign_rows() -> list[list[str]]:
    rows = []
    for y in FYS:
        yy = y % 100
        rows += [[f"FY{yy}-EVENT", "event", f"{y - 1}-10-01", f"{y - 1}-10-31"],
                 [f"FY{yy}-YEAREND", "year-end", f"{y - 1}-11-15", f"{y - 1}-12-31"],
                 [f"FY{yy}-SPRING", "appeal", f"{y}-03-01", f"{y}-04-30"],
                 [f"FY{yy}-GIVEDAY", "giving-day", f"{y}-05-06", f"{y}-05-06"]]
    rows += [["CAP-BUILD", "capital", "2024-07-01", "2026-06-30"],
             ["GENERAL", "general", str(START), ""], ["MONTHLY", "monthly", str(START), ""]]
    return rows


def _window(y: int, kind: str) -> tuple[date, date]:
    return {"EVENT": (date(y - 1, 10, 1), date(y - 1, 10, 31)),
            "YEAREND": (date(y - 1, 11, 15), date(y - 1, 12, 31)),
            "SPRING": (date(y, 3, 1), date(y, 4, 30)),
            "GIVEDAY": (date(y, 5, 6), date(y, 5, 6))}.get(kind, (date(y - 1, 7, 1),
                                                                    date(y, 6, 30)))


def _pick(rng: random.Random, weighted: tuple[tuple[str, int], ...]) -> str:
    x = rng.randrange(sum(w for _, w in weighted))
    for k, w in weighted:
        if x < w:
            return k
        x -= w
    raise AssertionError


def _nice(dollars: int) -> int:
    step = 5 if dollars < 100 else 25 if dollars < 1000 else 100
    return max(step, (dollars + step // 2) // step * step)


def _level(rng: random.Random) -> int:
    u = rng.random()
    if u < 0.50:
        return rng.choice((20, 25, 30, 35, 40, 50))
    if u < 0.82:
        return rng.choice((50, 60, 75, 100, 120))
    if u < 0.95:
        return rng.choice((150, 200, 250, 300))
    if u < 0.988:
        return rng.choice((500, 750, 1000, 1500))
    if u < 0.997:
        return rng.choice((2500, 5000))
    return rng.choice((10000, 15000, 25000))


class _Gen:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.rows: list[Row] = []
        self.givers: list[Giver] = []
        self.pledges: list[list[Any]] = []
        self.seq = 0
        total = PRIOR + sum(NEW_PER_FY.values()) + 40
        self.ids = [f"D{n:05d}" for n in self.rng.sample(range(1, 100000), total)]
        self.households = [f"H{n:05d}" for n in self.rng.sample(range(1, 100000), 2000)]

    def row(self, d: date, donor: str, cents: int, kind: str, campaign: str, fund: str,
            appeal: str, **kw: Any) -> Row:
        self.seq += 1
        r = Row(d, donor, cents, kind, campaign, fund, appeal, self.seq, **kw)
        self.rows.append(r)
        return r

    def giver(self, first: date | None, acquired: int | None) -> Giver:
        rng = self.rng
        g = Giver(self.ids.pop(), first, _pick(rng, CHANNELS), f"R{rng.randint(1, 5)}",
                  _level(rng), acquired)
        self.givers.append(g)
        return g

    def monthly(self, g: Giver, start: date) -> None:
        """Simulate a monthly gift from start to the as-of date: misses and a stop."""
        rng = self.rng
        g.channel = "online"
        cents = rng.choice(MONTHLY_CENTS)
        upgraded = False
        y, m, day = start.year, start.month, min(start.day, 28)
        while True:
            d = date(y, m, day)
            if d > AS_OF:
                break
            if g.monthly and rng.random() < 0.017:
                break
            if not g.monthly or rng.random() >= 0.02:
                g.monthly.append(d)
                if not upgraded and len(g.monthly) > 3 and rng.random() < 0.01:
                    upgraded = True
                    cents = next((c for c in MONTHLY_CENTS if c > cents), cents)
                self.row(d, g.id, cents, "recurring", "MONTHLY", "unrestricted", "web")
            m += 1
            if m == 13:
                y, m = y + 1, 1

    def gift_year(self, g: Giver, y: int, first: bool = False) -> None:
        rng = self.rng
        if not first and g.last_fy == y - 1:
            r = rng.random()
            if r < 0.22:
                num, den = rng.choice(((5, 4), (3, 2), (2, 1)))
                g.level = _nice(g.level * num // den)
            elif r >= 0.62:
                num, den = rng.choice(((1, 2), (2, 3), (4, 5)))
                g.level = _nice(g.level * num // den)
        n = 1 if g.level >= 2500 else int(_pick(rng, (("1", 60), ("2", 25), ("3", 10),
                                                      ("4", 5))))
        dates = []
        for i in range(n):
            kind = _pick(rng, CAMPAIGN_MIX)
            a, b = _window(y, kind)
            if first and i == 0 and g.first is not None:
                d, kind = g.first, "GENERAL"
            else:
                d = _day(rng, a, b)
            if g.first is not None and d < g.first:
                d = g.first
            dates.append((d, kind))
        dates.sort()
        if g.first is None:
            g.first = dates[0][0]
        for i, (d, kind) in enumerate(dates):
            dollars = g.level if i == 0 else _nice(g.level * rng.choice((1, 1, 2)) // 2)
            fund = _pick(rng, (("unrestricted", 72), ("programs", 18), ("scholarship", 10)))
            camp = "GENERAL" if kind == "GENERAL" else f"FY{y % 100}-{kind}"
            r = self.row(d, g.id, dollars * 100, "one-time", camp, fund,
                         "web" if g.channel == "online" and rng.random() < 0.5
                         else APPEAL[g.channel])
            if g.partner and rng.random() < 0.04:
                self.row(d, g.partner, dollars * 100, "soft-credit", camp, fund, r.appeal,
                         soft=g.id)
            if rng.random() < 0.008 and d + timedelta(30) <= AS_OF:
                back = r.cents if rng.random() < 0.7 else r.cents // 2
                self.row(d + timedelta(rng.randint(2, 25)), g.id, -back, "refund", camp,
                         fund, r.appeal, refund_of=r)
        g.last_fy = y
        g.streak = g.streak + 1 if not first else 1

    def run(self) -> None:
        rng = self.rng
        for _ in range(PRIOR):
            g = self.giver(_day(rng, date(2010, 1, 1), date(2021, 6, 30)), None)
            if rng.random() < 0.55:
                g.last_fy, g.streak = 2021, rng.randint(1, 8)
                if rng.random() < 0.05:
                    self.monthly(g, _day(rng, START, date(2021, 7, 28)))
            else:
                g.last_fy, g.streak = 2021 - rng.randint(1, 6), 1
        ids = self.households
        for y in FYS:
            fresh = []
            for _ in range(NEW_PER_FY[y]):
                g = self.giver(None, y)
                g.first = _day(rng, date(y - 1, 7, 1), date(y, 6, 30))
                fresh.append(g)
            if y == FYS[0]:
                self._households(ids)
            else:
                self._households(ids, fresh)
            for g in self.givers:
                paid = [d for d in g.monthly if fy_of(d) == y]
                if g.acquired == y:
                    if not g.monthly and rng.random() < 0.07:
                        self.monthly(g, g.first or date(y, 1, 1))
                        g.first = g.monthly[0]
                        g.last_fy, g.streak = y, 1
                    else:
                        self.gift_year(g, y, first=True)
                    continue
                if g.acquired is not None and g.acquired > y:
                    continue
                if paid:
                    g.last_fy, g.streak = y, g.streak + 1
                    if rng.random() < 0.12:
                        self.gift_year(g, y)
                    continue
                if g.last_fy == y - 1:
                    p = 0.19 if g.acquired == y - 1 else min(0.80, 0.52 + 0.04 * g.streak)
                else:
                    p = {2: 0.10, 3: 0.06}.get(y - (g.last_fy or 2000), 0.03)
                if g.level >= 500:
                    p += 0.08
                if rng.random() < p:
                    if not g.monthly and g.last_fy == y - 1 and rng.random() < 0.012:
                        self.monthly(g, _day(rng, date(y - 1, 7, 1), date(y, 5, 28)))
                        g.last_fy, g.streak = y, g.streak + 1
                    else:
                        self.gift_year(g, y)
            self._inkind(y)
        self._capital()

    def _households(self, ids: list[str], pool: list[Giver] | None = None) -> None:
        rng = self.rng
        cand = [g for g in (pool if pool is not None else self.givers) if not g.household]
        rng.shuffle(cand)
        pairs = len(cand) * 11 // 100
        for i in range(pairs):
            a, b = cand[2 * i], cand[2 * i + 1]
            a.household = b.household = ids.pop()
            a.partner, b.partner = b.id, a.id

    def _inkind(self, y: int) -> None:
        rng = self.rng
        active = sorted((g for g in self.givers if g.last_fy == y and g.first
                         and g.first <= date(y - 1, 10, 1)), key=lambda g: g.id)
        for g in rng.sample(active, min(len(active), 60)):
            self.row(_day(rng, date(y - 1, 10, 1), date(y - 1, 10, 31)), g.id,
                     _nice(rng.randint(40, 900)) * 100, "in-kind", f"FY{y % 100}-EVENT",
                     "event", "event")

    def _capital(self) -> None:
        rng = self.rng
        able = sorted((g for g in self.givers if g.first and g.first < date(2024, 1, 1)
                       and g.level >= 500 and not g.monthly), key=lambda g: g.id)
        for n, g in enumerate(rng.sample(able, min(len(able), 24)), start=1):
            g.pledger = True
            pid = f"P{n:04d}"
            when = _day(rng, date(2024, 7, 15), date(2026, 3, 31))
            total = rng.choice((2500, 5000, 10000, 15000, 25000)) * 100
            self.pledges.append([pid, g.id, when, total])
            parts = rng.randint(2, 4)
            each = total // parts
            for i in range(parts):
                d = when + timedelta(rng.randint(0, 20) + 182 * i)
                if d > AS_OF:
                    break
                cents = each if i < parts - 1 else total - each * (parts - 1)
                self.row(d, g.id, cents, "pledge-payment", "CAP-BUILD", "capital", "mail",
                         pledge=pid)


def _plant(gen: _Gen) -> list[list[str]]:
    """Plant PLANTED problems on distinct donors. Returns extra donors.csv rows."""
    rng = gen.rng
    by: dict[str, list[Row]] = {}
    for r in gen.rows:
        by.setdefault(r.donor, []).append(r)
    refunded = {id(r.refund_of) for r in gen.rows if r.type == "refund"}
    used: set[str] = set()
    plain = sorted((g for g in gen.givers if not g.monthly and not g.pledger),
                   key=lambda g: g.id)
    rng.shuffle(plain)

    def one_time(g: Giver) -> list[Row]:
        return [r for r in by.get(g.id, []) if r.type == "one-time" and id(r) not in refunded]

    def take(test: Any = None, pool: list[Giver] | None = None) -> Giver:
        for g in (plain if pool is None else pool):
            if g.id not in used and (test is None or test(g)):
                used.add(g.id)
                return g
        raise AssertionError("no donor left to plant on")

    for _ in range(PLANTED["DR001"]):
        def ok(g: Giver) -> bool:
            cash = sorted((r for r in by.get(g.id, []) if r.type in ("one-time",)),
                          key=lambda r: r.date)
            return (g.acquired is not None and len(cash) >= 2 and len(one_time(g)) == len(cash)
                    and (cash[1].date - cash[0].date).days >= 10)
        g = take(ok)
        cash = sorted((r for r in by[g.id] if r.type == "one-time"), key=lambda r: r.date)
        g.first = cash[0].date + timedelta(rng.randint(1, (cash[1].date - cash[0].date).days))
    for _ in range(PLANTED["DR002"]):
        g = take(lambda g: bool(one_time(g)))
        r = rng.choice(one_time(g))
        r.cents = -r.cents
    kinds = ["blank", "unknown", "other", "more"]
    for k in kinds[:PLANTED["DR003"]]:
        g = take(lambda g: any(r.date + timedelta(10) <= AS_OF for r in one_time(g)))
        r = rng.choice([r for r in one_time(g) if r.date + timedelta(10) <= AS_OF])
        ref: Any = r
        cents = -(r.cents // 2)
        if k == "blank":
            ref = ""
        elif k == "unknown":
            ref = "G0000000"
        elif k == "other":
            ref = rng.choice(one_time(take(lambda g: bool(one_time(g)))))
        else:
            cents = -(r.cents + 1000)
        gen.row(r.date + timedelta(rng.randint(2, 9)), g.id, cents, "refund", r.campaign,
                r.fund, r.appeal, refund_of=ref)
    for _ in range(PLANTED["DR004"]):
        g = take(lambda g: bool(one_time(g)))
        r = rng.choice(one_time(g))
        gen.row(r.date, r.donor, r.cents, r.type, r.campaign, r.fund, r.appeal, dup=r)
    for i in range(PLANTED["DR005"]):
        gen.row(_day(rng, START, AS_OF), gen.ids.pop(), rng.choice((25, 50, 100)) * 100,
                "one-time", "GENERAL", "unrestricted", "web" if i % 2 else "mail")
    steady = sorted((g for g in gen.givers if len(g.monthly) >= 8 and len(
        {r.cents for r in by[g.id] if r.type == "recurring"}) == 1), key=lambda g: g.id)
    for _ in range(PLANTED["DR006"]):
        g = take(pool=steady)
        run = [r for r in by[g.id] if r.type == "recurring"]
        rng.choice(run[2:-2]).cents *= 10
    for _ in range(PLANTED["DR007"]):
        g = take()
        gen.row(AS_OF + timedelta(rng.randint(1, 45)), g.id, g.level * 100, "one-time",
                "GENERAL", "unrestricted", APPEAL[g.channel])
    for _ in range(PLANTED["DR008"]):
        g = take(lambda g: g.first is not None)
        gen.row(_day(rng, max(g.first or START, START), AS_OF), g.id, 0, "one-time",
                "GENERAL", "unrestricted", APPEAL[g.channel])
    pledged = {p[0]: p for p in gen.pledges}
    pay: dict[str, list[Row]] = {}
    for r in gen.rows:
        if r.type == "pledge-payment":
            pay.setdefault(r.pledge, []).append(r)
    options = sorted(pid for pid, rs in pay.items() if max(r.date for r in rs)
                     + timedelta(15) <= AS_OF)
    for pid in rng.sample(options, PLANTED["DR009"]):
        rs = pay[pid]
        last = max(r.date for r in rs)
        over = pledged[pid][3] - sum(r.cents for r in rs) + 50000
        gen.row(last + timedelta(rng.randint(5, min(60, (AS_OF - last).days))), rs[0].donor,
                over, "pledge-payment", "CAP-BUILD", "capital", "mail", pledge=pid)
    for _ in range(PLANTED["DR010"]):
        g = take(lambda g: bool(one_time(g)))
        r = rng.choice(one_time(g))
        gen.row(r.date, g.id, r.cents, "soft-credit", r.campaign, r.fund, r.appeal, soft=g.id)
    for name in UNKNOWN_CAMPAIGNS[:PLANTED["DR011"]]:
        g = take(lambda g: bool(one_time(g)))
        rng.choice(one_time(g)).campaign = name
    extra = []
    for _ in range(PLANTED["DR012"]):
        g = take(lambda g: bool(g.household))
        extra.append([g.id, str(g.first), gen.households.pop() + "x", g.channel, g.region])
    return extra


def _csv(cols: tuple[str, ...], rows: list[list[str]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()


def demo_inputs(seed: int = SEED) -> dict[str, str]:
    """The four input files as text, keyed like model.FILES."""
    gen = _Gen(seed)
    gen.run()
    extra = _plant(gen)
    rows = sorted(gen.rows, key=lambda r: (r.date, r.seq))
    n = 0
    for r in rows:
        if r.dup is None:
            n += 1
            r.id = f"G{n:07d}"
    for r in rows:
        if r.dup is not None:
            r.id = r.dup.id
    gifts = [[r.id, r.donor, str(r.date), str(r.cents), r.type, r.campaign, r.fund, r.appeal,
              r.refund_of.id if isinstance(r.refund_of, Row) else r.refund_of, r.pledge,
              r.soft] for r in rows]
    donors = [[g.id, str(g.first), g.household, g.channel, g.region]
              for g in gen.givers if g.first is not None]
    donors += extra
    donors.sort(key=lambda r: (r[0], r[2].endswith("x")))
    for r in donors:
        r[2] = r[2].rstrip("x")
    pledges = [[p[0], p[1], str(p[2]), str(p[3]), "CAP-BUILD"]
               for p in sorted(gen.pledges, key=lambda p: p[0])]
    return {"donors": _csv(DONOR_COLUMNS, donors), "gifts": _csv(GIFT_COLUMNS, gifts),
            "pledges": _csv(PLEDGE_COLUMNS, pledges),
            "campaigns": _csv(CAMPAIGN_COLUMNS, campaign_rows())}


def write_demo(folder: str | Path, inputs_only: bool = False) -> list[Path]:
    """Write the inputs, policy.toml and (unless inputs_only) every output under out/."""
    from donor_retention.analysis import analyze
    from donor_retention.html_report import to_html
    from donor_retention.loader import load_text
    from donor_retention.policy import default_policy
    from donor_retention.reports import (
        findings_csv,
        lybunt_csv,
        segments_csv,
        sybunt_csv,
        to_json,
        to_text,
        upgrades_csv,
    )

    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    texts = demo_inputs()
    out: dict[Path, str] = {root / FILES[k]: v for k, v in texts.items()}
    out[root / "policy.toml"] = POLICY_TOML
    if not inputs_only:
        pol = default_policy()
        an = analyze(load_text(texts, pol.as_of), pol)
        o = root / "out"
        o.mkdir(exist_ok=True)
        out.update({o / "findings.csv": findings_csv(an), o / "lybunt.csv": lybunt_csv(an),
                    o / "sybunt.csv": sybunt_csv(an), o / "upgrades.csv": upgrades_csv(an),
                    o / "segments.csv": segments_csv(an), o / "report.txt": to_text(an),
                    o / "report.json": to_json(an), o / "report.html": to_html(an)})
    for p, text in out.items():
        p.write_text(text, encoding="utf-8", newline="\n")
    return sorted(out)
