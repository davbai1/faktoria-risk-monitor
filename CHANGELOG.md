# Changelog

Newest first. Every release keeps its predecessors reproducible: `python3 verify.py` regenerates the published tables of each one byte for byte.

## Plan for the first twelve months

- `docs/plan-12-months.md`: metrics with definitions, today's measured values and targets; monitoring signals, thresholds, owners and actions; the 2027 roadmap month by month with its gates and stop criteria.
- README quick start for the evaluating team, with the expected output of each command.

## Review package

- `evaluation/intervals.py` writes Wilson intervals, labeller kappas and the exact McNemar test to `results/intervals.json`.
- Claims ledger tags every number by kind; `verify.py` re-runs the audit selection and the intervals.
- `evaluation/labelling/packet.py` rebuilds both labelling packets byte for byte.
- README leads with the blind result, adds a glossary and the team's own weaker workload evidence; the rules' provenance table makes the in-sample fit visible.

## August audit of precision and the archive

- `evaluation/audit/select.py` picks every release 2.0 alert case in the August replay and a fixed hash sample of archived reports, mixed so labellers cannot see the route. Selected and committed before labelling (`09f3d24`).
- Results and method: [results/audit](results/audit/README.md).

## Blind May holdout

- 69 reports from 11–31 May 2026, a window no split had used, selected by a fixed rule (`b967162`), labelled blind to the rules by two language-model labellers and a language-model adjudicator, and frozen by a pinned digest (`46bbb14`) before its single score (`c6b471c`).
- Release 2.0: 16 of 24 material events (66.7%, 95% CI 47–82%). Release 1.1: 13 of 24 (54.2%). [results/holdout](results/holdout/README.md)

## Release 2.0 · risk-rules/2.0.0 (`87ed14d`, review fixes `4dfcd3d`)

- Event extractor reads the defendant, the debtor and the contract party, and plain-language events.
- Borrower matching by exact legal name and tax ID, with namesakes kept apart; a short name alone stays in review; a longer registry name points to that borrower.
- Interim test for the four undefined risk types: alert only on a stated, non-negated effect on operations or solvency.
- Repeat rule: another docket from a different creditor within seven days.
- Local model layer (Qwen3 4B via Ollama, loopback only): a proposal must quote the source and only opens a review. OpenAI and Brave search removed.
- Workspace: menu as on slide 1 with Demo replay; sources move to Monitoring with an owner and a quiet-feed flag; archive search and an open identity panel in the replay view.
- Frozen test 24/26 (92.3%), pilot 20/21 (95.2%). Written after the release 1.1 error review, so these two sets are not blind for it; see the holdout above.
- Economics at the 15-checks plan; every presentation number generated into `evidence/summary.json` and checked by the [claims ledger](docs/claims.md).

## V2 workspace (`54f4cfc` – `75fe1aa`)

- Versioned raw intake, borrower resolution, event extraction, source comparison, analyst reviews and RSS/Atom collection in the `risk_v2` package and the web workspace.

## Release 1.1 · demo-day-v1.1.0 (`024232c`)

- A signed case returns to the queue on new actionable evidence; both decisions stay visible.

## Release 1.0 · demo-day-v1.0.0 (`149c3e6`) and benchmark-lock-v1 (`d9360e6`)

- Rules, labels and evaluation protocol frozen before scoring. Frozen test 17/26 (65.4%), pilot 11/21 (52.4%). Kept byte for byte in `engine_v1.py`.
