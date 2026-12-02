# Architecture and release gates

The risk committee needs a named analyst, cited source and dated decision for each material event. Today a local operator can demonstrate that path. Automatic coverage still falls short of the committee threshold, so the existing manual monitoring remains in place.

## The path of a report

| Stage | Implementation in this release | Production owner and control |
|---|---|---|
| Source + register | A timestamped CSV packet and versioned borrower register supply text, candidate ID, active period and geography. | Risk technology checks the registry delta weekly, including roughly 30 joins and departures, and records the last good refresh. Each feed owner reconciles expected deliveries and investigates unannounced silence and schema changes. |
| Identity and materiality | engine.py checks the active borrower, tax ID, corroborating name/location, draft event category and exposure. Produces alert, review or dismiss and an explanation. | Credit Risk signs off on definitions and uncertain identities. Reviewers retain the ability to recover an archived mention and correct the event category. |
| Event grouping | store.py keys court records by borrower/event/docket; where no docket is available it uses a normalised headline within seven days. The source ID is idempotent on replay. | Monitor duplicate cards, collisions, changed outcomes on a signed case and repeated claims from different creditors. Quarterly blind review must include archived and previously unlogged material events. |
| Human disposition | The local server shows cited evidence, due time, responsible analyst and a form for a signed decision. New actionable evidence can reopen a signed case on the same docket. The original deadline and signatures remain visible. SQLite commits the new decision and simulated credit flag together. | Add SSO, immutable audit retention, the authenticated credit-system integration, on-call reviewer and weekend queue ownership before production. Distinguish alert latency from human completion latency. |

## Ownership and dates

| Gate | Owner | Target |
|---|---|---|
| January 2027 | Head of Credit Risk and committee | Sign definitions for all four open risk categories. |
| March 2027 | Independent reviewer and risk lead | Reconcile a full quarter of monitored sources with the ledger. Expansion needs zero missed material events on covered sources. Allocate new evaluation data for each model release. |
| December 2027 | Risk technology and the six portfolio owners | Expand across all six production analysts only if no analyst exceeds 30 alerts on any working day in the observed release period; validate signed assessments within 48h as a separate gate. |

The main risk is a silent feed. Assign a feed owner and alert on missed expected deliveries, then check the missing interval against the source. When coverage, staffing or recall is uncertain, keep manual checks active. Track automatic event recall, analyst assessment SLA, work arriving in both queues, backlog age, source freshness and register freshness separately.

[Component cost assumptions and break-even calculation](../business/model.md)
