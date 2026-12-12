# V2 backend — intake, event observations and source comparison

Baseline: `024232c7aa3ebc0c0fc3dcd91aaeab1d9d44b802`, model `risk-rules/1.0.0`.
The Demo replay view (`/replay`, rules in `engine.py`, release 2.0; release 1 kept in `engine_v1.py`), datasets and published results are preserved. The workspace at / uses the V2 intake and evidence service. "V2" here names the workspace backend, not the release 2.0 rules.
The `risk_v2` package is an opt-in, standard-library-only backend, release `risk-intake/2.1.0`.
It does not replace the Demo replay classification or create credit flags. Python 3.9+ remains the target.
The intake foundation was committed as `54f4cfc`; the event increment extends it without
changing the historical results.

## Implemented

- Raw JSON intake without preassigned borrower IDs or confidence scores. Legacy hints are
  ignored. Evaluation labels and other unsupported input fields are rejected.
- Unicode-aware exact legal-name and normalized-name retrieval, optional approved aliases
  through the Python registry contract, and labelled 10/12-digit tax-ID lookup. Original
  text and evidence offsets are retained. Rank scores are ordering heuristics, not probabilities.
- Separate entity occurrences for multiple organizations. An immediately attached tax ID
  can verify a name; incompatible names and tax IDs retain both candidates as a conflict.
  An unrelated party's identifier does not globally reject other matches.
- Namesake ambiguity and narrow adjacent-city corroboration. No-match inputs remain stored.
  Inactive borrowers can still be identified; eligibility is a separate candidate attribute.
- Immutable source records, source-scoped publication identity, revisions, registry snapshots,
  versioned processing attempts, retry idempotency, and atomic evidence persistence.
- Retained failed/interrupted attempts, explicit reprocessing, and a CLI for inspection.
- Separate V2 database with schema version and application identifier. Opening a V1 database
  or an unknown/newer schema fails before modifying it.
- Structured, immutable event observations for court claims, bankruptcy/insolvency,
  asset freezes, wage arrears, contract loss and publication retraction notices.
- Local participant-role attribution, active/passive court wording, separate assertions,
  lifecycle statuses, historical context and explicit event dates. Unresolved attribution
  retains the observation with no forced borrower.
- Source comparisons that distinguish conflicting claims, potential conflicts, different
  claims/times, lifecycle changes, differing attributes, source revisions and republications.
- Explicit, transactional upgrade from the first-increment V2 schema with a verified backup.

## Run

From the repository directory, save a JSON article outside version control:

```json
{
  "headline": "Company statement",
  "body": "Paste the original article text here, including its company names and identifiers.",
  "source_name": "Example News",
  "source_type": "regional_news",
  "source_id": "example-news",
  "external_id": "article-123",
  "published_at": "2026-12-08T10:00:00+03:00",
  "url": "https://example.com/article-123"
}
```

This example intentionally contains no invented borrower match. Use an actual registered
company's evidence to exercise matching. The URL is a provenance reference and is never fetched.
`source_id`, `external_id` and `url` are optional; `snippet` can replace `body`.
Either headline or body must contain text. The combined text limit is 50,000 characters;
JSON files are limited to 400,000 bytes. Timestamps require an explicit offset.

```sh
python3 -m risk_v2 --db monitor-v2.sqlite3 ingest /absolute/path/article.json --request-key submission-001
python3 -m risk_v2 --db monitor-v2.sqlite3 runs
python3 -m risk_v2 --db monitor-v2.sqlite3 show RUN_ID
python3 -m risk_v2 --db monitor-v2.sqlite3 reprocess REVISION_ID
python3 -m risk_v2 --db monitor-v2.sqlite3 compare RUN_ID OBSERVATION_ID
```

Replace `RUN_ID` and `REVISION_ID` with the returned `id` and `revision_id`. The default
registry is `evidence/borrowers.csv`; use `--registry /absolute/path/borrowers.csv` before
the subcommand to select a different snapshot. The database parent directory must exist.
Do not pass the V1 database path. No migration of V1 cases or analyst decisions is attempted.

