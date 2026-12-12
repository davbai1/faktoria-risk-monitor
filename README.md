# Faktoria Risk Monitor

[![verify](https://github.com/davbai1/faktoria-risk-monitor/actions/workflows/verify.yml/badge.svg)](https://github.com/davbai1/faktoria-risk-monitor/actions/workflows/verify.yml)

Case 03 · Team 3 · Product Development · Demo Day

**Reviewing this project?** Start with [REVIEW.md](REVIEW.md): a five-minute tour, one command that reproduces every number, and the [claims ledger](docs/claims.md) that ties each figure from the talk to the file that produces it. The deliverables the case asks for: the proof of concept (below), the [frozen test sets](evidence/README.md), [architecture](docs/architecture.md) and [running cost](business/model.md), and the [plan for the first twelve months](docs/plan-12-months.md) with metrics, monitoring and roadmap.

## Quick start for the evaluating team

Python 3.9 or later, no installation, no internet (on Windows use `py -3` instead of `python3`). From the repository root:

```sh
python3 verify.py
```

Expected: 19 lines starting with `PASS`, the last one `PASS  Claims ledger: every Demo Day number matches the file that produces it (docs/claims.md)`. It regenerates every published table in a temporary folder and stops at the first difference. To see the main numbers yourself:

```sh
python3 evaluation/score.py --release 2.0 --out /tmp/faktoria-quality
python3 evaluation/score.py --release 2.0 --split holdout --out /tmp/faktoria-holdout
python3 evaluation/audit/score.py --out /tmp/faktoria-audit
```

Expected output, line by line: `frozen: 24/26 = 92.3% (target 100%)`, `pilot: 20/21 = 95.2% (target 100%)`, then `holdout: 16/24 = 66.7% (target 100%)`, then `alert precision: 80/82 = 97.6% (95% CI 92%-99%)` and `archive: 2/60 material = 3.3%; about 452 of 13554 archived reports (range 125-1540)`. Then `python3 app.py`, open http://127.0.0.1:8765 and select **Demo replay** for the three demo cases.

Risk Monitor is a workspace for Faktoria Capital's credit analysts. The risk committee wants every serious event about a borrower checked within 48 hours. Risk Monitor links each public report to the right borrower and helps the analyst make a decision on time. An optional local language model, Qwen3 4B running through Ollama (implemented and tested, not yet evaluated), reads articles for events the rules might miss. It only adds what the source text supports: a proposal needs a word-for-word quote from the source and then goes to review. An analyst still signs every decision.

The story in one line: rules find the event, the registry confirms the borrower, the local model looks for what the rules missed, the analyst decides, and the log proves it.

**Words used here.** *Release 1* is the first rules, `risk-rules/1.0.0` in `engine_v1.py` (tags `demo-day-v1.0.0`; `demo-day-v1.1.0` only added case reopening). *Release 2.0* is the current rules, `engine.py`. The *workspace* is the analyst app at `/` (Risk Queue, Article Intake, Borrowers, Monitoring); it has its own extractor and is not what the scores measure. *Demo replay* is the view at `/replay` where the scored rules, alerts and signed decisions run. The *August test set* is 48 labelled reports; the *August workload replay* is all 13,953 August reports; the *pilot* is the January–March 2027 pilot we ask for.

```mermaid
flowchart LR
    A[Court registry, news,<br/>industry channels] --> B[Event extractor<br/>who is the defendant,<br/>debtor, contract party]
    R[(Borrower registry<br/>tax ID, legal name,<br/>city, industry)] --> C
    B --> C{Borrower matching<br/>tax ID, exact legal name,<br/>namesakes kept apart}
    C -- not this borrower<br/>or namesakes --> Z[Searchable archive]
    C -- identity open --> V[Review queue]
    C -- identified --> M{Materiality<br/>committee rules,<br/>repeat rule,<br/>interim test}
    L[Local model, optional<br/>Qwen3 4B via Ollama<br/>quote must be in source] -. only where rules<br/>found nothing .-> V
    M -- material --> AL[Alert, 48-hour clock]
    M -- unsure --> V
    M -- not material --> Z
    AL --> S[Analyst signs<br/>watch or escalate]
    V --> S
    Z -. recovery .-> S
    S --> J[(Audit journal:<br/>who, when, why)]
```

## The problem

Six analysts watch about 900 borrowers. They get 2,500 mentions a day, and 60% are about the wrong company. Analysts estimate that 40% of working days go without monitoring. In one case, warnings went unseen for five weeks, and Faktoria lost $11 million on one borrower. (Faktoria Capital casebook, exhibits 2–3, and the committee requirements.)

Faktoria has already tried three fixes. Keyword email alerts produced about 300 emails a day and were soon ignored. A vendor's media-monitoring dashboard, built for PR departments, could not match mentions to the borrower registry and was dropped after three months. An intern's scraper stopped working when the internship ended. Matching each report to the borrower registry by tax ID and legal name is therefore the core of Risk Monitor. Rules and model settings are versioned, and every news source has a named owner.

When two sources disagree, for example about one bankruptcy filing, the system does not guess. It puts both reports side by side and the analyst decides. Risk Monitor makes the analyst faster; it does not replace them.

## Results

Our metric is strict: a material event counts only if the right borrower got an alert within 48 hours of the first sampled report. The target is 100%.

| | Blind May holdout, 11–31 May 2026 | Frozen test, 1 Jun – 26 Jul | August test set, 3–30 Aug |
|---|---:|---:|---:|
| Material events | 24 | 26 | 21 |
| **Release 2.0** (`engine.py`) | **16 = 66.7%** (95% CI 47–82%) | 24 = 92.3% · in-sample | 20 = 95.2% · in-sample |
| Release 1 (`engine_v1.py`) | 13 = 54.2% | 17 = 65.4% | 11 = 52.4% |
| Alerts on non-material reports, release 2.0 | 1 of 42 | 0 of 20 | 0 of 22 |

**Plan with 66.7%.** Release 2.0 was written after we had read every frozen-test and August miss of release 1, and several of its rules quote those reports ([where each rule came from](results/README.md#where-the-release-20-rules-came-from)). So 24/26 and 20/21 show that the fixes work on the cases they were written for, not how the system does on new data. The holdout does: it was selected by a fixed rule after the release 2.0 code was committed, labelled from a written protocol by two language-model labellers and a language-model adjudicator who never saw the code or the routes, frozen by hash, and scored once. On it, release 2.0 caught three events release 1 missed and lost none; three events are too few to be conclusive (exact McNemar p = 0.25). [Blind check](results/holdout/README.md)

**Precision and the archive.** A second blind audit labelled all 82 alert cases release 2.0 raised in the August workload replay, mixed with 60 archived reports, without showing the labellers what the system did. **80 of 82 alerts are material events about the right borrower (97.6%, 95% CI 92–99%).** In the archive sample, 2 of 60 reports are material, one of them a real miss. Scaled up, about 450 of 13,554 archived August reports (range 125–1,540) may be material, against 80 correct alerts; many may be reprints of events that did reach an analyst, but we cannot yet say how many. When the system alerts it is almost always right; what it misses sits in the archive, which is why the March 2027 audit samples the archive with a zero-miss target. [August audit](results/audit/README.md)

**No event is deleted.** Every miss stays in the review queue or the searchable archive, and an analyst can recover it, as the demo shows. The inputs and labels of every set are pinned by SHA-256; the scorer refuses to run if one changes. [Results and misses](results/README.md) · [Uncertainty](results/intervals.json) · [Evaluation protocol](evaluation/protocol.md) · [Evidence and sampling](evidence/README.md)

## Live demo: three cases, one workflow

Start the app (below), open http://127.0.0.1:8765 and select **Demo replay** in the left menu (`/replay`). The scored rules, alerts, signatures and credit flags run here, so every result can be reproduced exactly.

1. **Bank claim (typical).** Open *A bank sues a monitored borrower* and **Process 1 source**. Quilpel Trade Bank sued our borrower, Quilkestpra Meat LLC; the defendant's tax ID matches the registry. The claim is only $369, but a bank in court is always a signal, so it is an alert. **Place on watch**, type a note, tick *I verified the borrower's identity*, **Sign assessment**. The audit history shows who, when and why.
2. **Contract loss (hard).** Open *Two publications, one contract loss* and **Process 2 sources**. Oktava Market, about 48% of Mirprakor's shipments, will not renew. There is no tax ID: the system finds Mirprakor Harvest JSC by its short name and its city. The second article is a reprint, so both go into one case.
3. **Unpaid wages (recovery).** Open *Two bakeries share a name* and process the anonymous post. Two bakeries in our registry are called Express and the post names no site or tax ID, so the system does not guess: the post goes to the searchable **Intake archive**, and the case says *Identity not confirmed*. **Open inspector follow-up**: the inspector names the Gribalenz bakery (TIN 5170233933), and the reply is already in the note. Tick the identity box, **Delayed wages**, **Escalate to committee**, **Sign assessment**. Nothing is lost; the audit history keeps the full record.

| Case 1 signed: tax ID matched, watch decision in the audit history | Case 3 archived: two bakeries share the name, identity not confirmed |
|---|---|
| ![Bank claim case after signing](docs/img/case-bank-claim-signed.png) | ![Recovery case in the archive](docs/img/case-recovery-archived.png) |

`python3 app.py --check` replays all three cases in a temporary database; inputs and notes are in [the demonstration packet](evidence/demo/scenarios.json).

**What is and is not scored.** Every score in this README describes `engine.py`, which runs in Demo replay and in the evaluation scripts. The workspace at `/` handles intake, borrower search, source comparison and source health with its own extractor, which recognises five risk types (court claims, bankruptcy, asset arrests, wages, contract loss) and not ownership, management, licence, regulatory, audit or negative coverage; moving the release 2.0 rules into it is part of setup. In the evaluated path the feed proposes one candidate borrower per report and the rules confirm or reject it; picking a different namesake when signing is not in this release. The team's earlier demo video (homework 7) shows the same three inputs on release 1.

## Workload and money

In the August workload replay, release 1 turned **13,953 reports into 514 cases** (45 alerts, 469 for review): 27 times less noise. The busiest analyst-day had 11 cases, well under the committee's cap of 30. Release 2.0 routes the same feed into 325 cases (82 alerts, 243 reviews, busiest day 7). The feed was about one fifth of production: about 500 reports a day against 2,500. [Workload replay](operations/README.md)

At full volume we plan for **15 checks per analyst per workday**. A check means checking a candidate borrower against our list and opening its source, not a full credit assessment.

| 6 analysts × 15 checks × 250 days × 3 minutes saved × $48 an hour | USD per year |
|---|---:|
| Analyst time freed | 54,000 |
| Running cost: licensed feed 15,600 + infrastructure 3,600 + maintenance 9,600 | 28,800 |
| Freed above running cost | +25,200 |
| Setup, once | 20,000 |
| **Year one (of the $120,000 budget)** | **48,800** |
| First full year with setup | +5,200 |

Break-even is 8 checks per analyst per day for running costs and 13.6 for the first year with setup. 2027 itself is the test year next to manual monitoring, so it is an investment of $48,800.

**Our own data is weaker than the plan.** Release 2.0's replay opened 2.7 cases per analyst-workday, about 13.5 at five times the volume: both below 15 and below the 13.6 year-one break-even. Checks also come from manual work and the review queue, but only the March 2027 count settles it. The 3 minutes come from 48 simulated paired lookups (8.25 manual, 5.25 with the tool). This is time value, not cash: no headcount cut and no avoided losses are counted; one avoided $11 million loss would cover the running cost for more than two hundred years. [Cost model](business/model.md) · [All presentation numbers](evidence/summary.json)

Six simulated analyst responses rate the queue's usefulness 4.0 out of 5; real feedback is part of the pilot. In the historical log, 15 of 20 August events were assessed within 48 hours.

## Plan and ask

| When | Step |
|---|---|
| January 2027 | The committee approves definitions for all four open risk types. |
| March 2027 | Audit every source and the archive and count real checks. Target: zero misses and at least 8 checks per analyst per day. If March shows misses, no rollout. |
| December 2027 | All six analysts use it live, with at most 30 alerts each per workday. |

Safeguard: every source has an owner, so a feed that goes quiet gets noticed on the Monitoring page. Manual monitoring continues throughout the pilot.

**We ask the committee to approve year one: $48,800 of the $120,000 budget, starting with the January–March 2027 pilot.** [Architecture and release gates](docs/architecture.md)

## Run the product

Python 3.9 or later, standard library only; no account, internet connection or API key. From this folder:

```sh
python3 app.py
```

Open http://127.0.0.1:8765 (on Windows `py -3 app.py`; stop with Ctrl+C). The workspace has **Risk Queue**, **Article Intake**, **Borrowers** and **Monitoring**, and **Demo replay** at the bottom of the left menu.

| Risk Queue (slide 1) | Two sources side by side (slide 3) | Monitoring with source owners |
|---|---|---|
| ![Risk Queue](docs/img/risk-queue.png) | ![Compare sources](docs/img/evidence-compare.png) | ![Monitoring](docs/img/monitoring.png) |

- In **Article Intake**, load the two fictional example reports to see two sources side by side.
- `--sources docs/sources.demo.json` adds the example feed; `docs/sources.example.json` collects public RSS/Atom feeds every 30 minutes. Each source has an `owner` and a `quiet_after_hours` limit (default 48).
- `--db <file>` starts a fresh rehearsal; `--port 8766` if the port is busy; `--borrowers-csv` and `--v2-db` monitor another portfolio ([backend guide](docs/backend-v2.md)).

**Local model** (implemented, not yet evaluated). With [Ollama](https://ollama.com/download) running: `ollama pull qwen3:4b`, then `FAKTORIA_LLM_PROVIDER=ollama python3 app.py`. It runs on loopback only, so articles and the registry stay inside Faktoria and there are no API fees; a 4B model needs about 8 GB of memory, inside the $3,600 infrastructure line. It reads reports where the rules found no event and proposes an event with an exact quote; a proposal is kept only if the quote is in the source and says more than the company's name, otherwise it is rejected and logged. A kept proposal opens a review, never an alert. [Model layer](docs/backend-v2.md)

## Reproduce every number

```sh
python3 verify.py
```

Regenerates every published table for both releases, the holdout, the audit, the presentation figures and the [claims ledger](docs/claims.md), and compares them byte for byte. Individual commands are in [REVIEW.md](REVIEW.md). Release history: [CHANGELOG.md](CHANGELOG.md). Data and production stand-ins: [docs/stand-ins.md](docs/stand-ins.md).
