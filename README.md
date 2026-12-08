# Faktoria Risk Monitor

Case 03 · Team 3 · Product Development · Demo Day, 8 December 2026

Faktoria's credit analysts monitor public evidence about roughly 900 borrowers. The current workspace matches articles to the borrower registry, extracts risks with source quotes, compares reports, and records analyst reviews. Automatic RSS/Atom collection and local model analysis can be enabled from the same application.

## Run the product

Unzip the archive and open a terminal in the folder containing this README. Use Python 3.9 or later with its standard SQLite module. The app needs no account, internet connection, package installation or API key. Run:

```sh
python3 app.py
```

Open **http://127.0.0.1:8765** to use the Risk Queue, Article Intake, Borrowers, Monitoring, and News Sources.
On the first launch, the queue starts empty. The repository ships source inputs and reference results,
with no preloaded queue, analyst decisions, or SQLite database. In **Article Intake**, load and process the two fictional example reports,
then open either observation to compare the sources and record a review. Observations and reviews
persist in local SQLite files. These reviews record analyst dispositions and notes. Materiality,
case grouping and credit flags follow the separate V1 replay workflow until they are added to V2.

Use **Defense demo** in the sidebar to run the three course scenarios in the current workspace.
Use **Classic replay** for the original case and credit-flag workflow. On Windows use
`py -3 app.py` if the Python launcher is installed. Stop the server with Ctrl+C. For a fresh rehearsal
with separate V1 and V2 data, use `python3 app.py --db rehearsal-02.sqlite3` with a **new filename**.
Use `--v2-db` to select an existing V2 database. For schema 1, use the explicit migration in the
[V2 backend guide](docs/backend-v2.md) before opening it. If the port is occupied, use `--port 8766`.

## Automatic collection and model-assisted review

Start with the included public-feed configuration. The collector checks the Bank of Russia and
Federal Reserve feeds when due, every 30 minutes while the app runs.

```sh
python3 app.py --sources docs/sources.example.json
```

In **News Sources**, see the result and schedule for each source or select **Check sources now**.
The **Intake log** lists received publications that matched the registry. **Needs review** lists
extracted events. Open an event to see the relevant quote and the original source. Disagreeing
reports can appear in **Conflicting evidence**. **Reviewed** records an analyst's disposition.
The monitor reads the text or excerpt supplied by the feed and retains the original link.

The included registry contains fictional borrowers, so a successful live poll can add zero
articles. To see the complete flow with fictional reports, use `--sources docs/sources.demo.json`
and a fresh database. To monitor an actual portfolio, supply `--borrowers-csv /path/to/borrowers.csv`
and a dedicated `--v2-db` file. Use the same column names as [the sample registry](evidence/borrowers.csv).
Add approved publisher feeds to the JSON configuration and restart. RSS/Atom runs once per feed
for the selected borrower IDs in `watchlist`, or for the whole registry if the list is omitted.
Dates without a time zone are counted as invalid. Use a DNS resolver that returns public
addresses for the sources. The collector tracks due times in a SQLite file next to the V2 database.
Use `--poll-once` with the same configuration to check sources from a scheduled job.

### Turn on the model

