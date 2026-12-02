# Benchmark results and error review

**Decision: continue in shadow alongside manual monitoring.** On the final frozen test the prototype alerted the correct borrower within 48 hours for 17 of 26 known material events. On the separate August replay it alerted 11 of 21. Both missed the zero-miss target. No default prevention or live human-assessment SLA is claimed.

| Release | Window in 2026 | Mentions | Material mentions → distinct events | Timely / late or missed | Target | Recall | Nonmaterial control mentions routed to alert |
|---|---|---:|---:|---:|---:|---:|---:|
| risk-rules/1.0.0 · evidence v1 · frozen | 1 June – 26 July | 49 | 29 → 26 | 17 / 9 | 100% | 65.4% | 0/20 |
| risk-rules/1.0.0 · evidence v1 · simulated pilot | 3–30 August | 48 | 26 → 21 | 11 / 10 | 100% | 52.4% | 0/22 |

Model version and full SHA-256, data release, thresholds and counts are in [scores.json](scores.json). The scored input packets enrich risk events and hard negatives. Zero alarms on a small control group cannot establish production precision. Small denominators and case mix limit inference about a trend. Court claim recall moved from 7/7 to 4/6. The test included one material event from an undefined category; the pilot included three (licence, restriction and audit). None reached an automatic alert.

## What failed and how it is handled

Each missed event is assigned once to its primary failure below. The source-level tables preserve the system's reason on each publication, including later sources. The examples below are actual misses from the locked release.

| Primary cause | Frozen / pilot misses | Example and operational response |
|---|---:|---|
| The source describes the risk in language the rules do not recognize | 3 / 5 | F004 reports that a major customer “stops buying”; the original and the reprint are archived. P002 quantifies wage arrears in an inspector report. Archive retention preserves both cases for retrospective sampling. The live failure demonstration shows signed recovery after outside confirmation. Add independently collected examples to the next development release. |
| Identity evidence is insufficient to raise an automatic alert before the deadline | 4 / 3 | P005 prints a legal name on a material claim but lacks sufficient identity fields under the rule. P017 begins as a rumour and corroboration only arrives after 48 hours. These inputs go to review. The analyst sees the source and borrower register side by side and must confirm identity before a credit flag is recorded. Confirm aliases and staff the queue. |
| The rules do not resolve severity, repeated claims or an open taxonomy definition | 2 / 2 | F014 reports a shortened working week after losing a customer without giving its share of sales. P007 follows a different creditor claim in the same week; the rules do not combine the two claims as a severity signal. P010 is reviewed under the open licence category. The review queue keeps the evidence and accepts a signed escalation. Seek committee approval for materiality definitions and validate borrower-history rules on new data. |

Language: F004, F012, F020; P001, P002, P008, P013, P018. Identity: F005, F013, F015, F023; P005, P017, P021. Severity and history: F014, F021; P007, P010. The controls above were already present in the frozen release; the suggested model changes remain future work.

The risk of a signed case receiving a substantively different follow-up, and the risk that a feed stops before an alert exists, also require operational ownership. A same-docket follow-up can attach to an already signed card; the prototype does not independently mandate a new sign-off. The rollout plan assigns feed reconciliation and assessment checks before expanding.

[Source predictions on the frozen test](frozen-mentions.csv) · [Event decisions on the frozen test](frozen-events.csv) · [Source predictions on the pilot](pilot-mentions.csv) · [Event decisions on the pilot](pilot-events.csv)
