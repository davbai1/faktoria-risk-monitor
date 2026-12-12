# Plan for the first twelve months: metrics, monitoring, roadmap

January to December 2027. The committee funds year one ($48,800 of the $120,000 budget) and the system runs next to manual monitoring until a full quarter shows zero misses. Every step below has a measurable gate; if a gate fails, the rollout stops and the cause is fixed first. The architecture and owners are in [architecture.md](architecture.md); the cost model is in [business/model.md](../business/model.md).

## Metrics

"Today" is what this repository measured; every value comes from a file `python3 verify.py` regenerates. Targets marked *proposed* are ours and need the committee's agreement in January.

| Metric | Definition | Today | Target | How it is measured | Owner |
|---|---|---|---|---|---|
| **Timely alert recall** (primary) | Material events that reached the right borrower's analyst as an alert within 48 hours of the first public report ÷ all material events found by the audit | 66.7% on the blind May holdout (16/24, 95% CI 47–82%); 92.3% and 95.2% on sets release 2.0 was fitted to | **100%** on the March audit, as the committee requires, before any expansion | Quarterly audit of every source and the archive against the ledger; `evaluation/score.py` on each new labelled set | Independent reviewer |
| Signed assessment within 48 hours | Material events with a signed analyst decision within 48 hours ÷ all material events | 15 of 20 historical August events (75%) | 100%, the committee's rule | Journal timestamps in the app: first public report → signature | Head of Credit Risk |
| Alert precision | Alert cases that are material events about the right borrower ÷ all alert cases | 97.6% (80 of 82, August audit) | ≥ 90% every month (*proposed*) | Monthly blind sample of 50 alert cases, labelled without the route, as in `evaluation/audit/` | Risk lead |
| Material reports in the archive | Archived reports that are material ÷ archived reports sampled | 3.3% (2 of 60); one was a real miss | No material **event** whose reports all sit in the archive | Monthly sample of 100 archived reports; each material one is traced to its event | Independent reviewer |
| Alert load | Alerts per analyst per workday | Busiest analyst-day: 5 alerts and 7 cases in all with release 2.0; 4 alerts and 11 cases with release 1; on a feed of one fifth of production | ≤ 30 per analyst every workday (committee cap) | Daily load in the live queue; `operations/replay.py` on any replayed period | Risk technology |
| Real checks | Checks (candidate against the registry, source opened) per analyst per workday | Not measured; the thin replay gives 2.7 cases per analyst-workday with release 2.0 | ≥ 8 in March (break-even for running cost); about 15 by December (the business case) | Count logged in the app once check logging is added (February) | Risk lead |
| Minutes saved per check | Manual minus assisted time for the same check | 3.0 minutes, from 48 simulated paired lookups | Measure with real timings in the January–March pilot | Timed pairs on real checks | Risk lead |
| Workdays without monitoring | Workdays on which a portfolio had no monitoring | 40%, the analysts' estimate in the case | < 10% by December (*proposed*) | Daily queue activity per analyst | Head of Credit Risk |
| Source health | Sources quiet longer than their limit, failing, or without an owner | Shown on the Monitoring page; owners set in `docs/sources.*.json` | 0 unexplained; owner reacts within one workday (*proposed*) | Monitoring page status per source | Source owners |
| Registry freshness | Weekly registry update applied on Monday | Snapshot CSV in this prototype | 100% of Mondays | Registry load log | Risk technology |

## Monitoring

What is watched every day, the threshold, who is told and what they do. The last column says whether the prototype already does it.

