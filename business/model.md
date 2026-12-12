# Business case: positive at 15 lookups per analyst per workday

All dollars are USD. `python3 business/calculate.py --out evidence/summary.json` generates every number below from `assumptions.json`, `lookup-times.csv`, `feedback.csv` and the result files. Nothing is typed in by hand.

## Honesty notes

- The 48 paired lookup times and the six ratings are simulated scenario data. No person was timed or surveyed.
- Time value is not cash. We count no cash saving, no headcount cut and no avoided losses.
- 15 lookups per analyst per workday is a planning assumption. It is not measured. In March 2027 we count real checks on the full feed. The target is at least 8.
- A lookup means checking a candidate against the register and opening its source. It is not a full credit assessment.

## Inputs

| Input | Value | Basis |
|---|---|---|
| Analysts | 6 | The case |
| Workdays per year | 250 | The case |
| Analyst cost | $48 per hour | The case ($20 for 25 minutes) |
| Time saved per lookup | 3 minutes | 48 paired lookups: 8.25 min manual, 5.25 min assisted (simulated) |
| Lookups per analyst per workday | 15 (planning) | Assumption, measured in March 2027 |
| Licensed feed | $1,300 per month | Planning allowance, no vendor quote |
| Infrastructure | $300 per month | Hosting, monitoring, backups. Also hosts the local 4B model (about 8 GB of memory) |
| Maintenance | 200 h at $48 | Planning estimate |
| Setup, once | 400 h at $50 | Planning estimate |
| Budget | $120,000 | The case |

## Result at 15 lookups

Time value = 6 x 15 x 250 x (3 / 60) x $48 = **$54,000 per year**.

| Line | USD |
|---|---:|
| Licensed feed (12 x 1,300) | 15,600 |
| Infrastructure (12 x 300) | 3,600 |
| Maintenance (200 h x 48) | 9,600 |
| **Running cost per year** | **28,800** |
| Time value above running cost | +25,200 |
| Setup, once (400 h x 50) | 20,000 |
| **Year-one cost (of the $120,000 budget)** | **48,800** |
| First full year with setup (54,000 - 28,800 - 20,000) | +5,200 |

2027 itself is the test year, next to manual monitoring, so it is an investment of $48,800. A full year at 15 checks frees $25,200 more than the running cost; +$5,200 is such a year if it also carries the one-off setup.

About 45 minutes per analyst per day (15 x 3) goes back to monitoring. The case says 40% of workdays go without monitoring today.

## Break-even

Each lookup per analyst per day is worth 6 x 250 x (3 / 60) x $48 = $3,600 per year.

| Break-even | Lookups per analyst per day |
|---|---:|
| Running cost (28,800 / 3,600) | 8 |
| First year with setup (48,800 / 3,600) | 13.6 (13.56) |

## Sensitivity

| Lookups per analyst per day | Basis | Value per year | Above running cost | First year with setup |
|---:|---|---:|---:|---:|
| 2.71 | Thin replay, release 2.0, one lookup per case (325 / 120) | $9,750 | -$19,050 | -$39,050 |
| 4.28 | Thin replay, release 1, one lookup per case (514 / 120) | $15,420 | -$13,380 | -$33,380 |
| 13.5 | Release 2.0 replay scaled 5x | $48,750 | +$19,950 | -$50 |
| 8 | Break-even for running cost | $28,800 | $0 | -$20,000 |
| 10 | Sensitivity point | $36,000 | +$7,200 | -$12,800 |
| 13.6 (13.56) | Break-even for the first year with setup | $48,800 | +$20,000 | $0 |
| 15 | Plan | $54,000 | +$25,200 | +$5,200 |
| 21.4 | Thin replay scaled 5x (upper bound) | $77,100 | +$48,300 | +$28,300 |

## What the thin replay says

The August replay used about one fifth of production: 13,953 reports in 28 days is about 500 a day, against 2,500 a day in the case. If every actionable case needs one comparable lookup:

| Release | Reports | Cases | Lookups per analyst-workday (cases / 120) | If cases scale 5x | Reports per case |
|---|---:|---:|---:|---:|---:|
| 1.1 (`operations/results`) | 13,953 | 514 | 4.28 | about 21 (21.4) | 27x less noise |
| 2.0 (`operations/results-2.0`) | 13,953 | 325 | 2.71 | about 13.5 | about 43x less noise |

At 4.28 the case does not pay. The real count on the full feed decides it, so March 2027 measures it. The 5x figure is an upper bound, because the feed thinned routine and repeated mentions unevenly. With release 2.0's routing, five times the replay gives about 13.5 cases a day, below the plan of 15; lookups also come from manual checks and review work, and only the March count settles it.

Alert cap: 30 per analyst per day. The busiest analyst-day in the replay had 11 cases (release 1.1) and 7 (release 2.0).

## What we do not count

One avoided loss like the $11,000,000 case would cover the running cost for more than two hundred years (11,000,000 / 28,800 = about 382). We do not count it as a benefit.

## Other evidence

- Recall: blind May holdout 16 of 24 (66.7%); frozen 24 of 26 and August 20 of 21 are in-sample for release 2.0. Release 1 had 17 of 26 and 11 of 21. Precision: 80 of 82 August alerts are material (97.6%); 1 false alert in 42 non-material holdout reports. The economics count time saved per check, which does not depend on recall; whether to roll out does, so March 2027 decides it.
- Historical timing: 15 of 20 unambiguous events were assessed within 48 hours.
- Survey (simulated): mean 4.0 of 5 from six analysts.
