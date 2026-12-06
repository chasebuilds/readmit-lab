# readmit-lab

[![ci](https://github.com/chasebuilds/readmit-lab/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/readmit-lab/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

A hospital readmissions analyzer for data analysts. Feed it an encounter CSV. It builds
index stays, finds 30-day unplanned readmissions, risk-adjusts them with a small logistic
regression, and reports observed versus expected readmissions per facility and condition
group, with confidence intervals and small-cell suppression. It also flags rows that look
wrong (discharge before admit, overlapping stays, duplicate ids) so you can review them
before you trust a number.

**Who it's for:** quality analysts and data teams who need to see which facilities readmit more patients than a risk model expects, and which rows in an encounter extract need review first.

**All data in this repository is synthetic.** The demo encounters are produced by a seeded
generator in the repo. They describe no real patient, hospital or health system, and no
protected health information (PHI) is used, stored or needed. Do not put real patient data
into the demo folders, an issue or a pull request.

![Overview of the readmissions report, light theme](docs/overview-light.png)

![Data-quality flags table, dark theme](docs/flags-dark.png)

[Live example report](https://chasebuilds.github.io/readmit-lab/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo.

- Which facility readmits more than expected? Birchwood General: 178 observed vs 137.1 expected, O/E 1.30 (1.14-1.47), signal `above expected`.
- Which facility does better than expected? Cedar Point Medical: O/E 0.67 (0.53-0.84).
- How many index stays and 30-day unplanned readmissions are there? 3,418 index stays, 644 readmissions (18.8%).
- Why are stays left out of the index count? 110 died in hospital, 69 left against medical advice, 30 transferred out.
- Which rows need review before you trust a number? 46 data-quality flags across rules RL001 to RL010.

- Stdlib only at runtime (Python 3.11+). The logistic regression is about 100 lines of plain
  Python (Newton-Raphson with a ridge penalty); no numpy, no pandas.
- Outputs: text, JSON, CSV, and a self-contained HTML report (no CDN, no external assets).
- Rules are labelled `RL001` to `RL010` so a flag can be cited, filtered and tracked.
- Condition groups are **modeled on** the Hospital Readmissions Reduction Program (HRRP)
  conditions. The code lists are illustrative, not the official CMS specifications.

## Quickstart

```sh
git clone https://github.com/chasebuilds/readmit-lab
cd readmit-lab
python -m pip install .

readmit-lab demo demo-data                    # writes synthetic inputs + every report
readmit-lab report demo-data                  # text report to stdout
readmit-lab report demo-data --format html -o report.html
readmit-lab report demo-data --format json -o report.json
readmit-lab report demo-data --format csv -o facility_metrics.csv
readmit-lab flags demo-data --rule RL002      # data-quality flags, one rule
readmit-lab index demo-data -o index.csv      # one row per index stay
readmit-lab hrrp demo-data/out/hrrp_layout_sample.csv   # summarize an HRRP-layout file
```

`--as-of YYYY-MM-DD` sets the date the future-date check (RL006) uses (default: `as_of` in
the policy file, else today). `--policy PATH` points at another policy file. Exit code 2
means bad input, and the message names the file and line.

The committed demo lives in [examples/demo](examples/demo) (inputs) and
[examples/demo/out](examples/demo/out) (every report). The HTML report is
[docs/example-report.html](docs/example-report.html).

## Input schema

One folder per dataset.

| File | Columns / keys | Notes |
|---|---|---|
| `encounters.csv` | `patient_id, encounter_id, admit_date, discharge_date, facility, discharge_disposition, principal_dx, age, sex, payer` plus optional `cm_*` columns | Dates are `YYYY-MM-DD`. Any column that starts with `cm_` is a 0/1 (or yes/no) comorbidity flag and becomes a model input. |
| `planned_exclusions.csv` | `prefix, description` | Optional. Principal-dx prefixes that make a stay a planned admission. Without it a built-in sample list is used. |
| `policy.toml` | see below | Optional; defaults shown below. |

Disposition words: `home`, `home_health`, `snf`, `rehab`, `hospice`, `ltch`,
`transfer_out`, `ama`, `expired`, `other` (case and `-`/space are normalized). ICD-10 codes
may be written with or without the dot. Sex is `M`, `F` or anything else (unknown).

A bad value in a row (a date that does not parse, a missing age) never stops the run: it
becomes a flag and the row is left out of the analysis. Only a missing file, a missing
required column, or a blank `patient_id`, `encounter_id` or `facility` raises an error.

## Policy file

```toml
org_name = "Synthetic Health Network (fictional)"
as_of = 2026-11-30             # future-date check (RL006) uses this; omit to use today

[index]
window_days = 30               # readmission window after the index discharge date
transfer_gap_days = 0          # chain a transfer_out stay to a stay admitted this many days later
min_age = 18                   # a real HRRP-style cohort would use 65
max_age = 120                  # RL005 above this
exclude_dispositions = ["expired", "ama", "transfer_out"]

[model]
ridge = 1.0                    # L2 penalty on every coefficient except the intercept
min_n = 50                     # fewer index stays than this: pooled-rate model only

[reporting]
min_cell = 11                  # suppress any facility row with fewer index stays (0 = never)
ci_level = 0.95
shrinkage = 5                  # pseudo-count for the ERR-style ratio: (O + k) / (E + k)

[cohorts]
# Illustrative ICD-10 prefix lists, modeled on HRRP condition groups. Not the CMS specs.
AMI = ["I21", "I22"]
HF = ["I50", "I110", "I130", "I132"]
PNEUMONIA = ["J12", "J13", "J14", "J15", "J16", "J17", "J18"]
COPD = ["J41", "J42", "J43", "J44"]
CABG = ["I25"]
THA_TKA = ["M16", "M17", "Z966"]
```

`[cohorts]` merges with the defaults: a new name adds a group, an existing name replaces its
list, an empty list removes the group. A stay belongs to the first group (in file order)
whose prefix matches, so keep the lists disjoint. `[planned] prefixes = [...]` overrides
the planned list. Unknown keys are errors, so a typo does not silently do nothing.

## How stays and readmissions are built

1. **Clean rows.** Rows with an error-severity flag (RL001, RL002, RL003, RL005, RL006,
   RL009) are left out. Warning-severity rows stay in.
2. **Chain transfers.** An encounter discharged as `transfer_out` and followed by another
   encounter admitted on the same day (`transfer_gap_days = 0`) is one stay. The stay runs
   from the first admit to the last discharge and belongs to the discharging facility, its
   diagnosis and disposition. Comorbidity flags are combined.
3. **Pick index stays.** A stay is not an index stay if it ended in `expired`, `ama` or
   `transfer_out` (still unmatched after chaining), if the patient is under `min_age`, or if
   fewer than `window_days` remain between its discharge and the end of the data (the
   latest discharge, or `window_end` in the policy). Every other stay is an index stay,
   including a stay that is itself a readmission.
4. **Find the readmission.** The first later stay of the same patient admitted 0 to 30 days
   after the index discharge is the readmission, at any facility, and it counts for the index
   facility. Stays whose principal dx matches the planned list are skipped; an unplanned stay
   after a planned one still counts. A stay that is excluded as an index (for example
   `expired`) can still be a readmission.
5. **Group.** The all-cause group holds every index stay. A condition group holds the index
   stays whose principal dx matches its prefixes.

## Flags

| Rule | Flag | Severity | Row is left out? |
|---|---|---|---|
| RL001 | Discharge date before admit date | error | yes |
| RL002 | Stay overlaps an earlier stay for the same patient (admit before the earlier discharge) | error | yes |
| RL003 | Duplicate encounter id (every row after the first) | error | yes |
| RL004 | Principal diagnosis missing | warning | no |
| RL005 | Age missing, not a whole number, or outside 0 to `max_age` | error | yes |
| RL006 | Admit or discharge after the as-of date | error | yes |
| RL007 | Principal diagnosis is not shaped like an ICD-10-CM code | warning | no |
| RL008 | Discharge disposition blank or not recognized (treated as `other`) | warning | no |
| RL009 | Admit or discharge date blank or not `YYYY-MM-DD` | error | yes |
| RL010 | Sex differs from the patient's first row that has a sex | warning | no |

A flag says "look at this row". It does not say the row is wrong; a same-day readmission to
the same hospital, for example, may be a real event that your extract split in two.
Each flag has an id such as `RL001-003`, the source line and a message.

## Risk adjustment and metrics

For the all-cause group and for each condition group, a logistic regression is fitted on
all index stays (all facilities pooled):

    logit P(readmitted) = b0 + b1 * (age - 65) / 10 + b2 * male + sum(b_k * cm_k)

It is fitted by Newton-Raphson with a ridge penalty (`ridge`, intercept not penalized), so a
comorbidity flag that is always 0 or always 1 does not blow up. A group with fewer than
`min_n` index stays, or with no events (or only events), falls back to its pooled rate.
Per facility and group:

| Metric | Formula |
|---|---|
| Observed (O) | index stays with a readmission |
| Expected (E) | sum of the model's predicted probability over the facility's index stays |
| Rate and interval | O / n, with a Wilson score interval at `ci_level` |
| O/E and interval | O / E; interval = n x Wilson bound / E (E is held fixed) |
| ERR-style | (O + k) / (E + k), k = `shrinkage`; pulls small facilities toward 1 |
| Excess | O - E |
| Adjusted rate | O/E x the group's overall rate (indirect standardization) |
| Signal | `above expected` if the O/E interval is entirely above 1, `below expected` if entirely below, else `no clear difference` |

ERR-style is **not** the CMS Excess Readmission Ratio. CMS fits hierarchical models and
publishes its own specifications; this is a simpler stand-in that is easy to audit. Use
`signal` as a prompt to review a facility, not as a verdict.

**Small-cell suppression.** A facility row with fewer than `min_cell` index stays (default
11, in the spirit of the "suppress counts of 1 to 10" practice in public reporting) shows
`<11` and no other number. Set `min_cell = 0` to turn it off. Totals and the fitted models
still include the suppressed stays.

## Hand-worked examples

These come from the demo data and are asserted by `tests/test_readme.py`.

**Facility result (Birchwood General, all-cause).** 764 index stays, 178 readmitted.

- Rate: 178 / 764 = **23.3%**; Wilson 95% interval **20.4% to 26.4%**.
- The model expects 137.07 readmissions for these patients (sum of their predicted
  probabilities), so O/E = 178 / 137.07 = **1.30**.
- Interval: 764 x 0.2044 / 137.07 = 1.14 and 764 x 0.2643 / 137.07 = 1.47, so
  **1.30 (1.14-1.47)**. The interval sits above 1, so the signal is `above expected`.
- ERR-style with k = 5: (178 + 5) / (137.07 + 5) = **1.29**. Excess: 178 - 137.07 =
  **40.93** readmissions.
- Adjusted rate: 1.30 x 18.8% (the overall rate, 644 / 3,418) = **24.5%**.

**The 30-day boundary.** A stay discharged 2026-03-01 and followed by an admission on
2026-03-31 is a readmission (30 days). An admission on 2026-04-01 is day 31 and is not.

**Transfer chain.** Encounter E1 at hospital A, discharged `transfer_out` on 2026-05-03, and
E2 at hospital B admitted 2026-05-03 and discharged home on 2026-05-08, are one stay. The
index discharge is 2026-05-08 and the stay belongs to hospital B.

**Suppression.** Fernhill Memorial has fewer than 11 index AMI stays in the demo, so its AMI
row reads `<11` and nothing else.

## Sample output

`readmit-lab report examples/demo` (first lines):

<!-- sample-start -->
```text
readmit-lab report: Synthetic Health Network (fictional)
As of 2026-11-30. 30-day window, min age 18, small-cell suppression n<11 (configurable), 95% Wilson intervals.
Synthetic data only. Flags are for review; this is not a CMS-compliant or clinically validated measure.

Summary
  Encounters read / used               3,798 / 3,772
  Stays (transfer chains merged)       3,655 (117 chained)
  Index stays                          3,418
  Unplanned readmissions                 644 (18.8%)
  Planned stays skipped                  181
  Data-quality flags                      46

Not an index stay
  Died in hospital                                       110
  Left against medical advice                             69
  Transferred out (to a facility outside the data)        30
  Discharged too late for a full follow-up window         28

All-cause, by facility
  Facility                  Index  Readm  Expected            Rate (CI)          O/E (CI)  ERR-style  Signal
  Alder Valley Regional       925    163     177.3  17.6% (15.3%-20.2%)  0.92 (0.80-1.05)       0.92  no clear difference
  Birchwood General           764    178     137.1  23.3% (20.4%-26.4%)  1.30 (1.14-1.47)       1.29  above expected
  Cedar Point Medical         539     65      96.7   12.1% (9.6%-15.1%)  0.67 (0.53-0.84)       0.69  below expected
  Dunmore Community           486     86      93.1  17.7% (14.6%-21.3%)  0.92 (0.76-1.11)       0.93  no clear difference
  Eastgate Heart Institute    406     95      82.3  23.4% (19.5%-27.8%)  1.15 (0.96-1.37)       1.15  no clear difference
  Fernhill Memorial           180     31      33.6  17.2% (12.4%-23.4%)  0.92 (0.66-1.25)       0.93  no clear difference
  Granite Ridge Clinic        118     26      23.8  22.0% (15.5%-30.3%)  1.09 (0.77-1.50)       1.07  no clear difference
```
<!-- sample-end -->

## CMS HRRP file loader

`readmit-lab hrrp FILE` reads the facility-level CSV that CMS publishes for the Hospital
Readmissions Reduction Program and prints, per measure, how many facilities have a ratio,
the median ratio and the share above 1. The tests never download anything: you supply the
file. Column names, as published (check them against your download, CMS revises the layout):

`Facility Name, Facility ID, State, Measure Name, Number of Discharges, Footnote,
Excess Readmission Ratio, Predicted Readmission Rate, Expected Readmission Rate, Number of
Readmissions, Start Date, End Date`

Header matching ignores case and punctuation. `N/A` and `Too Few to Report` become missing
values; dates may be `MM/DD/YYYY` or ISO. Measure names look like `READM-30-HF-HRRP`.
`readmit-lab demo` also writes `hrrp_layout_sample.csv`, our synthetic results in that column
layout (facility ids `SYN001`...), which is what the loader's tests and the Quickstart use.

## Development

```sh
python -m pip install -e ".[dev]"
ruff check .
python -m pytest
```

The demo is deterministic (`random.Random(20261130)`); a test regenerates it and compares
it byte for byte with `examples/` and `docs/example-report.html`.

## Honest limits

- **Synthetic data only.** Every facility, patient and number here is invented. The
  generator plants known effects (one facility is made worse, one better), so the demo
  results show that the pipeline can find them, not anything about real hospitals.
- **Not CMS.** Modeled on HRRP, not an implementation of it. The condition code lists are
  illustrative: the real CABG and hip/knee measures are defined by procedures, not by
  diagnosis codes, and the real cohorts have more inclusion and exclusion rules. ERR-style
  is a simplified stand-in, not the CMS Excess Readmission Ratio. Nothing here is CMS
  compliant.
- **Not clinically validated.** The regression uses only age, sex and the comorbidity flags
  you supply. Flags and signals are prompts for review, not findings about quality of care.
- **Suppression is basic.** Rows below `min_cell` are hidden, but there is no complementary
  suppression, so totals shown elsewhere can let a reader back out a hidden count. Treat it
  as a convention, not a disclosure-control guarantee.
- **Data you bring is your responsibility.** If you run this on real data, handle it under
  your organization's privacy rules; the tool does not de-identify anything.
- Not affiliated with CMS or any health system.
- Not medical, legal or compliance advice.

## License

MIT. See [LICENSE](LICENSE).
