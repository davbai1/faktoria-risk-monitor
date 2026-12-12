# Architecture and release gates

The risk committee wants every material event about a borrower checked within 48 hours, with a named analyst, a cited source and a dated decision. The story in one line: rules find the event, the registry confirms the borrower, the local model looks for what the rules missed, the analyst decides, and the log proves it. The system makes the analyst faster; it does not replace them. Manual monitoring stays in place until a quarter with zero misses.

## The path of a report

| Stage | Implementation in this release | Production owner and control |
|---|---|---|
| Source and registry | Timestamped course-source CSVs (court registry, news, industry channels) and a versioned borrower registry with tax ID, legal name, industry, location and active dates. The V2 workspace can also collect approved RSS/Atom feeds. | Risk technology loads the registry through the registry API Faktoria's IT already has, including the roughly 30 borrowers who join and leave each week. Every source has an owner; a feed that goes quiet is flagged on the Monitoring page and the owner checks the gap. |
| Event extraction | `engine.py` (risk-rules/2.0.0) reads the event and the party it concerns: the defendant or respondent in a court filing, the debtor, the contract party that loses a customer. A borrower named as the claimant is not a risk event. | Rules are versioned. Each release is scored on new labelled data before use. |
| Borrower matching | Exact tax ID, then the exact registered legal name, then name plus registered location, outlet region or industry. Namesakes are kept apart: when several registry borrowers share a name, a tax ID, site or industry must single one out; otherwise the report stays in the searchable archive. A short name alone goes to review. | Credit Risk resolves uncertain identities in review. Archived reports stay searchable and are sampled by the audit. |
| Local model (optional) | `model_layer.py` asks Qwen3 4B through a local Ollama about reports where the rules found no event. A proposal is kept only if its quote is found in the source text and says more than the company's name; otherwise it is rejected and logged. A kept proposal opens a case for review, never an automatic alert. Identity and materiality still come from the rules. The model runs on loopback only, so articles and the registry stay inside Faktoria. | Runs in the background on an ordinary server with about 8 GB of memory, inside the $3,600 infrastructure line. At 2,500 articles a day it has more than 30 seconds per article. |
| Materiality | Committee rules for defined risk types (court claims, bankruptcy, asset arrests, wages, contract loss, ownership and management change), a repeat rule for a second distinct creditor claim within seven days, and an interim test for the four undefined types (licence, regulatory restriction, audit opinion, negative coverage): alert only if the source states a direct effect on operations or solvency, otherwise review. | The committee approves definitions for the four open risk types in January 2027. |
| Grouping | `store.py` groups court records by borrower, event and docket; without a docket, by a normalised headline within seven days, so a reprint joins the original case. Two sources that contradict each other stay side by side for the analyst. Source IDs are idempotent on replay. | Monitor duplicate cards, collisions and changed outcomes on signed cases. |
| Human decision | The analyst sees the source quote, the matched borrower and the deadline, confirms identity and signs. Watch and escalation always need a signed analyst decision. New actionable evidence reopens a signed case; earlier signatures stay visible. The journal records who decided what, and when. | Add SSO, immutable audit retention, the credit-system integration and named backups for the review queue before production. |

## Ownership and dates

| Gate | Owner | Target |
|---|---|---|
| January 2027 | Head of Credit Risk and the committee | Approve definitions for all four open risk types. Name an owner for each source. |
| March 2027 | Independent reviewer and risk lead | Audit every source and the archive for a full quarter and count real checks on the full feed. Target: zero misses and at least 8 checks per analyst per day. If March shows misses, no rollout: fix the rules for that event type and audit again. |
| December 2027 | Risk technology and the six portfolio owners | All six analysts use it live on the full feed, with at most 30 alerts each per workday, once real checks on the full feed reach about 15 per analyst-day, the planning value behind the business case. The rollout waits for the load measured on the full feed. |

The main operational risk is a silent feed. Every source has an owner, and the Monitoring page flags a source that stops delivering reports. When coverage, staffing or recall is uncertain, keep manual checks active. Track automatic event recall, the analyst assessment time, work arriving in both queues, backlog age, source freshness and registry freshness separately.

[Plan for the first twelve months](plan-12-months.md) · [Cost model and break-even](../business/model.md) · [Results and misses](../results/README.md) · [Workload replay](../operations/README.md) · [Stand-ins](stand-ins.md)
