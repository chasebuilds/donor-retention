# donor-retention

[![ci](https://github.com/chasebuilds/donor-retention/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/donor-retention/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

Donor retention, lapsed donors and upgrade asks from a nonprofit gift history, modeled on
common fundraising-effectiveness metrics. It reads a donor list, gift rows, pledges and
campaigns plus a policy file, and works by fiscal year: donor, dollar and gift retention,
first-year against repeat retention, reactivated donors, a gains and losses waterfall, the
LYBUNT and SYBUNT lists, recurring donor churn, RFM segments, cohorts, average gift and gift
frequency, and a suggested ask for every recent donor with the rule behind it written out.
Refunds net against the gift they return; soft credits and in-kind gifts are shown but kept
out of donor counts. Twelve data-quality rules `DR001` to `DR012` find rows to fix before the
numbers can be trusted. Output is text, JSON, CSV (findings, LYBUNT, SYBUNT, asks, segments)
and a single-file HTML report with inline SVG charts, tabs, and light and dark themes.

**Who it's for:** development directors, annual fund and data staff at small and mid-sized
nonprofits who can export gifts from their donor database and want to know who stopped
giving, who to thank and ask next, and where the data needs fixing.

**All data in this repository is synthetic.** The demo comes from a seeded generator in the
repo and describes no real donor, nonprofit or platform. Donors are `D` plus five digits
(`D00123`), households `H` plus five digits, gifts `G` plus seven digits, and regions and
channels are generic labels. There are no names, addresses, emails, employers or payment
details anywhere.

**What it is not.** It is not financial, tax or legal advice, not a CRM, and not a gift
acknowledgment or receipting tool. Every number in `policy.toml` is an illustrative example
for a made-up organization.

![Overview, light theme](docs/overview-light.png)

![Gains and losses, dark theme](docs/waterfall-dark.png)

Open [docs/example-report.html](docs/example-report.html) for the full demo report (add
`?theme=dark` to the address for the dark theme).

Related: [grant-track](https://github.com/chasebuilds/grant-track) (grant deadlines and
reporting) and [cohort-lab](https://github.com/chasebuilds/cohort-lab) (customer retention
cohorts and lifetime value).

## What it answers

The demo covers five fiscal years (FY2022 to FY2026, July to June) for about 4,700 donor
records. The report opens with the lines below, each written only when the data supports it:

- In FY2026, 1,603 donors gave $612,575 in 4,273 gifts: an average gift of $143.36 and a median gift of $30.
- Of the 1,498 donors who gave in FY2025, 805 gave again in FY2026: donor retention of 53.7%. In FY2026 those donors gave 72.4% of what all FY2025 donors gave in FY2025 (dollar retention), in 70.6% as many gifts (gift retention).
- First-year donors renewed at 26.2% (676 donors), against 78.4% for repeat donors (690): the first renewal is where most donors are lost, so the second gift is worth the most attention.
- From FY2025 to FY2026, 650 new and 148 reactivated donors came in and 693 lapsed, a net change of +105 donors. Gains (new, reactivated and upgraded) came to $355,914.99 and losses (downgraded and lapsed) to $252,339.14, so the gains covered the losses.
- 693 donors gave in FY2025 but not yet in FY2026 (LYBUNT), $180,830 last year; the top 69 by amount gave 68% of it.
- Another 1,698 donors gave in an earlier year but not since (SYBUNT), $316,747.50 in the last year each gave.
- Of the 639 donors first acquired in FY2022, 24.9% gave again the next year and 19.7% gave in FY2026.
- 213 monthly donors gave in FY2026; 27 of them made their last payment that year and have stopped (12.7% churn), and 38 monthly payments were missed along the way. 177 monthly donors are active and 9 have missed a recent payment.
- 8 gifts of $10,000 or more made up 22.3% of FY2026 dollars and 0.2% of its gifts.
- In-kind gifts ($29,640 in 60) and soft credits ($17,945 in 18) in FY2026 are shown separately and left out of donor counts and retention dollars.
- 45 data-quality findings need a look; 25 of them left a row out of the numbers.

## Quick start

Python 3.11 or newer, standard library only.

```text
pip install -e .
donor-retention demo demo-out                 # write the synthetic inputs and every output
donor-retention validate demo-out             # unreadable rows as CSV; exit 1 if any
donor-retention check demo-out                # data-quality findings as CSV; exit 1 if any
donor-retention check demo-out --rule DR003   # one rule only
donor-retention report demo-out               # text report
donor-retention report demo-out --format json -o report.json
donor-retention report demo-out --format html -o report.html
donor-retention lybunt demo-out               # gave last fiscal year, not this one
donor-retention sybunt demo-out               # gave in an earlier year, not last or this one
donor-retention upgrades demo-out --action upgrade
donor-retention segments demo-out --segment "at risk"
donor-retention policy -o policy.toml         # the example policy, to edit
donor-retention rules                         # the twelve data-quality rules
```

Every command that reads a folder takes `--policy FILE` (default: `policy.toml` in the
folder, else the built-in example), `--as-of YYYY-MM-DD`, `--households` (merge donors who
share a household) and `-o FILE`. `python -m donor_retention` works too. Errors exit 2.

## Input

A folder of UTF-8 CSV files with a header row. Money is always whole cents.

| File | Columns |
| --- | --- |
| `donors.csv` | `donor_id`, `first_gift_date`, `household_id` (optional), `channel`, `region` |
| `gifts.csv` | `gift_id`, `donor_id`, `date`, `amount_cents`, `type`, `campaign`, `fund`, `appeal`, `refund_of`, `pledge_id`, `soft_credit_from` |
| `pledges.csv` (optional) | `pledge_id`, `donor_id`, `date`, `amount_cents`, `campaign` |
| `campaigns.csv` | `campaign`, `kind`, `start_date`, `end_date` |
| `policy.toml` (optional) | fiscal year start, lapse window, households, major gift level, recurring, ask ladder, RFM bins |

Gift `type` is one of `one-time`, `recurring`, `pledge-payment` (the three cash types that
count), `in-kind`, `soft-credit` (needs `soft_credit_from`) or `refund` (negative, with
`refund_of`). A row that cannot be read (blank required field, bad date, amount that is not
whole cents, unknown type) is a problem that `validate` lists, and it is left out.

## Method

- **Fiscal years** are named by the year they end in. With `start_month = 7`, FY2026 runs
  from 2025-07-01 to 2026-06-30. A fiscal year still open on the as-of date is marked partial.
- **Counted gifts** are kept cash gifts (one-time, recurring, pledge payment). A refund nets
  against its original gift, in the original gift's fiscal year (the report's refund columns
  list refunds by the year they were made). A donor gave in a year when their net cash that
  year is above zero; a gift refunded in full drops out of the gift counts.
- **Units.** Each donor is a unit. With `merge_households` on (or `--households`) donors
  who share a `household_id` become one unit, except a donor caught by `DR012`.
- **Retention** from one year to the next: donor retention is the share of last year's donors
  who gave this year; dollar retention is what those retained donors gave this year over what
  all of last year's donors gave; gift retention is the same with gift counts.
- **Categories.** Each year's donors are new (first gift that year), repeat (also gave the
  year before), reactivated (gave in an earlier year but not the year before) or, in the
  first year of data where the year before is not in the file, an earlier donor.
  First-year retention is the retention of last year's new donors; repeat retention of last
  year's repeat donors. Last year's reactivated donors are a third group with their own rate
  in the report, counted in neither.
