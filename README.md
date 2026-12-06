# utility-audit

[![ci](https://github.com/chasebuilds/utility-audit/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/utility-audit/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

Audit electric, gas and water bills across several sites, modeled on common utility bill
audit and energy management practice. It reads a site list, accounts, monthly bills, rate
schedules and daily temperatures plus a policy file, then re-rates every bill against its
tariff (block energy rates, demand charges with a ratchet, fixed charge, tax), checks billing
periods, duplicates, estimated-read streaks, late fees and tax on exempt accounts, finds
demand spikes and usage spikes, fits a weather model per account in the style of ASHRAE
Guideline 14 and PRISM-type degree-day models, and reports energy use intensity, the cost per
unit over time and a ranked savings list. Twelve rules `UA001` to `UA012` name the bills to
check with the utility. Output is text, JSON, CSV (findings, re-rating, weather fits,
savings) and a single-file HTML report with inline SVG charts, tabs, and light and dark
themes.

**Who it's for:** facilities and finance staff at a city, a small chain or a property
manager who pay a pile of utility bills every month and want to know which ones to
question, where the money goes, and whether a building is using more than the weather
explains.

**All data in this repository is synthetic.** The demo comes from a seeded generator in the
repo and describes no real utility, tariff, site or city. Sites are `S` plus two digits
(`S03`), accounts `A` plus four digits, bills `B` plus six digits, utilities are named like
"Example Electric Co-op", rate schedules like `ELEC-B`, and the weather is a made-up climate
with a heating and a cooling season.

**What it is not.** It is not an energy audit, not engineering or legal advice, and it makes
no compliance or certification claim: "in the style of" means the same kind of model and fit
statistics, nothing more. A finding is an item to check with the utility, not proof of an
overcharge. Every number in `policy.toml` is an illustrative example.

![Overview, light theme](docs/overview-light.png)

![Weather normalization, dark theme](docs/weather-dark.png)

Open [docs/example-report.html](docs/example-report.html) for the full demo report (add
`?theme=dark` to the address for the dark theme).

Related: [freight-audit](https://github.com/chasebuilds/freight-audit) (freight invoice
audit against contract rates) and [budget-var](https://github.com/chasebuilds/budget-var)
(budget against actual with variance explanations).

## What it does

The demo covers 8 sites, 23 accounts and 822 monthly bills ending Jul 2023 to Jun 2026. The
report opens with the lines below, each written only when the data supports it:

- Across 8 sites and 23 accounts, 822 bills ending Jul 2023 to Jun 2026 came to $1,678,548.60: electric $1,373,046.66, gas $245,917.48, water $59,584.46.
- Re-rating 817 kept bills against their tariffs found 5 off by more than the tolerance; 4 of them overcharged, by $623.46 in all.
- Refund candidates from billing errors come to $5,331.13 across 14 items (UA001, UA002, UA005, UA008, UA012); the largest: duplicate bill on A0602, $1,769.76.
- A demand spike at S03 (A0301) in Jul 2025: metered demand 213 kW, 61.4% above the previous 12-month peak of 132 kW. Through the demand ratchet it added $11,591.36 to the demand charges of 11 later bills.
- 23 of 23 accounts have a trusted baseline weather fit (CV(RMSE) at most 20%); 16 use a weather term, the strongest A0802 gas (base + heating 60F, R squared 99.9%); the loosest trusted fit is A0302 at 5%.
- Weather-normalized annual use, baseline year against the latest 12 bills, moved between -3.1% (A0802 gas) and +2.3% (A0101 electric) across 23 accounts.
- 4 bills used more than 30% above expectation; the largest, A0103 water at S01 in Aug 2025, was 2.1 times expected. The excess cost about $1,452.35 in energy charges.
- In FY2026, energy use intensity ranged from 31.7 kBtu per sq ft (S02, warehouse) to 400 (S06, restaurant).
- From FY2024 to FY2026, cost per unit went from 12.29 to 14.12 cents per kWh, $1.12 to $1.21 per therm and $6.72 to $7.18 per kgal.
- Rate review: 4 accounts would have cost less on another schedule over the last 12 bills; the largest is A0501, $10,159.50 less on ELEC-A, if the account is eligible.
- 2 runs of estimated reads and 4 late fees ($222.11) are habits worth fixing: ask for actual reads and pay on time.
- 36 findings across 12 rules; 5 bills left out of the numbers (duplicates and bills after an account closed).

The HTML report has seven tabs: an overview with tiles and findings by rule, the findings
table with a rule filter, monthly usage against the weather-normalized expectation, a usage
against heating degree days scatter with the fitted line, cost by site and commodity with
energy use intensity, the savings list with a category filter, and the method.

## Quick start

Python 3.11 or newer, standard library only.

```text
pip install -e .
utility-audit demo demo-out                  # write the synthetic inputs and every output
utility-audit validate demo-out              # unreadable rows as CSV; exit 1 if any
utility-audit check demo-out                 # findings as CSV; exit 1 if any
utility-audit check demo-out --rule UA001    # one rule only
utility-audit report demo-out                # text report
utility-audit report demo-out --format json -o report.json
utility-audit report demo-out --format html -o report.html
utility-audit rerate demo-out                # every bill re-rated against its tariff
utility-audit normalize demo-out             # baseline and latest weather fit per account
utility-audit savings demo-out --category refund
utility-audit policy -o policy.toml          # the example policy, to edit
utility-audit rules                          # the twelve audit rules
```

Every command that reads a folder takes `--policy FILE` (default: `policy.toml` in the
folder, else the built-in example) and `-o FILE`. `demo` takes `--inputs-only` to write the
inputs without the outputs. `python -m utility_audit` works too. Errors exit 2.

## Input

A folder of UTF-8 CSV files with a header row. Money is always whole cents.

| File | Columns |
| --- | --- |
| `sites.csv` | `site`, `name`, `type`, `floor_area_sqft`, `accounts` |
| `accounts.csv` | `account`, `site`, `commodity`, `utility`, `meter`, `rate_schedule`, `multiplier`, `tax_exempt`, `closed_on` |
| `bills.csv` | `bill_id`, `account`, `period_start`, `period_end`, `read_type`, `usage`, `units`, `multiplier`, `demand_kw`, `energy_cents`, `demand_cents`, `fixed_cents`, `tax_cents`, `fees_cents`, `late_fee_cents`, `credit_cents`, `total_cents` |
| `tariffs.csv` | `rate_schedule`, `commodity`, `utility`, `effective`, `fixed_cents`, `block_limits`, `block_rates_mc`, `demand_cents_per_kw`, `ratchet_pct`, `ratchet_months`, `tax_bp` |
| `weather.csv` | `date`, `temp_f` |
| `policy.toml` (optional) | fiscal year start, billing tolerances, spike thresholds, base temperatures, fit thresholds, conversion factors, rate review |

`commodity` is `electric` (kWh), `gas` (therms) or `water` (kgal). `read_type` is `actual`
or `estimated`. A site's `accounts` column lists its account ids separated by `;` and must
match `accounts.csv`. A tariff has one row per version and `effective` date; `block_limits`
and `block_rates_mc` are `;` lists, with energy rates in millicents per unit so 14.2 cents
per kWh is `14200`. `tax_bp` is basis points (600 = 6%). A row that cannot be read (blank
required field, bad date, amount that is not whole cents, unknown account) is a problem that
`validate` lists, and it is left out.

## Method

- **Fiscal years** are named by the year they end in; a bill belongs to the year its period
  ends in. With `start_month = 7`, FY2026 runs from 2025-07-01 to 2026-06-30.
- **Re-rating.** The tariff version in force on the last day of the billing period applies,
  with no proration across a rate change. Energy is priced block by block (declining blocks
  or inclining tiers alike). Demand charges use billed kW: the metered kW or, with a ratchet,
  `ratchet_pct` percent of the highest metered kW of the bills ending 1 to `ratchet_months`
  months earlier, whichever is higher. Tax is `tax_bp` on energy, demand and fixed charges,
  none on an exempt account. Each charge rounds to whole cents, halves away from zero. A bill
  is off (`UA001`) when billed and re-rated charges differ by more than the larger of
  `tolerance_cents` and `tolerance_bp` of the re-rated amount.
- **Billing periods.** A gap of more than `gap_days` days, a period shorter than `min_days`
  or longer than `max_days`, an overlap with the previous bill, or the same account and
  period twice. Estimated reads `estimated_streak` or more in a row put a finding on the
  true-up bill that follows them; that bill is also kept out of the latest weather fit.
- **Degree days** are whole °F sums over the days of a period: heating degree days are
  base minus the day's temperature when above zero, cooling degree days the reverse. The
  report shows them at `base_f`.
- **Weather fit.** For each account, ordinary least squares on exact fractions of usage per
  day against degree days per day. Four model shapes are tried: mean only, heating, cooling,
  and heating plus cooling, with the change-point bases searched over `heating_bases_f` and
  `cooling_bases_f`. A weather slope must be above zero and a model with weather terms needs
  R squared of at least `min_r2_pct`; the winner has the lowest CV(RMSE), then fewer terms,
  then the lower base. CV(RMSE) is the root of the residual sum of squares over n minus the
  number of terms, divided by mean usage. R squared is 1 minus the residual over the total
  sum of squares; for the mean-only model it is zero by construction, so it is shown as n/a. A fit is trusted with at least `min_bills` bills
  and CV(RMSE) at most `max_cv_rmse_pct` percent (20%, the same order as the monthly
  threshold commonly cited for fits in the style of ASHRAE Guideline 14). The printed root
  comes from an integer square root, so it is the same on every platform.
- **Baseline and latest.** The baseline fit uses each account's first `baseline_bills`
  usable bills (kept, actual read, not a true-up, right units and multiplier, weather for
  every day); the latest fit uses the last 12 usable bills, leaving out usage spikes.
  Normalized annual use runs each model over a normal year built from the monthly average
  degree days of every day in the weather file. The change is latest over baseline.
- **Spikes.** Usage is a spike (`UA009`) when more than `usage_pct` percent above the
  baseline model's expectation for that period's weather, or, without a trusted fit, the same
  month a year earlier. Bills that built the baseline model are not checked against it.
  Metered demand is a spike (`UA010`) when more than `demand_pct`
  percent above the highest of the previous 12 months. The report follows a demand spike
  through the ratchet and adds up the demand charges it carried onto later bills.
- **Energy use intensity** is site energy in kBtu per square foot per fiscal year, using
  `kbtu_per_kwh = 3.412` and `kbtu_per_therm = 100`. Water is not energy and is left out.
  **Cost per unit** is kept bills' tariff charges, tax and fees over usage, by fiscal year.
- **Savings list.** Four categories: refund (overcharges from `UA001`, total excess from
  `UA002`, whole duplicate and closed-account bills, tax on exempt accounts), avoidable (late
  fees), rate review (re-rating the last `review_bills` bills on every other schedule of the
  same commodity, listed when at least `rate_review_min_pct` percent cheaper, plus the demand
  charges a ratchet added over those bills) and usage (energy charges of usage above
  expectation, and demand charges above the 12-month peak).
  Rate review items overlap with each other and with the ratchet items (moving an account to
  a schedule with no demand charge also removes its ratchet charges), so the rate review
  dollars the report shows are a sum of overlapping items, not a saving, and the categories
  are not added into one number.
- **Determinism.** Money is integer cents and every rate, slope and fraction is exact until
  it is printed. Outputs are sorted and written with `\n` line endings, so the same input
  gives the same bytes on every platform.

## Rules

| Rule | Group | Finds | Effect |
| --- | --- | --- | --- |
| UA001 | billing | Charges differ from the tariff | kept, overcharge is a refund candidate |
| UA002 | billing | Total is not the sum of the line items | kept, excess is a refund candidate |
| UA003 | period | Billing period gap or unusual length | kept, check the reads |
| UA004 | period | Billing period overlap | kept, overlap days may be billed twice |
| UA005 | billing | Duplicate bill | left out, whole bill is a refund candidate if paid |
| UA006 | usage | Estimated reads in a row | kept, ask for actual reads |
| UA007 | billing | Late fee | kept, fee is avoidable |
| UA008 | billing | Tax on an exempt account | kept, tax is a refund candidate |
| UA009 | usage | Usage spike | kept, investigate the site |
| UA010 | usage | Demand spike | kept, a ratchet may carry it forward |
| UA011 | billing | Units or meter multiplier mismatch | kept for cost, left out of usage analysis |
| UA012 | billing | Bill for a closed account | left out, whole bill is a refund candidate if paid |

A bill gets at most one finding: the first rule that applies in the order UA012, UA005,
UA011, UA004, UA003, UA002, UA001, UA008, UA007, UA006, UA010, UA009. The demo plants an
exact count for each rule (36 in all), and the tests check those counts on several seeds.

## Honesty and limits

- **A finding is a question, not a verdict.** Utilities bill under riders, adjustments and
  contract terms that a rate table here does not hold. An overcharge the tool finds is a
  reason to ask; the utility's answer decides.
- **The tariff model is simple.** Block energy rates, one demand charge with a ratchet, a
  fixed charge and one tax rate. No time-of-use periods, power factor, fuel or purchased gas
  adjustments, minimum bills or seasonal rates, and no proration when a rate changes inside
  a billing period. The fixed charge is one full charge per bill whatever the period length,
  so a utility that prorates it on a short or long bill can show up as a `UA001`
  difference.
- **Weather fits are a screen.** Monthly bills, one weather series and a short baseline make
  a rough model. A trusted fit means it explains this data well enough to compare years,
  not that any savings figure has been measured or verified. The normal year comes from the
  three years in the file, not a long-term normal.
- **The baseline is the first year.** Anything that changed in a building inside that year
  (a new tenant, a broken valve) is baked into the expectation.
- **Rate review assumes eligibility.** A cheaper schedule may need a contract, a load size
  or a meter the site does not have.
- **The demo is planted.** The generator builds believable shapes (heating and cooling
  seasons, a demand ratchet, tariff changes, a closed account, an exempt site) and plants an
  exact count for each rule. It shows how each pattern looks, not how often it happens on
  real bills. The demo bills are also cleaner than real ones: usage follows the synthetic
  weather closely, so the fits (CV(RMSE) of a few percent, R squared near 100%) look better
  than monthly fits on real bills usually do.

## Tests

1,605 tests (the suite collects 1,605 when this was written), ruff clean. An honest
breakdown: 539 are the same hygiene check repeated per file (em dash, line endings, emails,
local paths, leftover words, real brand names, wording, URLs, blobs, stdlib imports, typing),
449 are one consistency check repeated per account, finding, site-year or savings item (the
demo re-rated to the cent, fits trusted, money explained), and 38 compare each committed
demo file with a fresh run (bytes, line endings, CLI output). The remaining 579 are unit,
loader, policy, tariff, fit, rule-boundary, generator (exact planted counts on several
seeds), report, HTML, CLI and README tests, and even those include per-rule and per-line
repeats, so the total overstates the number of distinct behaviors tested.

## Development

```text
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # on Windows: .venv\Scripts\pip
ruff check .
python -m pytest
```

The demo is regenerated byte for byte by `utility-audit demo examples/demo`; a test compares
it with the committed files, and `docs/example-report.html` is the same file as
`examples/demo/out/report.html`.

## License

MIT, see [LICENSE](LICENSE).
