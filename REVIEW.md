# Reviewer's guide

Risk Monitor links public reports about Faktoria Capital's roughly 900 borrowers to the right borrower, routes material events to an analyst within the committee's 48 hours, and records a signed decision. This page is for the person grading the project: what to look at, in what order, and how to check every claim yourself.

## Check everything with one command

```sh
python3 verify.py
```

Standard library only, Python 3.9 or later, about ten seconds. It runs 19 checks and stops at the first difference:

- the three Demo Day cases end to end, including duplicate sources and the signed recovery;
- 202 unit and regression tests, including the evaluation code itself (one-to-one crediting, the inclusive 48-hour clock, intervals);
- every published table, regenerated in a temporary folder and compared byte for byte: both releases on the frozen test and the August test set, both August workload replays, the blind May holdout with its pre-registered sensitivity run, the August audit sample and its scores, and the uncertainty file (`results/intervals.json`);
- every presentation figure (`evidence/summary.json`);
- the **claims ledger**: 61 numbers from the talk, the deck and this repository, each recomputed from the file that produces it and tagged by kind (36 measured, 12 derived, 5 assumptions, 3 simulated, 2 checked in source text, 3 case facts) ([docs/claims.md](docs/claims.md)).

The workflow in [.github/workflows/verify.yml](.github/workflows/verify.yml) runs the same checks on Linux (Python 3.9, 3.12, 3.13) and Windows.

## Five-minute tour

| Minute | Look at | What it shows |
|---|---|---|
| 1 | [README](README.md), section Results | The blind result first (16 of 24, 66.7%), and why 92.3% and 95.2% are in-sample for release 2.0 |
| 2 | [Blind May holdout](results/holdout/README.md) | How it was selected, labelled, frozen and scored once; every miss explained |
| 3 | [August audit](results/audit/README.md) | 80 of 82 alerts are right (97.6%); what the archive hides |
| 4 | [Where the rules came from](results/README.md#where-the-release-20-rules-came-from) and the [claims ledger](docs/claims.md) | Which miss each new rule was written from; each number from the talk and the value the code computes today |
| 5 | `python3 app.py`, then **Demo replay**; then the [12-month plan](docs/plan-12-months.md) | The three demo cases exactly as presented, with the audit history; metrics with today's values, monitoring thresholds and the 2027 roadmap with its gates |

## How we kept ourselves honest

- **Frozen inputs.** Every evidence file is pinned by SHA-256 in a manifest; the scorer refuses to run if one changes. The pins live in the scripts, so they catch accidental drift; deliberate edits would show in the git history of those constants (`DATA_DIGEST` unchanged since `d9360e6`, `HOLDOUT_DIGEST` since `46bbb14`).
- **The old result is kept.** Release 1 is byte-identical in `engine_v1.py` and still reproduces its published 17/26 and 11/21; its tables match the files in tag `demo-day-v1.1.0`.
- **The fit is visible.** Release 2.0 was written from the release 1 error review. The README calls the frozen and August scores in-sample, and [a table](results/README.md#where-the-release-20-rules-came-from) names the miss behind each new rule.
- **A blind check, in order** (local commit order, by one author on 12 Dec 2026): selection rule committed before labelling (`b967162`), labels frozen with a pinned digest before scoring (`46bbb14`), scored once (`c6b471c`). `engine.py` and `store.py` have not changed since `4dfcd3d`, before the holdout. The defects it found are listed for the next release, to be measured on new data, not on this holdout.
- **Precision audit:** sample committed before labelling (`09f3d24`), labels and manifest committed before any score was computed (`b36594e`), scored afterwards (`60f408b`). `verify.py` re-runs the selection from release 2.0's routing and compares the sample byte for byte. Labellers never saw what the system did with a report.
- **Labelling.** Both sets were labelled from a written protocol by two language-model labellers working independently and a language-model adjudicator, none of which saw the code or the routes. Agreement on materiality: Cohen's kappa 0.91 (holdout) and 0.96 (audit). The protocol follows the committee's taxonomy, the same source the rules follow, so the labellers are blind to the code but not independent of the taxonomy. Every label, disagreement and the packet builder (`evaluation/labelling/packet.py`, which rebuilds both packets byte for byte) are in the repository.
- **Independent code review** of the release 2.0 change found real defects (identity without the borrower's name in the text, one claim counted twice by the repeat rule, model proposals able to raise alerts). They were fixed and covered by tests before the holdout.

## Numbers at a glance

| Measure | Value | Source |
|---|---|---|
| Recall, blind May holdout | 16/24 = 66.7% (95% CI 47–82%); release 1: 13/24 | `results/holdout/`, `results/intervals.json` |
| Recall, frozen test / August test set (in-sample for 2.0) | 24/26 = 92.3% · 20/21 = 95.2%; release 1: 65.4% · 52.4% | `results/scores.json`, `results/release-1.1/` |
| Alert precision, August | 80/82 = 97.6% (92–99%) | `results/audit/audit.json` |
| Material reports in the August archive | 2 of 60 sampled; scaled, about 450 of 13,554 (125–1,540) | `results/audit/audit.json` |
| August workload: reports → cases | 13,953 → 514 (release 1) · 325 (release 2.0) | `operations/results*/summary.json` |
| Checks per analyst-workday on the thin feed | 4.28 (release 1) · 2.71 (release 2.0); plan 15, break-even 8 / 13.6 | `evidence/summary.json` |
| Economics at 15 checks/analyst/day | $54,000 time value · $28,800 running · $48,800 year one | `evidence/summary.json` |

## Limits we state openly

- The data is the course's synthetic pack; samples are small (21–26 events per set), so intervals are wide.
- Holdout and audit labels come from language-model labellers following a written protocol, not from people; a human spot check would strengthen them.
- The local model layer (Qwen3 4B via Ollama) is implemented and tested with a stand-in, but has not been run; all scores are the rules alone.
- Our own replay supports fewer checks per day than the 15 we plan for; timings and survey ratings are simulated; feed prices and engineering costs are planning assumptions.
- The workspace uses its own extractor (five risk types) and does not route by materiality; the scored rules run in Demo replay. Signing cannot yet move a case to a different namesake.
- Known defects for the next release, not fixed so the holdout stays a fair test: a printed tax ID counts as foreign when the registry row has none; small-creditor bankruptcy petitions always alert; the bank rule fires on any mention of "bank"; match scores written as "99%" or on a 0–100 scale are misread.
- This work arrives as pull request #2 (branch `demo-day-v2`); until it is merged, the main branch and the CI badge on GitHub show the earlier version.

## Map of the repository

| Path | Contents |
|---|---|
| `engine.py`, `engine_v1.py`, `store.py` | Rules (release 2.0 and release 1), intake, grouping, repeat rule, signed decisions |
| `model_layer.py`, `risk_v2/` | Local model layer; workspace intake, matching, extraction, feeds |
| `app.py`, `views.py`, `workspace*.py` | Web app: the workspace and the Demo replay view |
| `evidence/` | Frozen inputs and labels: dev, demo, frozen, pilot, `holdout/`, `audit/` |
| `evaluation/` | Scorer, tracer, claims ledger, intervals, holdout, audit and labelling scripts, protocol |
| `results/`, `operations/` | Published tables and workload replays |
| `business/` | Cost model and its inputs |
| `docs/` | Architecture, backend, stand-ins, research (in Russian), claims ledger, screenshots |
| `tests/` | 202 tests |