`OBSERVATION_ID` is an `observation_id` returned in `events`, such as `e1`. Comparison is
read-only and returns its algorithm version and both source/run references. `--limit 100`
is the default; results explicitly indicate truncation. It considers the latest completed
attempt per source revision, retaining older attempts for inspection and reprocessing review.

For a database created by the first increment, run this once before ingesting:

```sh
python3 -m risk_v2 --db monitor-v2.sqlite3 migrate
```

This upgrades V2 schema 1 to 2, creating a sibling `monitor-v2.sqlite3.schema1-....bak` first.
The SQLite backup API includes committed WAL data. The migration adds an extractor-version
column and an event-observation table/index/triggers; old source records and processing
results are retained. Earlier runs remain `identity_only` with `recommended_queue: not_evaluated`
until explicitly reprocessed. A failed migration rolls back schema changes and retains the
backup. Repeating migration on schema 2 is a no-op. No user's existing database is upgraded
merely by installing these code files; normal intake refuses schema 1 with the upgrade command.

Exit codes: 0 for completed intake/read operations; 1 for a failed or still-running processing
attempt; 2 for invalid input, database or file errors. Failed processing retains the accepted
source before returning. `runs` includes interrupted attempts left `running` after a crash.
Reprocessing creates a new attempt; the old attempt retains its original state.

Python integration uses the same service as the CLI:

```python
from risk_v2.contracts import Article
from risk_v2.resolver import Registry
from risk_v2.storage import IntakeStore, process_article

registry = Registry.from_csv("evidence/borrowers.csv")  # cache once per application process
store = IntakeStore("monitor-v2.sqlite3")
result = process_article(store, registry, Article.from_mapping(raw_article))
```

## Evidence and identity rules

`stage: event_observations` is an explicit boundary: identifying an organization does not prove
that it is the defendant, that an event occurred, or that it is material. No borrower-wide
identity is selected for an entire multi-party publication. Each entity occurrence has its
own span, candidates, status and optional selected borrower.

Unique attached registered tax IDs can verify identity. Names without corroboration remain
probable; same-name alternatives remain ambiguous. Immediately adjacent `in/from/of City`
or `(City)` can disambiguate a name. Region mentions elsewhere in the article are not evidence.
This narrow grammatical rule is a heuristic, not a general participant parser. Conflicts and
unmatched identifiers retain evidence without forcing a selection. Duplicate registry tax IDs
are ambiguous; duplicate internal IDs or invalid financial/date fields reject the snapshot.
Missing tax IDs and exposure remain empty rather than invented. Approved aliases must be
provided explicitly as a list in `Registry(rows)`; the shipped CSV has no alias column.

Publication timestamps retain their original source representation and expose a separate UTC
value. Date-only registry eligibility currently uses the UTC publication day, recorded in the
processing configuration. Confirm the business timezone before using eligibility to route events.
Ingestion and processing timestamps use actual UTC recording time, with no simulated 15-minute
assessment offset. There are no human SLA or live coverage claims in this increment.

## Revisions, retries and multiple sources

Publication identity is scoped to the source and prefers `external_id`, then the exact URL,
then publication time plus exact headline/body hash. Give each outlet a stable `source_id`
when possible; otherwise its source type and normalized name form the namespace. Source
metadata is provenance supplied by the caller, not authenticated evidence of authority.

A repeated payload reuses its revision and processing run for the same registry, resolver
version and configuration. A request key reused with different content is rejected. Changed
content or metadata under the same source ID produces a new revision. Without a stable source
article ID or URL, changed content cannot reliably be identified as a revision and becomes a
new publication. Revisions represent distinct observed payloads, not a log of every repeated
fetch; fetching an earlier identical payload again returns that earlier revision.

