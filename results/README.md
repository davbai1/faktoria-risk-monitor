# Benchmark results and error review

**Release 2.0 alerted the right borrower within 48 hours for 24 of 26 material events on the frozen test (92.3%) and 20 of 21 in the August pilot (95.2%).** The target is 100%, so the target is not met yet. No event is deleted: the three misses stay in the review queue. Manual monitoring continues during the January–March 2027 pilot.

| Release | Window in 2026 | Reports | Material reports → distinct events | Timely / missed | Target | Recall | Non-material reports routed to alert |
|---|---|---:|---:|---:|---:|---:|---:|
| risk-rules/2.0.0 · frozen test | 1 June – 26 July | 49 | 29 → 26 | 24 / 2 | 100% | **92.3%** | 0/20 |
| risk-rules/2.0.0 · August pilot | 3–30 August | 48 | 26 → 21 | 20 / 1 | 100% | **95.2%** | 0/22 |
| risk-rules/1.0.0 (release 1.1) · frozen test | 1 June – 26 July | 49 | 29 → 26 | 17 / 9 | 100% | 65.4% | 0/20 |
| risk-rules/1.0.0 (release 1.1) · August pilot | 3–30 August | 48 | 26 → 21 | 11 / 10 | 100% | 52.4% | 0/22 |

The pilot is 2.9 points above the frozen test. The samples differ (21 and 26 events), so this is not a trend. Both results are above 92%. Only 20 and 22 non-material reports were scored, so zero false alerts here cannot establish production precision; the [August audit](audit/README.md) measures it directly (80 of 82 alerts correct).

Release, digests and counts: [scores.json](scores.json). Per-report predictions: [frozen-mentions.csv](frozen-mentions.csv), [pilot-mentions.csv](pilot-mentions.csv). Per-event decisions and hours to the credited alert: [frozen-events.csv](frozen-events.csv), [pilot-events.csv](pilot-events.csv). The first published score is kept unchanged in [release-1.1](release-1.1/).

## What changed from release 1.1 to release 2.0

Release 2.0 recovered 16 events that release 1.1 missed: 7 on the frozen test and 9 in the pilot. Each is counted once, under the change that made it an alert.

| Change in release 2.0 | Frozen / pilot events recovered | Example |
|---|---:|---|
| The extractor reads plain-language events and who is the defendant, the debtor or the contract party | 2 / 3 | F004: "loses its largest customer", 48% of sales. F012: the advance for May "had not arrived", per a complaint to the labour inspectorate. P001, P002, P013: the director is detained; "owes wages to 200 employees"; "owes wages to 500 employees". |
| Severity wording for defined risk types | 2 / 0 | F014: the warehouse built for the contract moves to a shorter working week. F021: control passes to a company registered this year. |
| Borrower matching by exact legal name and tax ID, with namesakes kept apart | 2 / 2 | F005: name plus "logistics company". F023 and P005: the exact registered legal name, with no tax ID. P021: two borrowers are called Perspectiva-Trade; the article says "bakery", which singles out one. |
| Interim test for the four undefined risk types: alert only when the source states a direct effect on operations or solvency | 1 / 3 | F020: licence lost, 60 days to sell remaining stock. P008: production at the only plant stopped for at least three weeks after an inspection. P010: licence revoked, customers already switching. P018: the auditor resigns and the report shows a working capital deficit. |
| Repeat rule: a second court filing from a different creditor within seven days | 0 / 1 | P007: a supplier's claim follows a bank's claim published the previous day. |

The same changes also removed alerts that release 1.1 raised for the wrong reason. On the August workload replay, four release 1.1 alerts are dismissed in release 2.0: in two the borrower is the claimant, not the defendant, and in two the defendant is a different company. See [operations](../operations/README.md).

The local model (Qwen3 4B through Ollama) is a separate, optional layer. It reads only reports where the rules found no event, its proposal counts only if its quote is found in the source, and a kept proposal opens a case for review, never an automatic alert. The scores above are the rules alone and reproduce offline without the model. `python3 evaluation/score.py --model cache` adds a recorded model run once one exists in `results/model-proposals.jsonl`.

## Where the missed events went

Best route reached within 48 hours of the first sampled report, for the correct borrower.

| Best route within 48 hours | Frozen (26 events) | August pilot (21 events) |
|---|---:|---:|
| Automatic alert | 24 | 20 |
| Review only | 2 | 1 |
| Archive only | 0 | 0 |