| Signal | Threshold | Who is told | What they do | In the prototype |
|---|---|---|---|---|
| A source goes quiet | Newest publication older than its `quiet_after_hours` (default 48 h) | The source owner | Check the feed, log the gap, reconcile the missing interval against the publisher | Yes: Monitoring page, "Quiet · notify owner" |
| A source check fails | Any failed check | The source owner | Fix the connector or contract; articles already received are kept | Yes: "Check failed · notify owner" |
| A source has no owner | Any | Risk lead | Assign an owner and a backup | Yes: "No owner · assign one" |
| An alert or review case passes its deadline unsigned | 48 hours after the first public report | The portfolio analyst and the named backup | Sign or escalate the same day | Partly: the case shows its deadline; a daily overdue list is to build |
| Alert load | Any analyst above 30 alerts in a workday, or above 20 for five days running (*proposed*) | Risk lead | Rebalance portfolios, add a backup; no expansion while it persists | Measured in replays; live counter to build |
| New evidence on a signed case | A new actionable report on the same case | The analyst who signed | Reassess; the earlier decision stays visible | Yes: the case reopens |
| Material report found in the archive sample | Any | Independent reviewer | Open a case for the analyst; root cause goes into the next rules release | Method in `evaluation/audit/`; monthly run to schedule |
| Registry update missed | No update by Monday 12:00 | Risk technology | Load the update; check joins and leavers | To build with the registry API |
| Local model unavailable or its rejections jump | Any outage; rejected share doubles week on week (*proposed*) | Risk technology | The rules keep working alone; check the model and the prompt | Rules fall back automatically; counts in the audit history |
| A new rules release | Every release | Risk lead | Must pass `python3 verify.py` and score on a labelled set it has never seen before it is used | Yes: `verify.py`, holdout method in `evidence/holdout/` |

## Roadmap

| When | What happens | Gate at the end |
|---|---|---|
| **January** | The committee approves definitions for the four open risk types (licence, regulatory restriction, audit opinion, negative coverage) and names an owner and a backup for every source. Setup starts. Release 2.1 fixes the defects the blind holdout found: a printed tax ID treated as foreign when the registry row has none; borrower history for the repeat rule; bankruptcy petitions assessed by petitioner and amount; the bank rule tied to the claimant; match scores written as "99%" or on a 0–100 scale. The local model run is recorded. The January–March pilot starts next to manual monitoring. | Release 2.1 passes `verify.py` and is scored once on a new blind set (the unused 27 July – 2 August window) before it is used. |
| **February** | Registry API with weekly updates, the licensed feed contract, check logging in the app, and the release rules moved into the workspace so analysts work in one product. SSO for analyst sign-in. | Real checks and timings are being recorded for every analyst. |
| **March** | Audit of every monitored source and the archive for the full quarter, counted against the ledger. Real checks counted on the full feed. | **Zero misses and at least 8 checks per analyst per workday.** Any miss means no rollout: fix the rules for that event type and audit again. Fewer than 8 checks means the system does not cover its running cost: rescope or stop. |
| **April–June** | More sources; integration with the credit system for watch and escalation flags; immutable audit retention. Monthly precision and archive samples. | Precision ≥ 90% each month; no material event left only in the archive. |
| **July–September** | Load measured on the full production feed (about 2,500 reports a day). Named backups for the review queue and weekend ownership. | Alert load ≤ 30 per analyst on every workday of the measured period. |
| **October–November** | Readiness review with the committee: recall, precision, load, checks per day and minutes saved on real data. | Checks on the full feed near the planned 15 per analyst per day. |
| **December** | All six analysts use it live on the full feed. Manual monitoring is reduced only for portfolios that passed every gate. | Signed assessment within 48 hours for every material event. |

## Money through the year

Year one costs $48,800: $20,000 of setup in January and February, and $28,800 of running cost, $2,400 a month ($1,300 licensed feed, $300 infrastructure including the local model server, $800 maintenance). The value is time, not cash: at 15 checks per analyst per day the time freed is worth $54,000 a year; the break-even is 8 checks per day for running cost and 13.6 for the first year with setup. Our own replay supports fewer checks than planned, so the March count decides whether the plan holds. No avoided losses are counted.

## What would make us stop

- A miss in the March audit that the next rules release cannot fix and verify on new data.
- Fewer than 8 real checks per analyst per day on the full feed.
- More than 30 alerts per analyst on the full feed with no way to rebalance.
- Precision below 90% for two months in a row.
