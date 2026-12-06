"""Self-contained HTML report: inline SVG charts, tabs, light and dark, no external assets."""

from __future__ import annotations

from fractions import Fraction
from html import escape
from typing import Any

from donor_retention import __version__
from donor_retention._style import CSS as BASE_CSS
from donor_retention.analysis import (
    ACTIONS,
    CATEGORIES,
    CATEGORY_NAMES,
    MOVES,
    SEGMENT_RULES,
    SEGMENTS,
    STATUSES,
    Analysis,
)
from donor_retention.dates import fy_label
from donor_retention.model import GIFT_TYPES
from donor_retention.reports import CAVEAT, NOTE, story_lines
from donor_retention.rules import GIFT_PRECEDENCE, RULES
from donor_retention.stats import money, pct, show

TABS = (("overview", "Overview"), ("retention", "Retention"), ("waterfall", "Gains and losses"),
        ("cohorts", "Cohorts"), ("lists", "Lapsed and asks"), ("segments", "Segments"),
        ("monthly", "Monthly giving"), ("gifts", "Gifts"), ("quality", "Data quality"),
        ("method", "Method"))
ACTION_CLASS = {"personal ask": 0, "upgrade": 2, "renew": 1}
STATUS_CLASS = {"active": 2, "lagging": 3, "stopped": 4}
SEGMENT_CLASS = {"champions": 2, "loyal": 2, "recent one-gift": 1, "promising": 1,
                 "at risk": 3, "slipping": 3, "lapsed loyal": 4, "lapsed": 5}
LIST_SHOWN = 50
ASKS_SHOWN = 150

EXTRA_CSS = """
.callout{border-left:4px solid var(--accent);padding:8px 14px;margin:0 0 10px;font-size:14px}
.illus{border:1px dashed var(--warn);border-radius:14px;padding:8px 14px;margin:0 0 12px;
font-size:13px}
.tiles{grid-template-columns:repeat(4,minmax(0,1fr))}
@media (max-width:640px){.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}
@media (max-width:860px){.two{grid-template-columns:minmax(0,1fr)}nav{border-radius:22px}}
.act{display:inline-block;padding:1px 9px;border-radius:999px;font-size:11px;font-weight:600;
color:#fff;white-space:nowrap}
.act.a4{background:var(--bad)}.act.a3{background:var(--warn);color:#2b1d16}
.act.a1{background:var(--blue)}.act.a5{background:var(--muted)}.act.a2{background:var(--ok)}
.act.a0{background:var(--accent)}
td.notes{font-size:12px;color:var(--muted);min-width:300px;text-align:left;white-space:normal}
td:first-child{white-space:nowrap}
h3{font-size:14px;margin:0 0 6px}
td.h0{background:transparent}
td.h1{background:color-mix(in srgb,var(--blue) 10%,transparent)}
td.h2{background:color-mix(in srgb,var(--blue) 20%,transparent)}
td.h3{background:color-mix(in srgb,var(--blue) 32%,transparent)}
td.h4{background:color-mix(in srgb,var(--blue) 46%,transparent)}
td.h5{background:color-mix(in srgb,var(--blue) 62%,transparent)}
.gain{fill:var(--ok)}.loss{fill:var(--bad)}.total{fill:var(--blue)}
"""

JS = """
(function(){
var p=new URLSearchParams(location.search),t=p.get('theme');
if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}
var tabs=%TABS%;
function show(id){if(tabs.indexOf(id)<0)id='overview';
tabs.forEach(function(x){var s=document.getElementById(x);if(s)s.hidden=(x!==id);
var a=document.querySelector('nav a[href="#'+x+'"]');if(a){a.classList.toggle('on',x===id);
if(x===id)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');}});}
window.addEventListener('hashchange',function(){show(location.hash.slice(1));});
show(location.hash.slice(1));window.scrollTo(0,0);
setTimeout(function(){window.scrollTo(0,0);},0);
document.getElementById('theme').addEventListener('click',function(){
var r=document.documentElement,d=r.getAttribute('data-theme');
var dark=d?d==='dark':matchMedia('(prefers-color-scheme: dark)').matches;
r.setAttribute('data-theme',dark?'light':'dark');});
function rows(sel,table){document.querySelectorAll(sel+' button').forEach(function(b){
b.addEventListener('click',function(){var k=b.getAttribute('data-k');
document.querySelectorAll(sel+' button').forEach(function(x){x.classList.toggle('on',x===b);
x.setAttribute('aria-pressed',x===b?'true':'false');});
document.querySelectorAll(table+' tbody tr').forEach(function(tr){
tr.hidden=!(k==='all'||tr.getAttribute('data-g').split(' ').indexOf(k)>=0);});});});}
rows('#afilter','#asktable');
rows('#rfilter','#findingtable');
})();
""".replace("%TABS%", "[" + ",".join(f"'{k}'" for k, _ in TABS) + "]")


