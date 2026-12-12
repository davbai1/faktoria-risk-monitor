# Faktoria Risk Monitor

[![verify](https://github.com/davbai1/faktoria-risk-monitor/actions/workflows/verify.yml/badge.svg)](https://github.com/davbai1/faktoria-risk-monitor/actions/workflows/verify.yml)

Case 03 · Team 3 · Product Development · Demo Day

**Reviewing this project?** Start with [REVIEW.md](REVIEW.md): a five-minute tour, one command that reproduces every number, and the [claims ledger](docs/claims.md) that ties each figure from the talk to the file that produces it.

Risk Monitor is a workspace for Faktoria Capital's credit analysts. The risk committee wants every serious event about a borrower checked within 48 hours. Risk Monitor links each public report to the right borrower and helps the analyst make a decision on time. An optional local language model, Qwen3 4B running through Ollama, reads articles for events the rules might miss. It only adds what the source text supports: a proposal needs a word-for-word quote from the source and then goes to review. An analyst still signs every decision.

The story in one line: rules find the event, the registry confirms the borrower, the local model looks for what the rules missed, the analyst decides, and the log proves it.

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

Faktoria has already tried three fixes. Keyword email alerts produced about 300 emails a day and were soon ignored. A vendor's media-monitoring dashboard, built for PR departments, could not match mentions to the borrower registry and was dropped after three months. An intern's scraper stopped working when the internship ended. Matching each report to the borrower registry by tax ID and legal name is therefore the core of Risk Monitor, and every rule, source and model setting is versioned with a named owner.

When two sources disagree, for example about one bankruptcy filing, the system does not guess. It puts both reports side by side and the analyst decides. Risk Monitor makes the analyst faster; it does not replace them.

## Results

Our metric is strict: a material event counts only if the right borrower got an alert within 48 hours of the first sampled report. The target is 100%.

| Release | Frozen test, 1 Jun – 26 Jul 2026, 49 reports | August pilot replay, 3–30 Aug 2026, 48 reports | Alerts on non-material reports |
|---|---:|---:|---:|
| **risk-rules/2.0.0 (current)** | **24 of 26 events = 92.3%** (95% CI 76–98%) | **20 of 21 events = 95.2%** (77–99%) | 0 of 20 · 0 of 22 |
| risk-rules/1.0.0 (release 1.1, first published score) | 17 of 26 = 65.4% | 11 of 21 = 52.4% | 0 of 20 · 0 of 22 |

The pilot replayed four weeks of the course feed across all six analyst portfolios and 37 borrowers. It scored 2.9 points above the frozen test. The samples are small (21 and 26 events), so we do not promise 95% in production, and the control groups are small too.

**No event is deleted.** The three misses all stay in the review queue: two test events where the source gives only a short company name (F013, F015), and one anonymous rumour in the pilot that the regional paper confirmed 56 hours later (P017). An analyst can confirm and sign each one. Anything without an alert stays in review or in the searchable archive.

**What changed from release 1.1 to 2.0.** A wider extractor that reads who is the defendant, the debtor or the contract party, and recognises plain-language events ("loses its largest customer", "owes wages to 200 employees"). Borrower matching by exact legal name and tax ID, with namesakes kept apart. An interim test for the four risk types without an approved definition: alert only when the source states a direct effect on operations or solvency. And a repeat rule for a second creditor claim within seven days. The scores above are these rules alone; they reproduce offline without the model. The model can only add events to reports where the rules found none; its quote must be in the source, and its additions go to review, never to an automatic alert.

The inputs and labels are frozen and unchanged: the scorer checks every evidence file against `evidence/manifest.json` before it runs. Release 2.0 was written after the release 1.1 error review, which lists every missed event, so these two sets are not blind for release 2.0.

**Blind check.** After release 2.0 was committed, we selected every assessment-backed report from 11–31 May 2026 (dates no split had used), had it labelled by two independent labellers who never saw the rules, froze the labels by hash, and scored it once. On those 24 material events release 2.0 alerted for **16 (66.7%, 95% CI 47–82%)** and release 1.1 for 13 (54.2%). So release 2.0 is better on new data, but 92–95% does not carry over yet: two misses needed borrower history the sample lacks, three used risk wording the rules do not know, one was a registry record without a tax ID. This is why the March 2027 audit has a zero-miss target before any rollout. [Blind check](results/holdout/README.md)

**Precision and the archive.** A second blind audit labelled all 82 alert cases release 2.0 raises in August, mixed with 60 archived reports, without showing the labellers the route. **80 of 82 alerts are material events about the right borrower (97.6%, 95% CI 92–99%).** In the archive sample, 2 of 60 reports are material; one of them is a real miss ("banned from supplying schools and hospitals"). So when the system alerts, it is almost always right; what it misses sits in the archive, which is why the March audit samples it. [August audit](results/audit/README.md)

[Results, misses and the change log](results/README.md) · [Evaluation protocol](evaluation/protocol.md) · [Evidence and sampling](evidence/README.md)

## Live demo: three cases, one workflow

Start the app (see below), open http://127.0.0.1:8765 and select **Demo replay** in the left menu (the replay view at `/replay`). The demo cases run in the replay view so that every result can be reproduced exactly: the scored rules, alerts, signatures and credit flags live here (`engine.py` and `store.py`). The V2 workspace handles intake, borrower search, source comparison and source health and records reviews; it does not yet route by materiality or set credit flags, and moving the release 2.0 rules into it is part of setup. The HW7 recording uses the same three inputs, recorded with release 1.1.

1. **Bank claim (typical).** Under *Source replay*, open *A bank sues a monitored borrower* and select **Process 1 source**; the case opens. Quilpel Trade Bank sued our borrower, Quilkestpra Meat LLC. The defendant's tax ID matches the registry, so it is the right company. The claim is only $369, but a bank in court is always a signal, so the case is an alert. Choose **Place on watch**, type a note, tick *I verified the borrower's identity* and **Sign assessment**. The audit history shows who, when and why.
2. **Contract loss (hard).** Back in **Demo replay**, open *Two publications, one contract loss* and select **Process 2 sources**. Two articles say Oktava Market, Mirprakor's biggest customer with about 48% of its shipments, will not renew. There is no tax ID: the system finds Mirprakor Harvest JSC by its short name and its city, Novbalico. The second article is a reprint, so both reports go into one case.
3. **Unpaid wages (recovery).** Open *Two bakeries share a name*, process the anonymous post, then go back to **Demo replay** → **Intake archive** (the search box finds it by borrower, event or source text). A worker says a bakery called Express does not pay wages. Two bakeries in our registry share that name, and the post names no site or tax ID, so the system does not guess: it keeps the post in the searchable archive, and the case page says *Identity not confirmed* and lists both bakeries. Select **Open inspector follow-up**: the labour inspector names the Gribalenz bakery, Express LLC, TIN 5170233933; the reply is already in the assessment note. Tick the identity box, choose **Delayed wages** and **Escalate to committee**, and **Sign assessment**. The analyst reopens it in one step, nothing is lost, and the audit history keeps the full record.

| Case 1 signed: tax ID matched, watch decision in the audit history | Case 3 archived: two bakeries share the name, identity not confirmed |
|---|---|
| ![Bank claim case after signing](docs/img/case-bank-claim-signed.png) | ![Recovery case in the archive](docs/img/case-recovery-archived.png) |

The exact input IDs, order and notes are in [the demonstration packet](evidence/demo/scenarios.json). `python3 app.py --check` replays all three cases, duplicate handling and the signed recovery in a temporary database.

## Workload and money

In the August replay the system turned **13,953 reports into 514 cases**: 45 alerts and 469 cases for review, 27 times less noise. The busiest analyst-day had 11 cases, well under the committee's cap of 30 alerts per analyst. That workload figure comes from release 1.1, which sends more work to analysts, so it is the cautious figure for the cap; release 2.0 routes the same feed into 325 cases (82 alerts, 243 reviews, busiest analyst-day 7). The replay was about one fifth of the real volume: about 500 reports a day against 2,500 in the case. [Workload replay](operations/README.md)

At full volume we plan for **15 checks per analyst per workday**. A check means checking a candidate borrower against our list and opening its source; it is not a full credit assessment. 15 is a planning value; in March 2027 we count real checks on the full feed.

| In one line: 6 analysts × 15 checks × 250 days × 3 minutes saved × $48 an hour | USD per year |
|---|---:|
| Analyst time freed | 54,000 |
| Running cost: licensed feed 15,600 + infrastructure 3,600 + maintenance 9,600 | 28,800 |
| Freed above running cost | +25,200 |
| Setup, once | 20,000 |
| **Year one (of the $120,000 budget)** | **48,800** |
| First full year with setup | +5,200 |

2027 itself is the test year, next to manual monitoring, so it is an investment of $48,800. A full year at 15 checks frees $25,200 more than the running cost; +$5,200 is such a year if it also carries the one-off setup.

Break-even is 8 checks per analyst per day for running costs and 13.6 for the first year with setup. The 3 minutes come from 48 simulated paired lookups: 8.25 minutes manually, 5.25 with the tool. This is time value, not cash: no headcount cut and no avoided losses are counted. One avoided loss like the $11 million case would pay for the system for more than two hundred years. [Cost model](business/model.md) · [All presentation numbers](evidence/summary.json)

In our simulated pilot survey, six analysts rated the queue's usefulness **4.0 out of 5**: "The tax ID is right beside the claim." (Analyst 01), "I can see who signed the decision." (Analyst 04). Real analyst feedback is part of the January–March pilot. In the historical log, 15 of 20 August events were assessed within 48 hours.

## Plan and ask

| When | Step |
|---|---|
| January 2027 | The committee approves definitions for all four open risk types. |
| March 2027 | Audit every source and the archive and count real checks. Target: zero misses and at least 8 checks per analyst per day. |
| December 2027 | All six analysts use it live, with at most 30 alerts each per workday. |

Safeguard: every source has an owner, so a feed that goes quiet gets noticed. The Monitoring page shows each source's owner and flags a quiet or failing feed. Manual monitoring continues throughout the pilot.

**We ask the committee to approve year one: $48,800 of the $120,000 budget, starting with the January–March 2027 pilot.** [Architecture and release gates](docs/architecture.md)

## Run the product

Use Python 3.9 or later with its standard SQLite module. No account, internet connection, package installation or API key is needed. From the folder with this README:

```sh
python3 app.py
```

Open http://127.0.0.1:8765. The workspace has **Risk Queue**, **Article Intake**, **Borrowers** and **Monitoring**, and **Demo replay** at the bottom of the left menu.

| Risk Queue (slide 1) | Two sources side by side (slide 3) | Monitoring with source owners |
|---|---|---|
| ![Risk Queue](docs/img/risk-queue.png) | ![Compare sources](docs/img/evidence-compare.png) | ![Monitoring](docs/img/monitoring.png) | On Windows use `py -3 app.py`. Stop the server with Ctrl+C.

- The queue starts empty. In **Article Intake**, load and process the two fictional example reports, then open either observation to compare the sources side by side and record a review.
- For a fresh rehearsal use a new database filename: `python3 app.py --db rehearsal-02.sqlite3`. `--v2-db` selects the workspace database; see the [V2 backend guide](docs/backend-v2.md) for migrations. If the port is busy, add `--port 8766`.
- `python3 app.py --sources docs/sources.demo.json` adds the demo feed; `docs/sources.example.json` collects public RSS/Atom feeds every 30 minutes while the app runs. Each source has an `owner` and a `quiet_after_hours` limit (default 48); **Monitoring** shows its schedule, last delivery and status, and flags a quiet or failing source for its owner. `--poll-once` checks the sources once from a scheduled job.
- To monitor another portfolio, pass `--borrowers-csv /path/to/borrowers.csv` with the same columns as [the sample registry](evidence/borrowers.csv), and a dedicated `--v2-db` file.

### Turn on the local model

With [Ollama](https://ollama.com/download) running on the same machine:

```sh
ollama pull qwen3:4b
FAKTORIA_LLM_PROVIDER=ollama FAKTORIA_LLM_MODEL=qwen3:4b python3 app.py --db model-rehearsal.sqlite3
```

The model runs on loopback only, so articles and the registry stay inside Faktoria and there are no API fees. A 4B model needs about 8 GB of memory, inside the $3,600 infrastructure line, and runs in the background: at 2,500 articles a day it has more than 30 seconds per article. It reads reports where the rules found no event and proposes an event type with an exact quote. A proposal is kept only if the quote is found in the source and says more than the company's name; otherwise it is rejected and logged in the audit history. A kept proposal opens a case for review, never an automatic alert. Identity and materiality are still decided by the rules, and watch or escalation always needs a signed analyst decision. The speed is arithmetic, not yet measured; the recorded run will measure it. [Model layer details](docs/backend-v2.md)

## Reproduce every number

```sh
python3 verify.py
```

`verify.py` runs the demo check and the unit tests, then regenerates every published table for release 2.0 and the release 1.1 baseline in a temporary folder and compares them byte for byte, together with `evidence/summary.json`. To regenerate tables one at a time:

```sh
python3 evaluation/score.py --release 2.0 --out reproduced/quality
python3 evaluation/score.py --release 1.1 --out reproduced/quality-1.1
python3 operations/replay.py --release 1.1 --out reproduced/operations
python3 operations/replay.py --release 2.0 --out reproduced/operations-2.0
python3 evaluation/trace_outcomes.py --results results --operations operations/results-2.0 --out reproduced/diagnostics
python3 business/calculate.py --out reproduced/summary.json
python3 evaluation/score.py --release 2.0 --split holdout --out reproduced/holdout
python3 evaluation/holdout/sensitivity.py --results reproduced/holdout --out reproduced/holdout
```

`python3 evaluation/score.py --release 2.0 --model ollama --out <dir>` scores the rules plus the model's checked additions on a machine with Ollama and records every proposal; `--model cache` replays a recorded run from `results/model-proposals.jsonl` (none is recorded yet).

## Releases, data and stand-ins

The current rules are **risk-rules/2.0.0** in `engine.py`. The first evaluated rules, **risk-rules/1.0.0**, are kept byte for byte in `engine_v1.py` (SHA-256 starts with `7a6a9d1ad5ad`); tags `benchmark-lock-v1`, `demo-day-v1.0.0` and `demo-day-v1.1.0` mark the earlier releases. The data version is **faktoria-evidence-2026-12-02-v1**. The rules use source text, tax ID, legal name, location, industry, active dates, exposure and the draft risk rules. They never read answer keys. All evaluation inputs, labels, exclusions, source IDs and SHA-256 hashes are included. [Sampling and provenance](evidence/README.md) · [Data manifest](evidence/manifest.json)

| Production component or measurement | What this release uses |
|---|---|
| Registry API and weekly updates | A versioned CSV with 1,426 distinct borrower IDs across the course window, including historical active dates. In production it reads the registry API that Faktoria's IT already has, with no setup per borrower. |
| Court, news and channel ingestion | Timestamped course-source CSVs (the court registry, news and industry channels). The workspace can also collect approved RSS/Atom feeds. A licensed feed is in the running cost ($15,600 a year). No web scraping. |
| Monitoring intelligence | Local rules, source grouping and an optional local model (Qwen3 4B through Ollama) whose proposals must quote the source. No outside API. Archived reports stay searchable. |
| Authentication, signatures and audit | A typed analyst identifier and an append-only journal in local SQLite. Real UTC recording time is stored apart from source-local replay time. A local single-user demonstration, without SSO, cryptographic signatures or tamper-resistant retention. |
| Credit-system event flag | A SQLite credit-flag table. Watch and escalation require analyst confirmation. A prior flag stays in force while the analyst reassesses new evidence. |
| Human operations | The inspector reply and the anonymous payroll post in case three are authored for the demo. The other demo reports are unchanged course records. |
| Pilot and economics | A retrospective August replay of synthetic course data: 48 adjudicated reports and, separately, 13,953 operational reports. Six simulated ratings and 48 simulated paired lookup timings. Feed pricing, workload and engineering costs are planning assumptions. No production deployment or booked savings. |