Identical text from different sources stays separate and is exposed through
`same_content_revisions`. This neither merges risk events nor counts syndicated copies as
independent corroboration. A changed registry or explicit reprocess creates a new processing
run while preserving historical inputs and results. Source acceptance commits before inference;
partial entity results roll back together if inference/persistence fails. Concurrent retries
reserve one attempt, and readers see run status and evidence from one consistent snapshot.

SQLite immutability triggers protect against accidental application updates. They are not
tamper-resistant audit infrastructure or authentication. Registry snapshots are retained in the
local database; do not commit databases or private source data.

## Event observations and conflicting sources

Each event records its type and specific claim, affected participant/role, optional counterparty,
assertion (`asserted`, `negated`, `alleged`, `uncertain`, `retracted`), reported lifecycle status,
temporal context, optional date, attributes and exact evidence spans. Assertions describe the
source's wording; `asserted` never means independently verified. An insolvency allegation and a
bankruptcy filing are different claims. Historical context is independent of negation.

The extractor uses bounded English rules and explicit local grammar. It supports both
`A sues B` and `B was sued by A`, and does not assign a supplier's insolvency to a borrower
merely because the borrower appears nearby. Pronoun resolution, arbitrary coordination and
unsupported wording abstain. A bare tax ID supplies identity evidence, never an event role.
Identities are still resolved against the registry; unregistered counterparties remain unresolved.

Amounts are exact decimal strings with an explicit currency code when supported by the text.
A bare `$` retains its symbol with an unknown currency. Multiple amounts or durations in one
event clause remain unknown; unrelated sentences and separate event predicates cannot supply
their attributes. Percentages retain their text value but require denominator/ownership review.
Dates require a single explicitly attached ISO date (`on YYYY-MM-DD`). Missing dates remain null.

Automatic cross-source event linking is deliberately narrow: compatible borrower/category/role,
an identical docket, and explicit identical authority metadata are required. The supported
metadata form is `Court: Northport Commercial Court` or `Authority: ...`; no authority is guessed
from an outlet's name. Court claims also require matching resolved claimants, so separate creditors
in a shared proceeding are not merged. Missing linkage evidence yields `link_review` rather than
an automatic merge. This is a review aid, not production event clustering.

For a supported same-event link:

- Opposing assertions about the same claim/status and explicit event date are `conflicting_reports`.
  Without a shared explicit date they are `potential_conflict`, because the event may have changed.
- A denial of insolvency and a report of a filing are `different_claim`; neither erases the other.
- Withdrawals, dismissals and lifted freezes are retained as lifecycle updates. Different reported
  stages/dates request chronology review rather than automatically being called contradictions.
- Different amounts/currencies for the same claim/status are `attribute_disagreement`.
- Retractions preserve both the withdrawn report and new evidence for reassessment.
- Compatible text remains `consistent_reports`, not proof of truth or independent corroboration.

Exact republications and repeated processing of the same source are not independent support.
Comparison never chooses a source by majority, silently supersedes evidence, merges cases or changes
credit flags. An identified difference caused by reprocessing is labelled separately from new source
evidence. Source names/authority strings are caller-supplied provenance, not authenticated credentials.

New observations recommend `review`; completed inputs with no recognized event remain `unclassified`.
Failed/interrupted runs recommend `processing_attention`. These are backend recommendations only;
the web workspace displays these observations for review. The analyst review journal stores decisions and notes per observation. Materiality-based alert routing and credit decisions are deferred for V2.

## Local language model

The model is Qwen3 4B, served by Ollama on the same machine. Nothing leaves the host: the Ollama
URL must be a loopback address (`http://127.0.0.1:11434` by default, `FAKTORIA_OLLAMA_URL` to change
the port), and any other address is refused. There are no API keys and no per-call fees. There is no
OpenAI, cloud or other outside provider. `FAKTORIA_LLM_PROVIDER` accepts only `ollama`; unset or `off`
means no model. `FAKTORIA_LLM_MODEL` selects the model and defaults to `qwen3:4b`.

