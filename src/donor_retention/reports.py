"""Text, JSON and CSV output, and the plain-language story lines shared with the HTML."""

from __future__ import annotations

import csv
import io
import json
from typing import Any

from donor_retention import __version__
from donor_retention.analysis import ACTIONS, CATEGORIES, CATEGORY_NAMES, MOVES, SEGMENTS, Analysis
from donor_retention.dates import fy_label
from donor_retention.rules import RULES
from donor_retention.stats import money, show

NOTE = ("All data is synthetic. Modeled on common fundraising-effectiveness metrics; not "
        "financial, tax or legal advice, and not a CRM.")
CAVEAT = ("A lapsed donor is a relationship to renew, not a failure to chase. Thank before "
          "asking, and treat every suggested ask as a starting point for a person who knows "
          "the donor, not an instruction.")
FINDING_COLUMNS = ("rule", "scope", "donor_id", "ref", "date", "detail")
LYBUNT_COLUMNS = ("rank", "donor", "last_fy_cents", "last_gift", "last_gift_cents",
                  "largest_cents", "lifetime_cents", "years_given")
SYBUNT_COLUMNS = ("rank", "donor", "last_fy", "last_fy_cents", "last_gift", "last_gift_cents",
                  "lifetime_cents", "years_given")
UPGRADE_COLUMNS = ("rank", "donor", "action", "ask_cents", "last_gift", "last_gift_cents",
                   "largest_cents", "gifts", "lybunt", "reason")
SEGMENT_COLUMNS = ("donor", "segment", "r", "f", "m", "months_since_last", "gifts",
                   "window_cents")