- **Gains and losses.** From one year to the next every donor is new, reactivated, upgraded,
  the same, downgraded or lapsed. Last year's dollars plus every move equals this year's
  dollars, and last year's donors plus new and reactivated minus lapsed equals this year's
  donors. The report draws both as waterfalls.
- **LYBUNT** (last year but unfortunately not this) donors gave in the fiscal year before
  the as-of year and not yet in the as-of year. **SYBUNT** (some year but unfortunately not
  this) donors gave in one of the `sybunt_years` years before last year and in neither last
  year nor this year.
- **Cohorts.** Donors grouped by the fiscal year of their first counted gift, with the share
  of each cohort giving in every later year.
- **Recurring donors.** Each monthly donor's months missed since the last monthly gift, as of
  the as-of month: none is active, fewer than `stopped_after_missed` is lagging, that many or
  more is stopped. Churn for a year is stopped donors whose last payment fell in that year over the
  year's monthly donors.
- **RFM.** Recency (months since the last gift), frequency (gifts in the window) and
  monetary (dollars in the window) each score 1 to 5 against the policy bins. The segment
  comes from recency and frequency only; monetary orders donors within a segment.
- **Suggested asks.** For every unit whose last counted gift is in last year or this year:
  if the largest gift is at least `major_gift_cents`, a personal ask (no ladder amount);
  otherwise the next ladder rung above the last gift, if it is at most `cap_pct` percent of
  the largest gift; otherwise renew at the last gift. Units whose last gift was a monthly
  payment (and no major gift) are left out and counted: a monthly donor is better asked to
  raise the monthly amount. Every row carries its reason in words.