Cost and speed. Qwen3 4B needs about 8 GB of memory and fits inside the $3,600 a year infrastructure
line. It runs in the background. At 2,500 articles a day there are more than 30 seconds available per
article. That is arithmetic; the recorded run will measure the real speed.

What it does. When the release 2.0 rules find no event in a source, the model reads the headline and
snippet and may propose one monitored event type with an exact supporting quote. It answers in strict
JSON with temperature 0 and a fixed seed.

Checked addition rule. A proposal is kept only if (1) the type is one of the monitored types and (2) the
quote, after HTML unescaping and case and whitespace normalisation, occurs word for word in the
headline or snippet and is at least 12 characters long. Otherwise the proposal is rejected and
logged with the reason in the case journal. A `none` answer, a provider error or a malformed answer
adds nothing. The model only adds events to sources where the rules found none. It never changes an
event the rules found, and it never decides identity, materiality or credit flags. A kept proposal is
passed to the same rules as a hint, so identity and materiality rules still apply: an anonymous post
that names no registered company stays archived even with an accepted proposal. An analyst signs every
decision.

`model_layer.py` provides `load("ollama")` for live calls and `load("cache")` for replay of
`results/model-proposals.jsonl`. The cache key is the mention ID, a SHA-256 of the source text, the
model name and the prompt version, so changed text, model or prompt is not replayed. A cached quote is
checked against the source again on every run.

```sh
python3 evaluation/score.py --release 2.0 --model ollama   # needs a running local Ollama; records the proposals
python3 evaluation/score.py --release 2.0 --model cache    # replays the recorded proposals offline
```

Demo replay in the web app uses the model only when `FAKTORIA_LLM_PROVIDER=ollama` is set. The V2
workspace extractor (`risk_v2/llm.py`) uses the same local Ollama server and the same settings.

Honest status. The scored release 2.0 results (24 of 26 on the frozen test, 20 of 21 on the pilot)
reproduce offline without the model. A recorded model run is still pending: Ollama and the model are
not installed on the development machine, so no model result is published. The tests use a fake
transport.

## Verification

```sh
python3 -m unittest discover -s tests -p test_v2_intake.py
python3 -m unittest discover -s tests -p test_v2_events.py
python3 app.py --check
python3 verify.py
```

The tests use generic synthetic development companies. They cover ambiguity, identifier
conflicts, multiple parties, Unicode spans, missing data, source revisions, safe retries,
transaction rollback, concurrent submissions, restart, schema protection and CLI behavior.
Event tests cover active/passive roles, attribution abstention, scoped assertions/attributes,
opposing sources, different creditors, temporal and lifecycle differences, retractions,
reprocessing, immutable evidence, and successful/failed/WAL-aware schema migration.
`verify.py` discovers these tests and still regenerates the eleven historical published outputs.
These are correctness/regression checks, not a new held-out evaluation or production benchmark.

## Next increments

1. Deterministic materiality with decimal amounts, explicit unknowns and pinned policy inputs;
   auditable analyst reassignment and reassessment for both increased and reduced risk.
2. Expand extraction/participant coverage using development data; measure missing and wrong
   attributions before adding more grammar. Add explicit human event-link/merge/split review.
3. V2 multi-entity/multi-event evaluation labels and scorer, including independent holdout,
   abstention, review workload and false-link metrics. Preserve the existing V1 evaluator.
4. Connect case grouping, materiality and credit flags to the workspace as those backend workflows are implemented.

Fuzzy retrieval, general multilingual/coreference understanding, full event-taxonomy coverage,
source authentication, automatic resolution of truth, case grouping and analyst corrections are
not implemented. Heuristic extraction can miss or misinterpret unsupported wording; the synthetic
tests do not establish portfolio recall or precision. The original V1 workflows remain available through Demo replay.