def _write(cols: tuple[str, ...], rows: list[list[Any]]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(cols)
    w.writerows(rows)
    return buf.getvalue()


def _n(n: int, word: str = "donor") -> str:
    return f"{n:,} {word}{'' if n == 1 else 's'}"


def story_lines(an: Analysis) -> list[str]:
    s, out = an.story, []
    y = s.get("year")
    if y:
        out.append(f"In {y['fy']}, {_n(y['donors'])} gave {y['dollars']} in {y['gifts']:,} "
                   f"gifts{' through ' + y['as_of'] if y['partial'] else ''}: an average "
                   f"gift of {y['average']} and a median gift of {y['median']}.")
    r = s.get("retention")
    if r:
        out.append(f"Of the {r['prev_donors']:,} donors who gave in {r['prev']}, "
                   f"{r['retained']:,} gave again in {r['cur']}: donor retention of "
                   f"{r['pct']}%. In {r['cur']} those donors gave {r['dollar_pct']}% of what "
                   f"all {r['prev']} donors gave in {r['prev']} (dollar retention), in "
                   f"{r['gift_pct']}% as many gifts (gift retention).")
    f = s.get("first_year")
    if f:
        if f["shape"] == "lower":
            out.append(f"First-year donors renewed at {f['new_pct']}% ({f['new_n']:,} "
                       f"donors), against {f['repeat_pct']}% for repeat donors "
                       f"({f['repeat_n']:,}): the first renewal is where most donors are "
                       "lost, so the second gift is worth the most attention.")
        elif f["shape"] == "close":
            out.append(f"First-year donors renewed at {f['new_pct']}%, close to the "
                       f"{f['repeat_pct']}% for repeat donors.")
        else:
            out.append(f"First-year donors renewed at {f['new_pct']}%, above the "
                       f"{f['repeat_pct']}% for repeat donors, which is unusual: check how "
                       "new donors are counted.")
    w = s.get("waterfall")
    if w and r:
        net = w["net_donors"]
        out.append(f"From {r['prev']} to {r['cur']}, {w['new']:,} new and "
                   f"{w['reactivated']:,} reactivated donors came in and {w['lapsed']:,} "
                   f"lapsed, a net change of {'+' if net > 0 else ''}{net:,} donors. Gains "
                   f"(new, reactivated and upgraded) came to {w['gains']} and losses "
                   f"(downgraded and lapsed) to {w['losses']}, so the gains "
                   f"{'covered' if w['covered'] else 'did not cover'} the losses.")
    ly = s.get("lybunt")
    if ly:
        out.append(f"{_n(ly['n'])} gave in {ly['last']} but not yet in {ly['cur']} "
                   f"(LYBUNT), {ly['cents']} last year; the top {ly['top_n']:,} by amount "
                   f"gave {ly['top_pct']}% of it.")
    sy = s.get("sybunt")
    if sy:
        out.append(f"Another {_n(sy['n'])} gave in an earlier year but not since (SYBUNT), "
                   f"{sy['cents']} in the last year each gave.")
    c = s.get("cohort")
    if c:
        out.append(f"Of the {c['size']:,} donors first acquired in {c['fy']}, "
                   f"{c['next_pct']}% gave again the next year and {c['last_pct']}% gave in "
                   f"{c['last']}.")
    m = s.get("monthly")
    if m:
        out.append(f"{_n(m['donors'], 'monthly donor')} gave in {m['fy']}; "
                   f"{m['stopped']:,} of them made their last payment that year and have "
                   f"stopped ({m['churn']}% churn), and {_n(m['missed'], 'monthly payment')} "
                   f"{'was' if m['missed'] == 1 else 'were'} missed along the way. "
                   f"{m['active']:,} monthly donors are active and {m['lagging']:,} have "
                   "missed a recent payment.")
    mj = s.get("major")
    if mj:
        out.append(f"{_n(mj['n'], 'gift')} of {mj['level']} or more made up {mj['pct']}% of "
                   f"{mj['fy']} dollars and {mj['gifts_pct']}% of its gifts.")
    x = s.get("excluded")
    if x:
        out.append(f"In-kind gifts ({x['inkind']} in {x['inkind_n']:,}) and soft credits "
                   f"({x['soft']} in {x['soft_n']:,}) in {x['fy']} are shown separately and "
                   "left out of donor counts and retention dollars.")
    q = s.get("quality")
    if q:
        verb = "s need" if q["n"] != 1 else " needs"
        out.append(f"{q['n']:,} data-quality finding{verb} a look; {q['left_out']:,} of them "
                   "left a row out of the numbers.")
    return out


def findings_csv(an: Analysis) -> str:
    return _write(FINDING_COLUMNS, [[f.rule, f.scope, f.donor, f.ref, f.date, f.text]
                                    for f in an.findings])


def lybunt_csv(an: Analysis) -> str:
    return _write(LYBUNT_COLUMNS, [[i, r["unit"], r["last_fy_cents"], r["last_gift"],
                                    r["last_gift_cents"], r["largest_cents"],
                                    r["lifetime_cents"], r["years"]]
                                   for i, r in enumerate(an.lybunt, start=1)])


def sybunt_csv(an: Analysis) -> str:
    return _write(SYBUNT_COLUMNS, [[i, r["unit"], fy_label(r["last_fy"]), r["last_fy_cents"],
                                    r["last_gift"], r["last_gift_cents"], r["lifetime_cents"],
                                    r["years"]] for i, r in enumerate(an.sybunt, start=1)])


def upgrades_csv(an: Analysis) -> str:
    return _write(UPGRADE_COLUMNS, [[i, r["unit"], r["action"],
                                     "" if r["ask_cents"] is None else r["ask_cents"],
                                     r["last_gift"], r["last_gift_cents"], r["largest_cents"],
                                     r["gifts"], "Y" if r["lybunt"] else "N", r["reason"]]
                                    for i, r in enumerate(an.upgrades, start=1)])


def segments_csv(an: Analysis) -> str:
    return _write(SEGMENT_COLUMNS, [[r["unit"], r["segment"], r["r"], r["f"], r["m"],
                                     r["months"], r["gifts"], r["cents"]] for r in an.rfm])


def problems_csv(problems: Any) -> str:
    return _write(("file", "line", "problem"), [[p.file, p.line, p.text] for p in problems])


def _pct(v: Any) -> str | None:
    return None if v is None else show(v * 100, 1)


def to_dict(an: Analysis) -> dict[str, Any]:
    return {
        "tool": "donor-retention", "version": __version__, "note": NOTE, "caveat": CAVEAT,
        "policy": an.policy.name, "as_of": an.totals["as_of"], "totals": an.totals,
        "story": an.story, "story_lines": story_lines(an),
        "rules": {r.id: {"scope": r.scope, "title": r.title, "definition": r.definition,
                         "effect": r.effect, "count": an.totals["by_rule"][r.id]}
                  for r in RULES.values()},
        "years": [{"fy": fy_label(y.fy), "partial": y.partial, "donors": y.donors,
                   "dollars_cents": y.dollars, "gifts": y.gifts,
                   "average_gift_cents": show(y.average, 0),
                   "median_gift_cents": show(y.median, 0),
                   "gifts_per_donor": show(y.frequency, 2),
                   "categories": y.cats, "category_cents": y.cat_dollars,
                   "major_gifts": y.major_gifts, "major_cents": y.major_dollars,
                   "soft_credits": {"count": y.soft[0], "cents": y.soft[1]},
                   "in_kind": {"count": y.inkind[0], "cents": y.inkind[1]},
                   "refunds": {"count": y.refunds[0], "cents": y.refunds[1]}}
                  for y in an.years],
        "retention": [{"from": fy_label(p.prev), "to": fy_label(p.cur), "partial": p.partial,
                       "donors": p.prev_donors, "retained": p.retained,
                       "donor_pct": _pct(p.donor_rate), "dollar_pct": _pct(p.dollar_rate),
                       "gift_pct": _pct(p.gift_rate),
                       "by_category": {c: {"donors": p.by_cat[c][0],
                                           "retained": p.by_cat[c][1],
                                           "pct": _pct(p.cat_rate(c))} for c in CATEGORIES},
                       "moves": p.moves, "move_cents": p.move_dollars} for p in an.pairs],
        "cohorts": [{"fy": fy_label(c), "donors": n, "giving": gave} for c, n, gave in
                    an.cohorts],
        "monthly": {"status": an.totals["monthly"],
                    "years": [{**r, "fy": fy_label(r["fy"]), "churn_pct": _pct(r["churn"])}
                              for r in an.monthly_years]},
        "campaigns": an.campaigns, "funds": an.funds, "pledges": an.pledges,
        "lybunt": an.lybunt, "sybunt": [{**r, "last_fy": fy_label(r["last_fy"])}
                                         for r in an.sybunt],
        "upgrades": an.upgrades, "segments": an.rfm,
        "findings": [{"rule": f.rule, "scope": f.scope, "donor": f.donor, "ref": f.ref,
                      "date": f.date, "detail": f.text} for f in an.findings],
        "problems": [{"file": p.file, "line": p.line, "problem": p.text}
                     for p in an.ds.problems],
    }


def _jsonable(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: _jsonable(x) for k, x in v.items()}
    if isinstance(v, list | tuple):
        return [_jsonable(x) for x in v]
    if hasattr(v, "numerator") and not isinstance(v, int):
        return show(v, 4)
    return v


def to_json(an: Analysis) -> str:
    return json.dumps(_jsonable(to_dict(an)), indent=1, sort_keys=False) + "\n"


def to_text(an: Analysis, top: int = 20) -> str:
    t, pol = an.totals, an.policy
    lines = [f"donor-retention {__version__}: {pol.name}", NOTE, "",
             f"Data: {', '.join(t['fiscal_years'])} (fiscal years start in month "
             f"{t['start_month']}), as of {t['as_of']}. {t['donor_records']:,} donor records, "
             f"{t['households']:,} households, {t['units']:,} "
             f"{'households and donors' if t['merge_households'] else 'donors'} with a "
             "counted gift.",
             f"Gift rows: {t['gift_rows']:,} ({t['counted_gifts']:,} counted cash gifts); "
             f"{t['problems']:,} input problems; {t['findings']:,} data-quality findings.",
             "", "What stands out:"]
    lines += [f"- {s}" for s in story_lines(an)]
    lines += ["", f"Caveat: {CAVEAT}", "", "Fiscal years (donors, dollars, gifts, average, "
              "median, gifts per donor):"]
    for y in an.years:
        lines.append(f"{fy_label(y.fy)}{' (to date)' if y.partial else ''}: {y.donors:,}, "
                     f"{money(y.dollars)}, {y.gifts:,}, {money(y.average)}, "
                     f"{money(y.median)}, {show(y.frequency, 2)}")
    lines += ["", "Retention (donors, dollars, gifts; first-year, repeat, reactivated):"]
    for p in an.pairs:
        cats = ", ".join(f"{CATEGORY_NAMES[c]} {_pct(p.cat_rate(c))}%" for c in CATEGORIES
                         if p.by_cat[c][0])
        lines.append(f"{fy_label(p.prev)} to {fy_label(p.cur)}: {_pct(p.donor_rate)}%, "
                     f"{_pct(p.dollar_rate)}%, {_pct(p.gift_rate)}%; {cats}")
    h = an.headline
    if h:
        lines += ["", f"Gains and losses, {fy_label(h.prev)} to {fy_label(h.cur)}:"]
        for m in MOVES:
            lines.append(f"{m:<12} {h.moves[m]:>6,} donors {money(h.move_dollars[m]):>14}")
    lines += ["", "Cohorts (first-gift year, donors, share giving each year after):"]
    for c, n, gave in an.cohorts:
        lines.append(f"{fy_label(c)} {n:,}: " + ", ".join(f"{show(k * 100 / n, 1)}%"
                                                          for k in gave))
    lines += ["", f"LYBUNT, first {top} of {len(an.lybunt):,}:"]
    for i, r in enumerate(an.lybunt[:top], start=1):
        lines.append(f"{i:>4}. {r['unit']} {money(r['last_fy_cents'])} last year, last gift "
                     f"{r['last_gift']}")
    lines += ["", "Suggested asks: " + ", ".join(f"{t['upgrades'][a]:,} {a}" for a in ACTIONS)
              + f"; {t['monthly_skipped_asks']:,} monthly donors left to a monthly increase.",
              "", "RFM segments: " + ", ".join(f"{t['segments'][s]:,} {s}" for s in SEGMENTS)
              + ".", "", "Data-quality rules:"]
    for r in RULES.values():
        lines.append(f"{r.id} {r.scope:<5} {t['by_rule'][r.id]:>3}  {r.title} ({r.effect})")
    return "\n".join(lines) + "\n"
