# Claims ledger

Every number from the Demo Day talk and the deck, plus the repository's own extra results (marked *Repo only*), with the file that produces it and the value the code computes today. `python3 evaluation/claims.py --check` recomputes the table and fails on any difference; `python3 verify.py` runs it with every other check.

Kinds: *measured* comes from scoring or replaying data; *derived* is arithmetic on assumptions and measurements; *assumption* is a planning input; *simulated* comes from the course's simulated timings or survey; *source text* is checked in the demo reports; *case fact* comes from the course casebook and is not computed.

61 rows: 5 assumption, 3 case fact, 12 derived, 36 measured, 3 simulated, 2 source text. 0 mismatches.

| Where | Claim | Said | Computed | Kind | Status | Source |
|---|---|---|---|---|---|---|
| Slide 1, Speaker 1 | Committee target for assessing a material event | 48 hours | — | case fact | case fact | Course pack README: the 48-hour rule |
| Slide 2, Speaker 1 | Analysts | 6 | 6 | measured | match | `evidence/borrowers.csv (distinct analyst_id)` |
| Slide 2, Speaker 1 | Borrowers watched | 900 | 900 | measured | match | `evidence/borrowers.csv, active on 31 Aug 2026 (the case's 'now' is 1 Sep)` |
| Slide 2, Speaker 1 | Raw mentions a day in production | 2,500 | 2,500 | assumption | match | `business/assumptions.json (from the case)` |
| Slide 2, Speaker 1 | Mentions about the wrong company | 60% | — | case fact | case fact | Faktoria casebook, exhibits 2-3 |
| Slide 2, Speaker 1 | Working days without monitoring | 40% | — | case fact | case fact | Faktoria casebook (analysts' estimate) |
| Slide 2, Speaker 1 | Loss on one borrower | $11,000,000 | $11,000,000 | assumption | match | `business/assumptions.json` |
| Slide 5, Speaker 3 | Frozen test reports | 49 | 49 | measured | match | `results/scores.json` |
| Slide 5, Speaker 3 | Frozen test events caught | 24/26 | 24/26 | measured | match | `results/scores.json` |
| Slide 5, Speaker 3 | Frozen test recall | 92.3% | 92.3% | measured | match | `results/scores.json` |
| Slide 5, Speaker 3 | Pilot reports | 48 | 48 | measured | match | `results/scores.json` |
| Slide 5, Speaker 3 | Pilot events caught | 20/21 | 20/21 | measured | match | `results/scores.json` |
| Slide 5, Speaker 3 | Pilot recall | 95.2% | 95.2% | measured | match | `results/scores.json` |
| Slide 5 | Pilot above frozen test | +2.9 pts | +2.9 pts | measured | match | `evidence/summary.json` |
| Slide 5, Speaker 3 | Pilot borrowers | 37 | 37 | measured | match | `evidence/summary.json (from evidence/pilot/mentions.csv)` |
| Slide 5, Speaker 3 | Analyst portfolios in the pilot | 6 | 6 | measured | match | `evidence/summary.json` |
| Q&A | Recall before release 2.0 (pilot) | 52.4% | 52.4% | measured | match | `results/release-1.1/scores.json` |
| Q&A | False alerts on non-material reports (test, pilot) | 0, 0 | 0, 0 | measured | match | `results/scores.json` |
| Repo only | May holdout events caught, release 2.0 | 16/24 | 16/24 | measured | match | `results/holdout/scores.json` |
| Repo only | May holdout recall, release 2.0 | 66.7% | 66.7% | measured | match | `results/holdout/scores.json` |
| Repo only | May holdout recall, release 1.1 | 54.2% | 54.2% | measured | match | `results/holdout/release-1.1/scores.json` |
| Repo only | Release 2.0 alert cases that are material | 80/82 | 80/82 | measured | match | `results/audit/audit.json` |
| Repo only | Alert precision, release 2.0 | 97.6% | 97.6% | measured | match | `results/audit/audit.json` |
| Repo only | Material reports in an archive sample of 60 | 2/60 | 2/60 | measured | match | `results/audit/audit.json` |
| Repo only | 95% interval, May holdout recall | 47-82% | 47-82% | measured | match | `results/intervals.json` |
| Repo only | Labeller agreement on materiality, holdout / audit (Cohen's kappa) | 0.91 / 0.96 | 0.91 / 0.96 | measured | match | `results/intervals.json` |
| Repo only | Holdout events caught by release 2.0 only / 1.1 only; exact McNemar p | 3 / 0; p = 0.25 | 3 / 0; p = 0.25 | measured | match | `results/intervals.json` |
| Slide 6, Speaker 4 | Reports in the August replay | 13,953 | 13,953 | measured | match | `operations/results/summary.json` |
| Slide 11, Speaker 4 | Cases in the August replay (release 1.1) | 514 | 514 | measured | match | `operations/results/summary.json` |
| Speaker 4 | Less noise | 27x | 27x | measured | match | `operations/results/summary.json` |
| Slide 11 | Automatic alert cases | 45 | 45 | measured | match | `operations/results/summary.json` |
| Slide 11 | Additional cases for review | 469 | 469 | measured | match | `operations/results/summary.json` |
| Slide 11 | Notices across the cases | 515 | 515 | measured | match | `operations/results/summary.json` |
| Slide 11 | Cases moved from review to alert | 1 | 1 | measured | match | `operations/results/summary.json` |
| Slide 11, Q&A | Notices on the busiest analyst-day | 11 | 11 | measured | match | `operations/results/summary.json` |
| Repo only | Cases in the August replay (release 2.0) | 325 | 325 | measured | match | `operations/results-2.0/summary.json` |
| Q&A | Reports a day in the replay (one fifth of 2,500) | 498 | 498 | measured | match | `evidence/summary.json` |
| Q&A | Calendar analyst-days / workdays in the replay | 168 / 120 | 168 / 120 | measured | match | `operations/results/summary.json` |
| Q&A | Cases per analyst-workday in the thin replay | 4.28 | 4.28 | measured | match | `evidence/summary.json` |
| Slide 6, Q&A | Upper bound if cases scale 5x | 21 | 21 | measured | match | `evidence/summary.json` |
| Slide 6, Speaker 4 | Planned checks per analyst per workday | 15 | 15 | assumption | match | `business/assumptions.json` |
| Slide 6, Speaker 4 | Minutes saved per check | 3 | 3 | simulated | match | `business/lookup-times.csv (48 pairs)` |
| Q&A | Minutes per lookup, manual / with the tool | 8.25 / 5.25 | 8.25 / 5.25 | simulated | match | `business/lookup-times.csv` |
| Q&A | Minutes back per analyst per day | 45 | 45 | derived | match | `evidence/summary.json` |
| Slide 6, Speaker 4 | Analyst time freed per year | $54,000 | $54,000 | derived | match | `evidence/summary.json` |
| Slide 6, Speaker 4 | Running cost per year | $28,800 | $28,800 | derived | match | `evidence/summary.json` |
| Slide 10 | Licensed feed / infrastructure / maintenance | $15,600 / $3,600 / $9,600 | $15,600 / $3,600 / $9,600 | derived | match | `evidence/summary.json` |
| Slide 6, Speaker 4 | Freed above running cost | +$25,200 | +$25,200 | derived | match | `evidence/summary.json` |
| Slide 10 | Setup, once | $20,000 | $20,000 | derived | match | `evidence/summary.json` |
| Slide 10, Speaker 5 | Year-one cost | $48,800 | $48,800 | derived | match | `evidence/summary.json` |
| Slide 10, Speaker 5 | Annual budget | $120,000 | $120,000 | assumption | match | `business/assumptions.json` |
| Slide 6, Speaker 4 | First full year with setup | +$5,200 | +$5,200 | derived | match | `evidence/summary.json` |
| Slide 6, Speaker 4 | Break-even, running cost (checks/day) | 8 | 8 | derived | match | `evidence/summary.json` |
| Slide 10, Q&A | Break-even, first year with setup (checks/day) | 13.6 | 13.6 | derived | match | `evidence/summary.json` |
| Q&A | Years of running cost one $11M loss would pay for | more than 200 (382) | more than 200 (382) | derived | match | `evidence/summary.json` |
| Q&A | Seconds per article at 2,500 a day | more than 30 (34) | more than 30 (34) | derived | match | arithmetic: 86,400 s / 2,500 |
| Slide 7, Speaker 4 | Usefulness rating, six simulated analysts | 4.0/5 | 4.0/5 | simulated | match | `business/feedback.csv` |
| Slide 9, Q&A | Historical cases assessed within 48 hours | 15/20 | 15/20 | measured | match | `evidence/summary.json (from operations/results/summary.json)` |
| Slide 8, Speaker 5 | Alert cap per analyst per workday | 30 | 30 | assumption | match | `business/assumptions.json` |
| Speaker 2, case 1 | Claim amount in the bank case | $369 | $369 | source text | match | `evidence/demo/mentions.csv` |
| Speaker 2, case 2 | Customer's share of shipments | 48% | 48% | source text | match | `evidence/demo/mentions.csv` |
