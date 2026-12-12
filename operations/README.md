# August replay and historical timing

Python's standard library is enough. The replay verifies the code and input digests in `hashes.json` and uses the same SQLite intake, grouping and route escalation as the application. It runs only the August operational analysis. It covers 3 to 30 August 2026, 13,953 unique reports.

## Two replays

| Release | Command | Output |
|---|---|---|
| 1.1 (`risk-rules/1.0.0` baseline) | `python3 operations/replay.py --release 1.1 --out <dir>` | reproduces `operations/results/` |
| 2.0 (`risk-rules/2.0.0`) | `python3 operations/replay.py --release 2.0 --out <dir>` | reproduces `operations/results-2.0/` |

Each output has `summary.json`, `daily-load.csv` and `historical-timing.csv`.

| Measure | Release 1.1 | Release 2.0 |
|---|---:|---:|
| Unique reports | 13,953 | 13,953 |
| Actionable cases | 514 | 325 |
| Alert cases | 45 | 82 |
| Review cases | 469 | 243 |
| Notifications | 515 | 325 |
| Review-to-alert promotions | 1 | 0 |
| Busiest analyst-day | 11 | 7 |
| Analyst-days above the cap of 30 | 0 | 0 |
| Calendar analyst-days / workdays | 168 / 120 | 168 / 120 |

Release 1.1 is the workload figure on deck slide 11: 13,953 reports become 514 cases (45 alert + 469 review) and 515 notices, with one review-to-alert promotion. The busiest analyst-day had 11 cases, well under the cap of 30 per analyst per day. Release 2.0 gives 325 cases (82 alert + 243 review) and a busiest day of 7.

Workload planning uses release 1.1 because it sends more cases to analysts, which is the cautious choice for the 30-alert cap. For the economics it is the higher bound: five times the replay gives about 21 lookups per analyst per day with release 1.1 and about 13.5 with release 2.0. `business/model.md` shows both.

## Work reaching the six analysts (release 1.1)

A case that went from review to alert counts once. One notice is sent on first entry to review and one on first entry to alert, so 515 notices cover 514 cases. A follow-up publication linked to an unchanged card creates no new notice. A notice here means work appearing in a queue. Email or push delivery was not measured.

| Work observed | Total | Mean per analyst per calendar day | Maximum for one analyst on one date | Analyst-days above 6 |
|---|---|---|---|---|
| First automatic alert for a card | 45 | 0.27 | 4 | 0 |
| First appearance in review | 470 | 2.80 | 10 | 5 |
| First appearance in either queue | 514 | 3.06 | 11 | 10 |
| Notifications, including review-to-alert promotion | 515 | 3.07 | 11 | 10 |

The denominator is 168 calendar analyst-days, including zero-work days. On the 120 Monday-to-Friday analyst-days, mean notifications were 3.41. AN-03 had four new alerts on 25 August. AN-04 received 11 notifications on 24 August. At the mention level, release 1.1 assigned 51 alerts, 551 reviews and 13,351 dismissals. A final total of 11,211 cards were dismissed.

Release 2.0 mention routes: 102 alerts, 276 reviews, 13,575 dismissals. Final cards: 82 alert, 243 review, 11,399 dismissed. The mean per analyst per calendar day is 1.93 for all new cases, and 3 analyst-days are above 6. Four release 1.1 alerts are archived by release 2.0: in two the borrower is the claimant, and in two the defendant is a different company.

The case sets the cap at about 30 alerts per analyst per day and supplies a raw feed thinned to roughly one fifth of production. Every observed analyst-day was below 30 in both releases. The feed thinned routine traffic and repeats unevenly, so multiplying these counts by five does not prove compliance at production volume. Observations count arrivals when published, including weekends. The replay does not move weekend arrivals to the next shift or measure backlog clearance.

## Input coverage and exceptions

The full course file has 56,116 rows. Of those, 42,034 fall outside the four weeks, 83 have no timestamp anywhere in the pack and cannot be assigned to any window, and 13,999 raw rows fall within it. Removing 46 exact copies leaves 13,953 unique mentions. Every one went through intake. There were 13,937 records with an active registered candidate and some text; 14 lacked a borrower ID and 2 lacked both headline and snippet. These sets were disjoint. They entered intake with their original empty fields. No provided ID was unknown or inactive on its mention date.

- The adapter only converts 36 day-first timestamps to local ISO before intake. Calendar days and windows use source-local time. No hour offsets were inferred.
- There are 1,984 empty headlines (the feed uses headline-free channel posts) and 16 empty snippets. A row is textless only when both fields are empty. No text was fabricated or removed.
- The 34 percent-sign and 11 bare percentage-scale confidence values pass through exactly as published, as do HTML fragments and source prefixes. Their parsing is a limitation of the frozen application; this replay adds no new matching rules.
- The registry in `evidence` already contains one row per borrower ID and its documented date/exposure normalisation. Processing order is publication timestamp, then mention ID. The packaged raw window retains original input order and duplicate rows so all preparation counts can be reproduced.

`prepare.py` is optional. With the original course pack, `python3 operations/prepare.py /path/to/case-03-faktoria-data --out /tmp/faktoria-source` rebuilds `august-raw.csv.gz`, `historical-actors.csv` and `source-counts.json`. The extractor checks the upstream hashes against the evidence manifest. `daily-load.csv` includes every analyst and date. `summary.json` retains the exact counts and unrounded means.

## Historical assessment timing

Among the separately adjudicated 21 known material pilot events, **15 of 20 (75%)** with unambiguous historical materiality received an affirmative, analyst-attributed assessment within 48 elapsed hours of the first publication in the labelled sample. Five of those 20 waited longer. Event P003 had two historical entries for one claim with conflicting materiality (`no`, then `yes`) and is excluded under this consistency rule. If measured by the first affirmative entry regardless of the conflicting earlier decision, P003 was late and the result would be 15 of 21. The sample gives no assessment latency for unobserved, unlogged material events.

The clock starts at the earliest labelled in-sample mention, which may be later than the earliest publication outside the sample. The stopping record must match the mention and borrower, have a named analyst, and have a dated affirmative decision at or after publication. This counts recognition of materiality and allows a different chosen category or credit action. Source attribution is a field in the course assessment log. There are no digital signatures or prototype user interaction timestamps in that historical source. `historical-timing.csv` traces the source entry IDs, actor, timestamps and exclusions. These observations describe the pre-existing manual log; the prototype's measured alert recall is reported separately.
