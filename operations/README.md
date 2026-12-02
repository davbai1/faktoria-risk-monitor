# August replay and historical timing

From the repository root, `python3 operations/replay.py --out /tmp/faktoria-operations` reproduces the three files under `operations/results/`. Python's standard library is sufficient. The replay verifies the code and input digests in `hashes.json` and uses the same SQLite intake, grouping and route escalation as the application. It runs only the August operational analysis.

## Work reaching the six analysts

From 3 to 30 August 2026 inclusive, the case feed included **13,953 unique dated mentions**. After routing and duplicate grouping, **45 cards reached alert** and **469 additional cards remained in review**. A total of 470 cards initially entered review, one of which subsequently reached alert. Counting one notification on first entry to review and one on first entry to alert gives **515 notifications across 514 distinct actionable cards**. A follow-up publication linked to an unchanged card creates no new notification. Here a notification means work appearing in a queue; email or push delivery was not measured.

| Work observed | Total | Mean per analyst per calendar day | Maximum for one analyst on one date | Analyst-days above 6 |
|---|---:|---:|---:|---:|
| First automatic alert for a card | 45 | 0.27 | 4 | 0 |
| First appearance in review | 470 | 2.80 | 10 | 5 |
| First appearance in either queue | 514 | 3.06 | 11 | 10 |
| Notifications, including review-to-alert promotion | 515 | 3.07 | 11 | 10 |

The denominator is 168 calendar analyst-days, including zero-work days. On the 120 Monday-to-Friday analyst-days, mean notifications were 3.41. AN-03 had four new alerts on 25 August. AN-04 received 11 notifications on 24 August. At the mention level, the product assigned 51 alerts, 551 reviews and 13,351 dismissals. A final total of 11,211 cards were dismissed.

The case specifies about 30 alerts per analyst per day and supplies a raw feed thinned to roughly one fifth of production. Its guidance equates this file to about 36 alert slots across six analysts, or 6 per analyst under an even allocation. Strict automatic alerts fit that reference on all 168 analyst-days. Counting review work as well exceeded 6 on 10 analyst-days. Every observed analyst-day was below 30. The source preferentially thinned routine traffic and repeats, so multiplying these card counts by five would not establish production compliance. Observations count arrivals when published, including weekends. The replay does not transfer weekend arrivals to the next shift or measure backlog clearance.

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