- **Determinism.** Money is integer cents and every rate is an exact fraction until it is
  printed. Outputs are sorted and written with `\n` line endings, so the same input gives
  the same bytes on every platform.

## Rules

| Rule | Scope | Finds | Effect |
| --- | --- | --- | --- |
| DR001 | gift | Gift before the donor's first gift date | kept, the earlier date counts as the first gift |
| DR002 | gift | Negative amount not marked refund | row left out |
| DR003 | gift | Refund without a matching original gift | row left out |
| DR004 | gift | Duplicate gift id | row left out |
| DR005 | gift | Gift to an unknown donor | row left out |
| DR006 | gift | Recurring gift with an irregular amount | kept, check the amount |
| DR007 | gift | Gift dated after the as-of date | row left out |
| DR008 | gift | Zero amount | row left out |
| DR009 | gift | Pledge payment over the pledge | kept, check the pledge |
| DR010 | gift | Soft credit to self | row left out |
| DR011 | gift | Unknown campaign | kept, shown as an unknown campaign |
| DR012 | donor | Donor in two households | kept, donor not merged into any household |

DR003 covers four refund cases under one rule: `refund_of` is blank, names no gift id in
the file, names a gift that is not a counted cash gift of the same donor (another donor's
gift, an in-kind gift, a row left out), or asks back more than is left on that gift after
earlier refunds. The finding's detail says which. The demo plants one of each.

A gift row gets at most one finding: the first rule that applies in the order DR007, DR004,
DR005, DR008, DR002, DR010, DR003, DR001, DR011, DR009, DR006. The demo plants an exact
count for each rule (45 in all), and the tests check those counts on several seeds.

## Honesty and limits

- **Common definitions, not a standard.** Retention, LYBUNT, SYBUNT and the gains and losses
  categories follow common fundraising-effectiveness usage, but organizations differ on
  fiscal years, on whether soft credits and households count, and on how refunds land. This
  tool picks one pattern and says so.
- **Only what is in the file.** Lifetime giving, SYBUNT, cohorts and first-year status only
  see gifts inside the data window. A donor whose earlier gifts were not exported looks newer
  than they are, which is why the first year of data shows "earlier donor" instead of
  splitting repeat from reactivated.
- **Households are off by default.** Merging changes every count; a household that is two
  people giving separately is not the same relationship as one donor.
- **The ask rule is a starting point.** It knows nothing about capacity, interests, a recent
  conversation or a hardship, and it skips monthly donors on purpose. A person who knows the
  donor decides the ask.
- **RFM segments are coarse.** Two scores make eight segments; the bins are examples.
- **Churn is approximate.** A monthly donor who switched card or paused on purpose looks the
  same as one who stopped. Monthly starts in the first year of data are inflated, since
  donors already giving monthly look like new starts.
- **The demo is planted.** The generator builds a realistic shape (most donors give once,
  first-year retention well below repeat, a monthly program, a capital campaign with pledges,
  a few major gifts) and plants an exact count for each rule. It shows how each pattern
  looks, not how often it happens at a real nonprofit.

## Tests

1,288 tests (the suite collects 1,288 when this was written), ruff clean. An honest breakdown: about 374
are the same hygiene check repeated per file (em dash, line endings, emails, local paths,
leftover words, wording, URLs, blobs, stdlib imports, typing), 263 are one consistency check
repeated per demo finding, fiscal year, year pair, cohort, suggested ask or LYBUNT row, and 34
compare each committed demo file with a fresh run (bytes, line endings, final newline, CLI
output). The remaining 617 are unit, loader, policy, rule-boundary, retention, waterfall,
recurring, RFM, ask, generator, report, HTML, CLI and README tests, and even those include
per-rule and per-line repeats, so the total overstates the number of distinct behaviors
tested.

## Development

```text
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # on Windows: .venv\Scripts\pip
ruff check .
python -m pytest
```

The demo is regenerated byte for byte by `donor-retention demo examples/demo`; a test
compares it with the committed files, and `docs/example-report.html` is the same file as
`examples/demo/out/report.html`.

## License

MIT, see [LICENSE](LICENSE).