With [Ollama](https://ollama.com/download) running locally, the following commands start a
fresh model-assisted demo on macOS or Linux. Use a new database filename to start with an
empty queue.

```sh
ollama pull qwen3:4b
FAKTORIA_LLM_PROVIDER=ollama FAKTORIA_LLM_MODEL=qwen3:4b \
  python3 app.py --db automatic-rehearsal.sqlite3 --sources docs/sources.demo.json
```

The model sees the received text and the relevant names as written in the article. The monitor
checks the proposed event against the source and the local identity match. If only a likely company
match is available, the observation goes to review with identity unresolved. Open **Article and
events** to see whether the model added an observation, abstained, or fell back to the rules.
The analyst assesses the evidence and its effect on credit risk.

Alternatively, set `FAKTORIA_LLM_PROVIDER=openai` and provide `OPENAI_API_KEY` through the process
environment. This sends article excerpts and the mentioned names to the selected provider.
`FAKTORIA_LLM_MODEL` selects a supported model. `FAKTORIA_OLLAMA_URL` can set another loopback port
for a local instance. Existing publications can be [reprocessed explicitly](docs/backend-v2.md)
after enabling or changing the model.

### Search beyond subscribed feeds

Brave News search is optional. Configure a `watchlist` of 1–10 borrower IDs, set
`search.enabled` and `search.storage_allowed` to `true`, and provide `BRAVE_SEARCH_API_KEY` in the
process environment. Use a plan or contract that permits retaining result snippets. The search
runs every six hours by default and sends the selected company names to Brave. Its `page_age` can
represent a publication or update timestamp. Use publisher timestamps for formal latency
measurement. [Brave News API reference](https://api-dashboard.search.brave.com/api-reference/news/news_search/get)

The [source and model research](docs/automated-monitor-research.md) compares publisher feeds,
search APIs, registries, extraction options, operating costs and the pilot evaluation plan.

## The three cases, in presentation order

Open **Defense demo** and run each case from its own page. Processing adds example publications to
the current Intake log and sends extracted events to the Risk Queue. Repeat clicks reopen the existing
processing results. Case 2 shows the original report and its repost on one page. Case 3 loads the
anonymous report first and reveals the inspector action once that report has been processed.
The rehearsal preserves the source title and excerpt. Labels identify any normalized wording used
to replay the course evidence in V2.

For the original credit workflow as submitted, open **Classic replay** and select **Inspect input**
under **Source replay** for each case.

1. **A bank sues a monitored borrower.** Process one publication for Quilkestpra Meat LLC. The defendant's tax ID matches. The bank claim creates an alert even though the amount is only $369. Open the decision form, choose **Place on watch**, enter a note, confirm the borrower's identity and sign. Show the credit flag and audit entry.
2. **Two publications, one contract loss.** Process both sources about Mirprakor. Match the short name to the registered business and location, then show the report that a customer representing 48% of shipments will not renew. The trade article and its republication remain visible on one card.
3. **Two bakeries share a name.** Process the anonymous post. The system archives a genuine wage event. Open the inspector follow-up. Select **Delayed wages** and **Escalate to committee**. Record that the inspector verified the Gribalenz site, TIN 5170233933 and five weeks of arrears. Verify identity and sign. The audit trail retains the original miss, who corrected it, the evidence and the timestamp. Credit decisions always require a person.

The exact input IDs, order and notes are in [the demonstration packet](evidence/demo/scenarios.json). An automatic smoke check replays all three cases, including duplicate handling and the signed recovery, in a temporary database:

```sh
python3 app.py --check
```

## Reproduce the results

The frozen test and pilot below evaluate the original `risk-rules/1.0.0` alerting workflow. The current
workspace and optional model have their own integration checks. For the frozen test labels, see
[the test set](evidence/frozen/gold.csv). For the scored output and why events were missed, see
[the results tables](results/README.md).

| Cohort | Window in 2026 | Inputs / material events | Correct borrower alerted within 48h | Target | Model / evidence release |
|---|---|---:|---:|---:|---|
| Frozen test | 1 Jun – 26 Jul | 49 / 26 | 17/26 = **65.4%** | 100%, missed | risk-rules/1.0.0 · evidence v1 |
| Simulated pilot | 3–30 Aug | 48 / 21 | 11/21 = **52.4%** | 100%, missed | risk-rules/1.0.0 · evidence v1 |

Count one correctly alerted card per distinct labelled material event. Time starts at its first sampled publication. A review or manual correction earns no credit. The pilot contained 37 borrowers across all six analyst portfolios. A separate replay of all 13,953 unique dated inputs in that period measures incoming workload. The historical analyst log supports a separate human-timing measure. [Exact definition and release protocol](evaluation/protocol.md) · [Results and reasons for misses](results/README.md)

Of the ten August events missed by the automatic alert lane, **five reached only manual review and five remained only in the archive** within 48 hours. The committee therefore needs a named reviewer and an independent check of raw sources, including archived material. [Event IDs and comparison with historical assessments](results/README.md)

To check the release end to end using a temporary directory, run:

```sh
python3 verify.py
```

This checks all demonstration paths, the signed-case follow-up tests and the eleven published output files. To inspect regenerated tables individually, run:

```sh
python3 evaluation/score.py --out reproduced/quality
python3 operations/replay.py --out reproduced/operations
python3 evaluation/trace_outcomes.py --out reproduced/diagnostics
python3 business/calculate.py --out reproduced/summary.json
```

The cost calculation uses the August queue to check a funding assumption. **514 distinct actionable cards** at one comparable lookup per card imply **$15,420/year** in released capacity at this feed volume. Recurring costs are **$28,800/year**. The shadow team needs **960 comparable lookups per four weeks** to cover these costs at three minutes saved apiece. [Economics and sensitivity](business/model.md) · [Workload and historical timing](operations/README.md) · [Numbers used in the presentation](evidence/summary.json)

## Course release, data and stand-ins

The routing model is a deterministic Python ruleset, **risk-rules/1.0.0**. Its SHA-256 starts with `7a6a9d1ad5ad`. The data version is **faktoria-evidence-2026-12-02-v1**. The pre-score commit is tagged `benchmark-lock-v1`. The original published score is in `demo-day-v1.0.0`. The submitted application is tagged `demo-day-v1.1.0`. Release 1.1 can reopen a signed case on new actionable evidence and keeps both decisions. The rules, frozen inputs, primary scorer and original quality tables are identical to the first evaluated release. The model uses source text, tax ID, location, active dates, exposure and draft risk rules. It never reads answer keys. All evaluation inputs, labels, exclusions, source IDs and SHA-256 hashes are included. [Sampling and provenance](evidence/README.md) · [Data manifest](evidence/manifest.json)

| Production component or measurement | What this release uses |
|---|---|
| Registry API and automated weekly updates | Versioned CSV with 1,426 distinct borrower IDs across the course window, including historical active dates. Loading a new snapshot requires restarting the application. |
| Court, news and channel ingestion | Timestamped course-source CSVs. An exact demo packet can be replayed via the UI. A compatible, normalized CSV can be loaded via `python3 app.py --import-csv evidence/dev/mentions.csv`. No live paid feed, web scraping, full-article lookup or source-health service. |
| Monitoring intelligence | Local rules and source grouping, without an external model or embeddings. A dismiss remains retrievable in the intake archive. No verifier automatically finds a document that never entered the feed. |
| Authentication, signatures and audit | A typed analyst identifier and append-only application journal in local SQLite. Real UTC recording time is stored separately from source-local replay time. This is a local single-user demonstration, without SSO, cryptographic signatures or tamper-resistant retention. |
| Credit-system event flag | SQLite credit-flag table. Watch and escalation require analyst confirmation. A prior flag stays in force while the analyst reassesses new evidence. Clearing it requires confirming the borrower and signing a new decision. |
| Human operations | Inspector reply and anonymous payroll report in case three are authored. Other demo publications come from the supplied course data. The source log identifies the historical reviewer. Its timestamps, the demo operator’s decisions and automatic alert times are recorded separately. |
| Pilot and economics | Retrospective August replay of synthetic course data, 48 adjudicated inputs and separately 13,953 operational arrivals. Six simulated ratings/comments and 48 simulated paired lookup timings. Feed pricing, workload and engineering costs are planning assumptions. No production deployment or booked savings. |

The full release decision, component boundaries and monitoring plan are in [architecture and rollout](docs/architecture.md). A rerun from this archive checks reproducibility. An independent classroom team can use the same commands and compare its output with the included tables.
