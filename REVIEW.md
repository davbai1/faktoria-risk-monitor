# Reviewer's guide

Risk Monitor links public reports about Faktoria Capital's roughly 900 borrowers to the right borrower, routes material events to an analyst within the committee's 48 hours, and records a signed decision. This page is for the person grading the project: what to look at, in what order, and how to check every claim yourself.

## Check everything with one command

```sh
python3 verify.py
```

Standard library only, Python 3.9 or later, about ten seconds. It runs 17 checks and stops at the first difference:

- the three Demo Day cases end to end, including duplicate sources and the signed recovery;
- 194 unit and regression tests;
- every published table, regenerated in a temporary folder and compared byte for byte: release 2.0 and the release 1.1 baseline on the frozen test and the pilot, both August workload replays, the blind May holdout with its pre-registered sensitivity run, and the August precision audit;
- every presentation figure (`evidence/summary.json`);
- the **claims ledger**: 58 numbers said on Demo Day, each recomputed from the file that produces it ([docs/claims.md](docs/claims.md)).

The same checks run on GitHub Actions on Linux (Python 3.9, 3.12, 3.13) and Windows ([.github/workflows/verify.yml](.github/workflows/verify.yml)).

## Five-minute tour

| Minute | Look at | What it shows |
|---|---|---|
| 1 | [README](README.md), section Results | 92.3% and 95.2% on the frozen test and pilot, and why those two sets are not blind for release 2.0 |
| 2 | [Blind May holdout](results/holdout/README.md) | 16 of 24 (66.7%) on data selected and labelled after the code was frozen; every miss explained |
| 3 | [August audit](results/audit/README.md) | 80 of 82 alerts are right (97.6%); what the archive hides |
| 4 | [Claims ledger](docs/claims.md) | each number from the talk, its source file, and the value the code computes today |
| 5 | `python3 app.py`, then **Demo replay** | the three demo cases exactly as presented, with the audit history |

## How we kept ourselves honest

- **Frozen inputs.** Every evidence file is pinned by SHA-256 in `evidence/manifest.json`; the scorer refuses to run if one changes.
- **The old result is kept, not overwritten.** Release 1.1 is byte-identical in `engine_v1.py` and still reproduces its published 17/26 and 11/21.
- **Disclosure.** Release 2.0 was written after the release 1.1 error review named the missed events. The README and the protocol say so, and therefore do not call the frozen test blind for release 2.0.
- **A real blind check, in the right order** (visible in `git log`): the selection rule was committed before labelling (`b967162`), the labels were frozen by a pinned digest before scoring (`46bbb14`), and the holdout was scored once (`c6b471c`). The rules were not changed afterwards. The defects it found are listed for the next release, to be measured on new data.
- **Precision audit, same discipline:** selected (`09f3d24`), labels frozen (`b36594e`), then scored. Labellers never saw what the system did with a report.
- **Two independent labellers per set** with an adjudicator: Cohen's kappa 0.91 (holdout) and 0.96 (audit). Every label and disagreement note is in the repository.
- **Independent code review** of the release 2.0 change found real defects (identity without the borrower's name in the text, one claim counted twice by the repeat rule, model proposals able to raise alerts). They are fixed and covered by tests.

## Numbers at a glance

| Measure | Value | Source |
|---|---|---|
| Recall, frozen test / pilot (not blind for 2.0) | 24/26 = 92.3% · 20/21 = 95.2% | `results/scores.json` |
| Recall, blind May holdout | 16/24 = 66.7% (95% CI 47–82%) | `results/holdout/scores.json` |
| Recall before release 2.0 (release 1.1): frozen / pilot / holdout | 65.4% · 52.4% · 54.2% | `results/release-1.1`, `results/holdout/release-1.1` |
| Alert precision, August | 80/82 = 97.6% (92–99%) | `results/audit/audit.json` |
| August workload: reports → cases | 13,953 → 514 (release 1.1) · 325 (release 2.0) | `operations/results*/summary.json` |
| Economics at 15 checks/analyst/day | $54,000 time value · $28,800 running · $48,800 year one | `evidence/summary.json` |

## Limits we state openly

- The data is the course's synthetic pack; samples are small (21–26 events per set), so intervals are wide.
- Labels for the holdout and the audit were made by language-model labellers following a written protocol, not by people; a human spot check would strengthen them.
- The local model layer (Qwen3 4B via Ollama) is implemented and tested with a stand-in, but has not been run; all scores are the rules alone.
- Timings and survey ratings are simulated; feed prices and engineering costs are planning assumptions.
- The V2 workspace does intake, matching, source comparison and source health; the scored alerting and credit flags run in the replay view.

## Map of the repository

| Path | Contents |
|---|---|
| `engine.py`, `engine_v1.py`, `store.py` | Rules (release 2.0 and the 1.1 baseline), intake, grouping, repeat rule, signed decisions |
| `model_layer.py`, `risk_v2/` | Local model layer; V2 intake, matching, extraction, feeds |
| `app.py`, `views.py`, `workspace*.py` | Web app: V2 workspace and the Demo replay view |
| `evidence/` | Frozen inputs and labels: dev, demo, frozen, pilot, `holdout/`, `audit/` |
| `evaluation/` | Scorer, tracer, claims ledger, holdout and audit scripts, protocol |
| `results/`, `operations/` | Published tables and workload replays |
| `business/` | Cost model and its inputs |
| `docs/` | Architecture, backend, research, claims ledger, screenshots |
| `tests/` | 194 tests |