| Missed event | What the source gives | Where it is now |
|---|---|---|
| F013: the chief executive of Stenvik Household steps down without explanation | A short name only: no tax ID, legal form, location or industry | Review queue, with the source beside the registry card |
| F015: Velkestdor Trade replaces its finance director without explanation | A short name only | Review queue |
| P017: an anonymous channel post says Osttamver was sold to a shell | A one-word name in an anonymous post. The regional paper confirms the sale 56.4 hours later and that report does raise an alert, but after the 48-hour limit | Review queue from the first post; alert from the confirming report |

All three are identity problems, not lost reports. The analyst sees each one in review and can confirm the borrower and sign. The March 2027 audit samples the review queue and the searchable archive for exactly this. [Events behind each count](routing-breakdown.csv)

### What the historical log adds

On the 20 pilot events with an unambiguous historical decision (P003 is excluded because its historical entries disagree), the table compares when release 2.0 raised an alert with when an analyst recorded an affirmative assessment in the course log. Both clocks start at the first sampled report.

| On the same 20 events | Historical assessment within 48h | Historical assessment after 48h |
|---|---:|---:|
| Automatic alert within 48h | 14 | 5 |
| No automatic alert within 48h | 1 | 0 |

Today 15 of these 20 events were assessed within 48 hours. Release 2.0 raised an alert within 48 hours for the five that were assessed late (P004, P010, P014, P015, P016). Whether an analyst actually signs sooner must be measured in the staffed pilot. [Paired events and the excluded record](paired-historical.csv)

`python3 evaluation/trace_outcomes.py --results results --operations operations/results-2.0 --out reproduced/diagnostics` regenerates both tables from the published traces. It reads existing predictions and does no inference.

## Where the release 2.0 rules came from

Release 2.0 was written from the release 1.1 error review below. Most new wording and every new identity rule trace back to a specific missed report, so on these two sets release 2.0 is in-sample. The table makes that visible; the [blind holdout](holdout/README.md) measures what carries over (16 of 24).

| New in `engine.py` | Written from |
|---|---|
| "loses its largest customer", "stops buying" | F004 |
| "advance … had not arrived" | F012 |
| "shorter working week", "built to serve" the contract | F014 |
| "loses licence"; interim effect "days to sell … remaining stock" | F020 |
| "control of … passes to", "little-known", "registered this year", "no track record" | F021 (and P017) |
| "director … detained", "interim head" | P001 |
| "owes wages to … employees", "refused to go out" | P002, P013 |
| production "stopped after … inspection"; interim effects "only plant", "at least N weeks", "removing … from shelves" | P008 |
| interim effect "customers already switching" | P010 |
| "auditor resigns"; interim effects "working capital deficit", "overdue debts" | P018 |
| exact registered legal name verifies identity | P005, F023 |
| industry word separates namesakes ("bakery", "logistics company") | P021, F005 |
| repeat rule: another docket from a different creditor within seven days | P007 |
| "without a cent" (wage wording) | demo case 3 |

## How release 2.0 was developed

The frozen inputs and labels did not change. `evaluation/score.py` checks every evidence file against the SHA-256 digests in `evidence/manifest.json` before scoring, and both releases score the same 26 and 21 events. Release 1.1 still reproduces its published tables byte for byte from `engine_v1.py`.

Release 2.0 was written after the release 1.1 error review below, which names every missed event and its cause. The frozen test and the pilot are therefore no longer blind for release 2.0. **On a blind May holdout of 24 events, selected and labelled after release 2.0 was committed, it alerted for 16 (66.7%); release 1.1 alerted for 13 (54.2%).** That is the number to plan with: [blind check](holdout/README.md). The decisive test is the March 2027 audit of a full quarter of new data, with a zero-miss target.

## Release 1.1 error review (kept for reference)

Release 1.1 missed 9 frozen and 10 pilot events. Language the rules did not recognise: F004, F012, F020; P001, P002, P008, P013, P018. Identity evidence insufficient for an automatic alert: F005, F013, F015, F023; P005, P017, P021. Severity, repeat claims or an undefined risk type: F014, F021; P007, P010. Release 2.0 addresses these causes as shown above; F013, F015 and P017 remain. The original tables and the paired historical comparison are in [release-1.1](release-1.1/).

### A signed case receives new evidence

A new actionable source on the same case returns a signed case to the analyst queue. The original decision and deadline stay visible, and a new signature confirms, changes or clears the local credit flag. Replaying a known source ID, an exact repeat or a recognised truncated republication does not create another assignment. This is covered by [regression cases](../tests/test_reassessment.py).
