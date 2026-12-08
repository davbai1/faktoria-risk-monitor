# V2 backend — first increment

Baseline: `024232c7aa3ebc0c0fc3dcd91aaeab1d9d44b802`, model `risk-rules/1.0.0`.
The V1 application, interface, rule engine, datasets and published results remain unchanged.
The new `risk_v2` package is an opt-in, standard-library-only intake and identity backend.
It does not replace V1 classification or create credit flags. Python 3.9+ remains the target.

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
```

Replace `RUN_ID` and `REVISION_ID` with the returned `id` and `revision_id`. The default
registry is `evidence/borrowers.csv`; use `--registry /absolute/path/borrowers.csv` before
the subcommand to select a different snapshot. The database parent directory must exist.
Do not pass the V1 database path. No migration of V1 cases or analyst decisions is attempted.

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

`stage: identity_only` is an explicit boundary: identifying an organization does not prove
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

## Verification

```sh
python3 -m unittest discover -s tests -p test_v2_intake.py
python3 app.py --check
python3 verify.py
```

The new tests use generic synthetic development companies. They cover ambiguity, identifier
conflicts, multiple parties, Unicode spans, missing data, source revisions, safe retries,
transaction rollback, concurrent submissions, restart, schema protection and CLI behavior.
`verify.py` discovers these tests and still regenerates the eleven historical published outputs.
These are correctness/regression checks, not a new held-out evaluation or production benchmark.

## Next increments

1. Structured event observations, participant roles, scoped negation and event-specific attributes.
   Preserve allegations, denials, confirmations, retractions and historical claims separately.
2. Link observations to underlying events using reliable identifiers and compatible participants.
   Compare the same claim/time/status across sources; a denial of insolvency need not contradict
   the existence of a court filing. Retain uncertainty rather than choosing a source by vote.
3. Deterministic materiality with decimal amounts, explicit unknowns and pinned policy inputs;
   auditable analyst reassignment and reassessment for both increased and reduced risk.
4. V2 multi-entity/multi-event evaluation labels and scorer, including independent holdout,
   abstention, review workload and false-link metrics. Preserve the existing V1 evaluator.
5. Connect the tested backend to the interface when frontend work is authorized.

Fuzzy retrieval, arbitrary name/coreference understanding, event extraction, automatic conflict
reconciliation, case grouping and analyst corrections are not implemented in this first increment.
Until those stages exist, the current user interface continues to execute V1 exactly as before.
