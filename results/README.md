# Benchmark results and error review

**Decision: continue in shadow alongside manual monitoring.** On the final frozen test the prototype alerted the correct borrower within 48 hours for 17 of 26 known material events. On the separate August replay it alerted 11 of 21. Both missed the zero-miss target. No default prevention or live human-assessment SLA is claimed.

| Release | Window in 2026 | Mentions | Material mentions → distinct events | Timely / late or missed | Target | Recall | Nonmaterial control mentions routed to alert |
|---|---|---:|---:|---:|---:|---:|---:|
| risk-rules/1.0.0 · evidence v1 · frozen | 1 June – 26 July | 49 | 29 → 26 | 17 / 9 | 100% | 65.4% | 0/20 |
| risk-rules/1.0.0 · evidence v1 · simulated pilot | 3–30 August | 48 | 26 → 21 | 11 / 10 | 100% | 52.4% | 0/22 |

Model version and full SHA-256, data release, thresholds and counts are in [scores.json](scores.json). The scored input packets enrich risk events and hard negatives. Zero alarms on a small control group cannot establish production precision. Small denominators and case mix limit inference about a trend. Court claim recall moved from 7/7 to 4/6. The test included one material event from an undefined category; the pilot included three (licence, restriction and audit). None reached an automatic alert.

## Where the missed events went

This post-release diagnostic counts the best route reached by each known material event within 48 hours of its first sampled mention. The borrower must match. “Review only” means an analyst could see a candidate in the queue. “Archive only” means all eligible publications were screened out. The original automated score stays fixed.

| Best route within 48 hours | Frozen (26 events) | August pilot (21 events) |
|---|---:|---:|
| Automatic alert | 17 | 11 |
| Review only | 6 | 5 |
| Archive only | 3 | 5 |

Five of the ten pilot misses reached manual review. Five more required someone to search the archive or another source. Assign a reviewer and backup to the queue, then reconcile raw publications against the ledger independently so archived items can be sampled. [Events behind each count](routing-breakdown.csv)

### What the historical log adds

We can pair 20 of the 21 known pilot events with an unambiguous historical materiality decision. The table compares **when the prototype would have raised an alert** with **when an analyst actually recorded an affirmative assessment in the supplied case log**. Both clocks start at the first sampled mention. P003 is excluded because its historical entries disagree on materiality.

| On the same 20 events | Historical assessment within 48h | Historical assessment after 48h |
|---|---:|---:|
| Automatic alert within 48h | 6 | 4 |
| No automatic alert within 48h | 9 | 1 |

Four events produced an automatic signal within 48 hours while the historical assessment arrived later. Nine were assessed in time even though the automatic lane missed them. An alert might have given a reviewer an earlier opportunity to act on those four. A prospective, staffed pilot must measure whether anyone actually signs sooner. [Paired events and the excluded record](paired-historical.csv)

Run `python3 evaluation/trace_outcomes.py --out reproduced/diagnostics` from the repository root to regenerate both tables from the published event, mention and historical timing traces. This calculation reads existing predictions; it performs no inference or tuning.

## What failed and how it is handled

Each missed event is assigned once to its primary failure below. The source-level tables preserve the system's reason on each publication, including later sources. The examples below are actual misses from the locked release.

| Primary cause | Frozen / pilot misses | Example and operational response |
|---|---:|---|
| The source describes the risk in language the rules do not recognize | 3 / 5 | F004 reports that a major customer “stops buying”; the original and the reprint are archived. P002 quantifies wage arrears in an inspector report. Archive retention preserves both cases for retrospective sampling. The live failure demonstration shows signed recovery after outside confirmation. Add independently collected examples to the next development release. |
| Identity evidence is insufficient to raise an automatic alert before the deadline | 4 / 3 | P005 prints a legal name on a material claim but lacks sufficient identity fields under the rule. P017 begins as a rumour and corroboration only arrives after 48 hours. These inputs go to review. The analyst sees the source and borrower register side by side and must confirm identity before a credit flag is recorded. Confirm aliases and staff the queue. |
| The rules do not resolve severity, repeated claims or an open taxonomy definition | 2 / 2 | F014 reports a shortened working week after losing a customer without giving its share of sales. P007 follows a different creditor claim in the same week; the rules do not combine the two claims as a severity signal. P010 is reviewed under the open licence category. The review queue keeps the evidence and accepts a signed escalation. Seek committee approval for materiality definitions and validate borrower-history rules on new data. |

Language: F004, F012, F020; P001, P002, P008, P013, P018. Identity: F005, F013, F015, F023; P005, P017, P021. Severity and history: F014, F021; P007, P010. The controls above were already present in the frozen release; the suggested model changes remain future work.

### A signed case receives new evidence

In application release 1.1, a new actionable source on the same case can return a signed case to the analyst queue. The original decision and deadline stay visible. A new signature confirms, changes or clears the local credit flag. Replaying a known source ID, an exact repeat or a recognised truncated republication does not create another assignment. Substantively similar reports with different wording may still need a human check. This change affects the operator after a decision and is covered by [regression cases](../tests/test_reassessment.py). The archived August replay contains no simulated analyst dispositions; human reassessments earn no automatic detection credit.

[Source predictions on the frozen test](frozen-mentions.csv) · [Event decisions on the frozen test](frozen-events.csv) · [Source predictions on the pilot](pilot-mentions.csv) · [Event decisions on the pilot](pilot-events.csv)