def _e(v: object) -> str:
    return escape(str(v), quote=True)


def _g(v: float) -> str:
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:g}"


def _p(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".") + "%"


def _d(v: float) -> str:
    """Dollars for chart labels: $1.2M, $35k or $950."""
    a = abs(v)
    sign = "-" if v < 0 else ""
    if a >= 1_000_000:
        return f"{sign}${a / 1_000_000:.2f}M"
    if a >= 10_000:
        return f"{sign}${a / 1000:.0f}k"
    if a >= 1000:
        return f"{sign}${a / 1000:.1f}k"
    return f"{sign}${a:.0f}"


def _tile(k: str, v: str, hi: bool = False) -> str:
    return (f'<div class="tile{" hi" if hi else ""}"><div class="k">{_e(k)}</div>'
            f'<div class="v">{_e(v)}</div></div>')


def _table(headers: list[str], rows: list[list[Any]], left: int = 1,
           keys: list[str] | None = None, table_id: str = "", raw: set[int] | None = None,
           notes: int | None = None, shade: list[list[int | None]] | None = None) -> str:
    """A table in its own horizontal scroller. Cells in columns listed in raw are already
    HTML; the notes column wraps; shade gives a heat class per cell."""
    def cls(k: int, i: int) -> str:
        c = "notes" if i == notes else "" if i < left else "n"
        h = shade[k][i] if shade and i < len(shade[k]) else None
        return f"{c} h{h}".strip() if h is not None else c

    head = "".join(f'<th class="{"" if i < left or i == notes else "n"}">{_e(h)}</th>'
                   for i, h in enumerate(headers))
    body = []
    for k, r in enumerate(rows):
        cells = "".join(f'<td class="{cls(k, i)}">{c if raw and i in raw else _e(c)}</td>'
                        for i, c in enumerate(r))
        attr = f' data-g="{_e(keys[k])}"' if keys else ""
        body.append(f"<tr{attr}>{cells}</tr>")
    tid = f' id="{table_id}"' if table_id else ""
    return (f'<div class="scroll"><table{tid}><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def _svg(w: int, h: int, aria: str, body: str) -> str:
    return (f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="{_e(aria)}" '
            f'xmlns="http://www.w3.org/2000/svg">{body}</svg>')


def _scrolled(w: int, svg: str) -> str:
    """A chart in its own horizontal scroller, so a phone scrolls it instead of shrinking its
    text below legibility."""
    return f'<div class="scroll"><div style="min-width:{w * 4 // 5}px">{svg}</div></div>'


def _none() -> str:
    return '<p class="note">Nothing to show.</p>'


def _legend(items: list[tuple[int, str]]) -> str:
    return '<div class="legend">' + "".join(
        f'<span><span class="sw b{c}"></span>{_e(n)}</span>' for c, n in items) + "</div>"


def hbar(items: list[tuple[str, float, int]], aria: str, left: int = 170, fmt_v: Any = None,
         w: int = 560) -> str:
    """Horizontal bars from zero, each (label, value, color class), every bar labeled."""
    if not items or max(abs(v) for _, v, _ in items) == 0:
        return _none()
    show_v = fmt_v or _g
    right, row = 90, 24
    top = max(abs(v) for _, v, _ in items) * 1.05
    sc = (w - left - right) / top
    p = []
    for i, (label, v, c) in enumerate(items):
        y = 4 + row * i
        bw = abs(v) * sc
        p.append(f'<text class="muted" x="{left - 8}" y="{y + 15}" text-anchor="end">'
                 f'{_e(label)}</text><rect class="bar b{c}" x="{left}" y="{y + 3}" '
                 f'width="{max(bw, 1.5):.1f}" height="{row - 8}" rx="4"><title>{_e(label)}: '
                 f'{_e(show_v(v))}</title></rect><text x="{left + bw + 6:.1f}" y="{y + 15}">'
                 f'{_e(show_v(v))}</text>')
    return _scrolled(w, _svg(w, 8 + row * len(items), aria, "".join(p)))


def grouped(groups: list[tuple[str, list[tuple[str, float | None, int]]]], aria: str,
            fmt_v: Any = None, w: int = 620) -> str:
    """Vertical bars in groups, one group per label. Each bar is (short series label, value,
    color class) and carries its value above and its series label below, so color is never
    the only signal. A None value leaves a gap marked n/a."""
    vals = [v for _, bars in groups for _, v, _ in bars if v is not None]
    if not groups or not vals or max(vals) <= 0:
        return _none()
    show_v = fmt_v or _g
    h, left, bottom, pad = 240, 10, 44, 20
    plot = h - bottom - pad
    top = max(vals) * 1.12
    gw = (w - left - 8) / len(groups)
    p = [f'<line class="axis" x1="{left}" x2="{w - 8}" y1="{pad + plot}" y2="{pad + plot}"/>']
    for i, (label, bars) in enumerate(groups):
        x0 = left + i * gw
        bw = (gw - 16) / max(1, len(bars))
        for j, (series, v, c) in enumerate(bars):
            x = x0 + 8 + j * bw
            cx = x + bw / 2
            p.append(f'<text class="muted" x="{cx:.1f}" y="{pad + plot + 13}" '
                     f'text-anchor="middle" style="font-size:10px">{_e(series)}</text>')
            if v is None:
                p.append(f'<text class="muted" x="{cx:.1f}" y="{pad + plot - 4}" '
                         f'text-anchor="middle" style="font-size:10px">n/a</text>')
                continue
            bh = plot * max(v, 0) / top
            p.append(f'<rect class="bar b{c}" x="{x + 2:.1f}" y="{pad + plot - bh:.1f}" '
                     f'width="{max(bw - 4, 1):.1f}" height="{bh:.1f}" rx="3"><title>{_e(label)}'
                     f' {_e(series)}: {_e(show_v(v))}</title></rect><text x="{cx:.1f}" '
                     f'y="{pad + plot - bh - 4:.1f}" text-anchor="middle" '
                     f'style="font-size:11px">{_e(show_v(v))}</text>')
        p.append(f'<text x="{x0 + gw / 2:.1f}" y="{h - 8}" text-anchor="middle">'
                 f'{_e(label)}</text>')
    return _scrolled(w, _svg(w, h, aria, "".join(p)))


def waterfall(start: tuple[str, float], steps: list[tuple[str, float]], end: tuple[str, float],
              aria: str, fmt_v: Any = None, w: int = 660) -> str:
    """A gains and losses waterfall: a starting total, floating steps up (gains, green, with a
    plus sign) and down (losses, red, with a minus sign), and the ending total."""
    show_v = fmt_v or _g
    run = start[1]
    levels = [run]
    for _, d in steps:
        run += d
        levels.append(run)
    top = max(levels + [end[1], start[1]]) * 1.12
    if top <= 0:
        return _none()
    h, left, bottom, pad = 250, 10, 40, 20
    plot = h - bottom - pad
    n = len(steps) + 2
    step = (w - left - 8) / n

    def y(v: float) -> float:
        return pad + plot - plot * max(v, 0) / top

    p = [f'<line class="axis" x1="{left}" x2="{w - 8}" y1="{pad + plot}" y2="{pad + plot}"/>']
    bars = [(start[0], 0.0, start[1], "total", show_v(start[1]))]
    run = start[1]
    for label, d in steps:
        a, b = run, run + d
        sign = "+" if d >= 0 else "-"
        bars.append((label, min(a, b), max(a, b), "gain" if d >= 0 else "loss",
                     f"{sign}{show_v(abs(d))}"))
        run = b
    bars.append((end[0], 0.0, end[1], "total", show_v(end[1])))
    for i, (label, lo, hi, cls, text) in enumerate(bars):
        x = left + i * step
        top_y, bot_y = y(hi), y(lo)
        p.append(f'<rect class="{cls}" x="{x + 6:.1f}" y="{top_y:.1f}" '
                 f'width="{step - 12:.1f}" height="{max(bot_y - top_y, 1):.1f}" rx="3">'
                 f'<title>{_e(label)}: {_e(text)}</title></rect><text x="{x + step / 2:.1f}" '
                 f'y="{top_y - 5:.1f}" text-anchor="middle" style="font-size:11px">'
                 f'{_e(text)}</text><text class="muted" x="{x + step / 2:.1f}" y="{h - 22}" '
                 f'text-anchor="middle" style="font-size:11px">{_e(label)}</text>')
        if 0 < i < len(bars) - 1:
            kind = "gain" if cls == "gain" else "loss"
            p.append(f'<text class="muted" x="{x + step / 2:.1f}" y="{h - 8}" '
                     f'text-anchor="middle" style="font-size:10px">{kind}</text>')
    return _scrolled(w, _svg(w, h, aria, "".join(p)))


def _badge(text: str, cls: int) -> str:
    return f'<span class="act a{cls}">{_e(text)}</span>'


def _f(x: Fraction | int) -> float:
    x = Fraction(x)
    return x.numerator / x.denominator


def _pc(f: Fraction | None) -> str:
    return "n/a" if f is None else f"{show(f * 100, 1)}%"


def _heat(f: Fraction) -> int:
    return min(5, int(f * 100) // 15 + (1 if f > 0 else 0))


def to_html(an: Analysis) -> str:
    t, pol = an.totals, an.policy
    h = an.headline
    cur = an.year(h.cur) if h else (an.years[-1] if an.years else None)
    tiles = [_tile(f"Donors {fy_label(cur.fy)}", f"{cur.donors:,}"),
             _tile(f"Dollars {fy_label(cur.fy)}", money(cur.dollars))] if cur else []
    if h:
        tiles += [_tile("Donor retention", _pc(h.donor_rate), True),
                  _tile("Dollar retention", _pc(h.dollar_rate)),
                  _tile("First-year retention", _pc(h.cat_rate("new")), True),
                  _tile("Repeat retention", _pc(h.cat_rate("repeat")))]
    tiles += [_tile("LYBUNT donors", f"{t['lybunt']:,}", True),
              _tile("Data-quality findings", f"{t['findings']:,}")]
    stories = "".join(f'<p class="callout">{_e(x)}</p>' for x in story_lines(an)) or (
        '<p class="note">Nothing stands out.</p>')
    caveat = f'<p class="illus"><b>Renew relationships, not lists.</b> {_e(CAVEAT)}</p>'
    fys = [fy_label(y.fy) for y in an.years]
    short = (("new", "new", 0), ("repeat", "repeat", 1), ("react", "reactivated", 3),
             ("earlier", "returning", 5))
    donor_cols = grouped([(fy_label(y.fy), [(s, y.cats[c], i) for s, c, i in short
                                            if y.cats[c] or c != "returning"])
                          for y in an.years], "Donors each fiscal year by category")
    dollar_cols = grouped([(fy_label(y.fy), [("all", _f(y.dollars) / 100, 1)])
                           for y in an.years], "Dollars given each fiscal year", _d, 560)
    rate_cols = grouped([(f"{fy_label(p.cur)}", [("donor", _f(p.donor_rate) * 100, 1),
                                                  ("dollar", _f(p.dollar_rate) * 100, 2),
                                                  ("gift", _f(p.gift_rate) * 100, 5)])
                         for p in an.pairs], "Donor, dollar and gift retention into each "
                        "fiscal year, percent", _p)
    cat_cols = grouped([(fy_label(p.cur), [(s, _f(p.cat_rate(c) or 0) * 100, k)
                                           for s, c, k in (("1st yr", "new", 0),
                                                           ("repeat", "repeat", 1),
                                                           ("react", "reactivated", 3),
                                                           ("earlier", "returning", 5))
                                           if p.by_cat[c][0]])
                        for p in an.pairs], "Retention by what the donor was the year before, "
                       "percent", _p)
    pair_rows = [[f"{fy_label(p.prev)} to {fy_label(p.cur)}" + (" (to date)" if p.partial
                                                                 else ""),
                  f"{p.prev_donors:,}", f"{p.retained:,}", _pc(p.donor_rate),
                  _pc(p.dollar_rate), _pc(p.gift_rate),
                  *(_pc(p.cat_rate(c)) + (f" of {p.by_cat[c][0]:,}" if p.by_cat[c][0] else "")
                    for c in CATEGORIES)] for p in an.pairs]
    if h:
        wf_d = waterfall((fy_label(h.prev), _f(h.prev_dollars) / 100),
                         [(m, _f(h.move_dollars[m]) / 100) for m in MOVES if m != "same"],
                         (fy_label(h.cur), _f(h.cur_dollars) / 100),
                         f"Dollars from {fy_label(h.prev)} to {fy_label(h.cur)}: gains and "
                         "losses", _d, 900)
        wf_n = waterfall((fy_label(h.prev), h.prev_donors),
                         [("new", h.moves["new"]), ("reactivated", h.moves["reactivated"]),
                          ("lapsed", -h.moves["lapsed"])], (fy_label(h.cur), h.cur_donors),
                         f"Donors from {fy_label(h.prev)} to {fy_label(h.cur)}: gains and "
                         "losses", w=480)
    else:
        wf_d = wf_n = _none()
    def signed(c: int) -> str:
        return ("+" if c > 0 else "") + money(c)

    head_rows = [[m, f"{h.moves[m]:,}", signed(h.move_dollars[m])] for m in MOVES] if h else []
    move_rows = [[f"{fy_label(p.prev)} to {fy_label(p.cur)}",
                  *(f"{p.moves[m]:,} ({signed(p.move_dollars[m])})" for m in MOVES),
                  signed(p.cur_dollars - p.prev_dollars)] for p in an.pairs]
    ys = an.fys
    coh_rows, coh_shade = [], []
    for c, n, gave in an.cohorts:
        cells = [f"{show(pct(k, n), 1)}%" for k in gave]
        coh_rows.append([fy_label(c), f"{n:,}", *cells, *([""] * (len(ys) - len(gave)))])
        coh_shade.append([None, None, *(_heat(Fraction(k, n)) for k in gave)])
    coh_table = _table(["First gift in", "Donors", *(f"year {i}" for i in range(len(ys)))],
                       coh_rows, 1, shade=coh_shade) if coh_rows else _none()
    next_cols = grouped([(fy_label(c), [(f"yr {k}", _f(Fraction(g[k], n)) * 100, k % 4)
                                        for k in range(1, len(g))])
                         for c, n, g in an.cohorts if len(g) > 1],
                        "Share of each first-gift cohort giving in each later year, percent",
                        _p)
    avg_rows = []
    for k in range(1, len(ys)):
        have = [(n, g[k]) for _, n, g in an.cohorts if len(g) > k]
        size = sum(n for n, _ in have)
        avg_rows.append([f"year {k}", f"{len(have)}", f"{size:,}",
                         f"{show(pct(sum(x for _, x in have), size), 1)}%"])
    ly_rows = [[i, r["unit"], money(r["last_fy_cents"]), r["last_gift"],
                money(r["last_gift_cents"]), money(r["largest_cents"]),
                money(r["lifetime_cents"]), r["years"]]
               for i, r in enumerate(an.lybunt[:LIST_SHOWN], start=1)]
    sy_rows = [[i, r["unit"], fy_label(r["last_fy"]), money(r["last_fy_cents"]),
                r["last_gift"], money(r["lifetime_cents"]), r["years"]]
               for i, r in enumerate(an.sybunt[:LIST_SHOWN], start=1)]
    up = t["upgrades"]
    afilt = '<button class="on" aria-pressed="true" data-k="all">all</button>' + "".join(
        f'<button aria-pressed="false" data-k="{a.replace(" ", "-")}">{a} ({up[a]:,})'
        f'</button>' for a in ACTIONS if up[a])
    shown = an.upgrades[:ASKS_SHOWN]
    ask_rows = [[i, r["unit"], _badge(r["action"], ACTION_CLASS[r["action"]]),
                 "-" if r["ask_cents"] is None else money(r["ask_cents"]),
                 money(r["last_gift_cents"]), money(r["largest_cents"]),
                 "yes" if r["lybunt"] else "no", r["reason"]]
                for i, r in enumerate(shown, start=1)]
    ask_table = _table(["#", "Donor", "Action", "Ask", "Last gift", "Largest", "LYBUNT",
                        "Why"], ask_rows, 2, [r["action"].replace(" ", "-") for r in shown],
                       "asktable", raw={2}, notes=7)
    seg_bars = hbar([(s, t["segments"][s], SEGMENT_CLASS[s]) for s in SEGMENTS],
                    "Donors in each RFM segment", 130)
    seg_cents = {s: sum(r["cents"] for r in an.rfm if r["segment"] == s) for s in SEGMENTS}
    seg_rows = [[s, SEGMENT_RULES[s], f"{t['segments'][s]:,}", money(seg_cents[s])]
                for s in SEGMENTS]
    bins = [["R: months since the last gift", "more than " + str(pol.recency_max[0]),
             *(f"{m} or fewer" for m in pol.recency_max)],
            ["F: gifts in the window", f"fewer than {pol.frequency_min[0]}",
             *(f"{m}+" for m in pol.frequency_min)],
            ["M: dollars in the window", f"under {money(pol.monetary_min[0])}",
             *(f"{money(m)}+" for m in pol.monetary_min)]]
    ms = t["monthly"]
    m_tiles = "".join(_tile(s, f"{ms[s]:,}", s == "stopped") for s in STATUSES)
    m_last = an.monthly_years[-1] if an.monthly_years else None
    if m_last and m_last["donors"]:
        m_tiles += _tile(f"Churn {fy_label(m_last['fy'])}", _pc(m_last["churn"]))
    m_cols = grouped([(fy_label(r["fy"]), [("giving", r["donors"], 1),
                                           ("started", r["starters"], 2),
                                           ("stopped", r["stopped"], 4)])
                      for r in an.monthly_years], "Monthly donors giving, starting and "
                     "stopping each fiscal year")
    m_rows = [[fy_label(r["fy"]), f"{r['donors']:,}", f"{r['starters']:,}",
               f"{r['stopped']:,}", _pc(r["churn"]) if r["donors"] else "n/a",
               f"{r['missed']:,}", money(r["dollars"])] for r in an.monthly_years]
    year_rows = [[fy_label(y.fy) + (" (to date)" if y.partial else ""), f"{y.donors:,}",
                  money(y.dollars), f"{y.gifts:,}", money(y.average), money(y.median),
                  show(y.frequency, 2), money(y.per_donor), f"{y.major_gifts:,}",
                  money(y.major_dollars)] for y in an.years]
    side_rows = [[fy_label(y.fy), f"{y.inkind[0]:,}", money(y.inkind[1]), f"{y.soft[0]:,}",
                  money(y.soft[1]), f"{y.refunds[0]:,}", money(y.refunds[1])]
                 for y in an.years]
    camp_bars = hbar([(r["key"], _f(r["dollars"]) / 100, 3 if r["kind"] == "unknown" else 1)
                      for r in an.campaigns[:14]], "Dollars by campaign, largest 14", 130, _d)
    camp_rows = [[r["key"], r["kind"], f"{r['donors']:,}", f"{r['gifts']:,}",
                  money(r["dollars"])] for r in an.campaigns]
    fund_rows = [[r["key"], f"{r['donors']:,}", f"{r['gifts']:,}", money(r["dollars"])]
                 for r in an.funds]
    pl = an.pledges
    pledge_rows = [["Pledges", f"{pl['count']:,}"], ["Pledged", money(pl["pledged"])],
                   ["Paid so far", money(pl["paid"])], ["Still open", money(pl["open"])],
                   ["Fully paid", f"{pl['fully_paid']:,}"]]
    br = t["by_rule"]
    rule_bars = hbar([(f"{r.id} {r.title}", br[r.id], 1 if r.keeps else 4)
                      for r in RULES.values()], "Data-quality findings by rule", 330,
                     w=1000) + _legend([(1, "row kept, check it"), (4, "row left out")])
    rfilt = '<button class="on" aria-pressed="true" data-k="all">all</button>' + "".join(
        f'<button aria-pressed="false" data-k="{r}">{r} ({br[r]})</button>'
        for r in RULES if br[r])
    f_rows = [[f.rule, f.donor, f.ref, f.date or "-", f.text] for f in an.findings]
    rule_rows = [[r.id, r.scope, r.title, r.definition, r.effect, br[r.id]]
                 for r in RULES.values()]
    type_rows = [[k, v, "yes" if k in ("one-time", "recurring", "pledge-payment") else
                  "nets against its gift" if k == "refund" else "no, shown separately"]
                 for k, v in GIFT_TYPES.items()]
    set_rows = [["policy.as_of", t["as_of"]], ["fiscal.start_month", pol.start_month],
                ["lapse.sybunt_years", pol.sybunt_years],
                ["donors.merge_households", str(pol.merge_households).lower()],
                ["donors.major_gift_cents", f"{pol.major_gift_cents} "
                 f"({money(pol.major_gift_cents)})"],
                ["recurring.stopped_after_missed", pol.stopped_after_missed],
                ["asks.ladder_cents", ", ".join(money(x) for x in pol.ladder)],
                ["asks.cap_pct", f"{pol.cap_pct}%"],
                ["rfm.window_years", pol.window_years],
                ["rfm.recency_max_months", ", ".join(map(str, pol.recency_max))],
                ["rfm.frequency_min", ", ".join(map(str, pol.frequency_min))],
                ["rfm.monetary_min_cents", ", ".join(money(x) for x in pol.monetary_min)]]
    none = '<p class="note">None.</p>'
    nav = "".join(f'<a href="#{k}">{v}</a>' for k, v in TABS)
    unit_word = "households and donors" if pol.merge_households else "donors"
    head = ('<header><div><h1>donor-retention report</h1><div class="sub">Synthetic '
            f'nonprofit, {_e(pol.name)}, {_e(" to ".join(fys[:1] + fys[1:][-1:]))} '
            f'as of {_e(t["as_of"])}, donor-retention {__version__}</div></div>'
            f'<nav aria-label="Report sections">{nav}<button id="theme" type="button" '
            'aria-label="Switch light or dark theme">Theme</button></nav></header>')
    hp = f"{fy_label(h.prev)} to {fy_label(h.cur)}" if h else ""
    sections = f"""
<section id="overview"><div class="panel"><h2>Overview</h2><div class="tiles">{"".join(tiles)}
</div><p class="note">Retention tiles compare {_e(hp or "the last two fiscal years")}.</p></div>
<div class="panel"><h2>What stands out</h2>{stories}{caveat}</div>
<div class="two"><div class="panel"><h2>Donors each year</h2><p class="note">Counted {unit_word}
by what they were the year before: new (first gift ever), repeat (gave the year before),
reactivated (gave in an earlier year) and, in the first year of data, earlier donors whose
previous year is not in the data.</p>{donor_cols}</div><div class="panel"><h2>Dollars each
year</h2><p class="note">One-time, monthly and pledge-payment gifts, net of refunds. In-kind
gifts and soft credits are left out.</p>{dollar_cols}</div></div></section>
<section id="retention" hidden><div class="two"><div class="panel"><h2>Donor, dollar and gift
retention</h2>
<p class="note">Donor retention: share of last year's donors who gave again. Dollar
retention: what those returning donors gave this year, as a share of what all of last
year's donors gave. Gift retention: the same for the number of gifts.</p>{rate_cols}</div>
<div class="panel"><h2>First-year and repeat donors</h2><p class="note">Retention split by
what the donor was in the earlier year. First-year donors renew far less often than donors
with a history, as is typical; that first renewal is where most donors are lost.</p>
{cat_cols}</div></div><div class="panel"><h2>Every year</h2>{_table(["Years", "Donors", "Retained",
"Donor", "Dollar", "Gift", *(CATEGORY_NAMES[c] for c in CATEGORIES)], pair_rows, 1)}</div>
</section>
<section id="waterfall" hidden><div class="panel"><h2>Gains and losses in dollars, {_e(hp)}
</h2><p class="note">Start from last year's total. New and reactivated donors add what they
gave; upgraded donors add the increase; downgraded donors subtract the decrease; lapsed donors
subtract what they gave last year. The result is this year's total. Gains are green with a
plus sign, losses red with a minus sign.</p>{wf_d}</div><div class="two"><div class="panel">
<h2>Gains and losses in donors</h2><p class="note">Last year's donors, plus new and
reactivated donors, minus lapsed donors, is this year's donors.</p>{wf_n}</div>
<div class="panel"><h2>The moves, {_e(hp)}</h2><p class="note">Upgraded, same and downgraded
donors gave in both years; their dollars are the change.</p>{_table(["Move", "Donors",
"Dollars"], head_rows, 1) if head_rows else none}</div></div><div class="panel"><h2>Every
year</h2><p class="note">Donors in each move, with the dollars in brackets.</p>
{_table(["Years", *MOVES, "Net dollars"], move_rows, 1)}</div></section>
<section id="cohorts" hidden><div class="panel"><h2>Cohort retention</h2><p class="note">
Each row is the donors whose first gift ever fell in that fiscal year; year 1 is the next
fiscal year, and so on. A cell is the share of the cohort who gave in that year, whether or
not they gave in between. Darker cells are higher shares; every cell carries its number.</p>
{coh_table}</div><div class="two"><div class="panel"><h2>Each cohort, year by year</h2>
{next_cols}</div><div class="panel"><h2>All cohorts together</h2><p class="note">For each
number of years since the first gift, the share of every cohort old enough to have that
year, weighted by cohort size.</p>{_table(["Since first gift", "Cohorts", "Donors",
"Giving"], avg_rows, 1) if avg_rows else none}</div></div></section>
<section id="lists" hidden><div class="panel"><h2>LYBUNT: gave last year, not yet this year
</h2><p class="note">{t['lybunt']:,} {unit_word} gave in {fy_label(an.fys[-1] - 1)} and not in
{t['current_fy']}, {money(t['lybunt_cents'])} last year. Showing the first
{min(LIST_SHOWN, t['lybunt'])} by last year's giving; lybunt.csv has every row.</p>{caveat}
{_table(["#", "Donor", "Last year", "Last gift on", "Last gift", "Largest", "Lifetime",
"Years"], ly_rows, 2) if ly_rows else none}</div><div class="panel"><h2>SYBUNT: gave some year,
not since</h2><p class="note">{t['sybunt']:,} {unit_word} gave in one of the
{pol.sybunt_years} fiscal years before last year, but not last year or this year. Most recent
first; sybunt.csv has every row.</p>{_table(["#", "Donor", "Last gave in", "That year",
"Last gift on", "Lifetime", "Years"], sy_rows, 2) if sy_rows else none}</div>
<div class="panel"><h2>Suggested asks</h2><p class="note">For {unit_word} whose last gift
was last year or this year. The rule: the next rung of the ask ladder above the last gift,
unless that is more than {pol.cap_pct}% of their largest gift; then ask them to renew at
their last gift. A donor whose largest gift is {money(pol.major_gift_cents)} or more gets a
personal conversation instead of a ladder ask. {t['monthly_skipped_asks']:,} monthly donors
are left out: ask them for a monthly increase instead. Showing {len(shown)} of
{len(an.upgrades):,}; upgrades.csv has every row.</p><div class="filters" id="afilter">
{afilt}</div>{ask_table}</div></section>
<section id="segments" hidden><div class="two"><div class="panel"><h2>RFM segments</h2>
<p class="note">Recency, frequency and monetary scores from 1 to 5, from gifts in the last
{pol.window_years} fiscal years. Segments use R and F; M orders donors within a segment.
</p>{seg_bars}</div><div class="panel"><h2>How the segments are made</h2>{_table(["Segment",
"Rule", "Donors", "Dollars in window"], seg_rows, 2)}</div></div><div class="panel"><h2>Score
bins</h2>{_table(["Score", "1", "2", "3", "4", "5"], bins, 1)}</div></section>
<section id="monthly" hidden><div class="panel"><h2>Monthly giving</h2><div class="tiles">
{m_tiles}</div><p class="note">Status as of {t['as_of']}: active if the latest monthly gift
was this month or last, lagging if one or more months have been missed since, stopped after
{pol.stopped_after_missed} or more missed months. Monthly donors are counted per donor record.
</p></div><div class="two"><div class="panel"><h2>Each year</h2>{m_cols}</div>
<div class="panel"><h2>Churn</h2><p class="note">Churn: monthly donors who made their last
payment that year and have stopped, out of monthly donors who gave that year. Missed: calendar
months skipped between two monthly gifts.</p>{_table(["Year", "Giving", "Started", "Stopped",
"Churn", "Missed", "Dollars"], m_rows, 1)}<p class="note">In the first year of data, monthly
donors who started earlier count as starting that year.</p></div></div></section>
<section id="gifts" hidden><div class="panel"><h2>Gift size and frequency</h2>
{_table(["Year", "Donors", "Dollars", "Gifts", "Average", "Median", "Gifts per donor",
"Per donor", "Major gifts", "Major dollars"], year_rows, 1)}</div>
<div class="two"><div class="panel"><h2>Campaigns</h2>{camp_bars}{_table(["Campaign", "Kind",
"Donors", "Gifts", "Dollars"], camp_rows, 2)}</div><div class="panel"><h2>Shown separately</h2>
<p class="note">In-kind gifts and soft credits do not count toward donors or retention
dollars. Refunds net against the gift they return, in that gift's fiscal year; the refund
columns list them by the year they were made.</p>{_table(["Year", "In-kind", "In-kind $",
"Soft credits", "Soft credit $", "Refunds", "Refunded $"], side_rows, 1)}<h3>Funds</h3>
{_table(["Fund", "Donors", "Gifts", "Dollars"], fund_rows, 1)}<h3>Pledges</h3>
{_table(["", "Value"], pledge_rows, 1)}</div></div></section>
<section id="quality" hidden><div class="panel"><h2>Data quality</h2><p class="note">Rules
DR001 to DR012 look for records to fix before the numbers can be trusted. Each says what
happened to the row. {t['problems']} rows could not be read at all (see validate).</p>
{rule_bars}</div><div class="panel"><h2>Every finding</h2><div class="filters" id="rfilter">
{rfilt}</div>{_table(["Rule", "Donor", "Ref", "Date", "Detail"], f_rows, 4,
[f.rule for f in an.findings], "findingtable", notes=4)}</div></section>
<section id="method" hidden><div class="panel"><h2>Method</h2>
<p class="illus"><b>Modeled on common fundraising-effectiveness metrics.</b> Not financial,
tax or legal advice and not a CRM. It reads gift exports that already exist and says who to
thank and renew first, with reasons.</p><p class="note">A donor counts in a fiscal year when
their one-time, monthly and pledge-payment gifts that year, net of refunds, are above zero.
Each fiscal year is named by the calendar year it ends in. Gift rules apply in this order,
one finding per row: {", ".join(GIFT_PRECEDENCE)}; DR012 gives one finding per donor.</p>
{_table(["Type", "Meaning", "Counts toward retention"], type_rows, 3)}
{_table(["Rule", "Scope", "Title", "Definition", "Effect", "Count"], rule_rows, 5, notes=3)}
</div><div class="panel"><h2>Settings in this run</h2><p class="note">Illustrative examples
set in policy.toml; set them with your own development staff.</p>
{_table(["Setting", "Value"], set_rows, 1)}</div></section>"""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>donor-retention report</title><style>{BASE_CSS}{EXTRA_CSS}</style>"
            f'</head><body><div class="wrap">{head}{sections}<footer>{_e(NOTE)}</footer></div>'
            f"<script>{JS}</script></body></html>\n")
