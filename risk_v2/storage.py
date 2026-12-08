"""Separate V2 database: immutable publications and versioned processing attempts."""
import json
import sqlite3
import uuid
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from .contracts import Article, canonical, digest
from .resolver import CONFIG, RESOLVER_VERSION
from .extractor import EXTRACTOR_CONFIG, EXTRACTOR_VERSION, extract_events
from .comparison import COMPARISON_VERSION, compare_observations
from .llm import ModelExtractor
from .migrations import SCHEMA_VERSION, add_event_schema, backup_schema1

APPLICATION_ID = 0x46524D32  # FRM2
SCHEMA = (
    """CREATE TABLE publications (
        id TEXT PRIMARY KEY, publication_key TEXT NOT NULL UNIQUE,
        source_key TEXT NOT NULL, created_at TEXT NOT NULL)""",
    """CREATE TABLE publication_revisions (
        id TEXT PRIMARY KEY, publication_id TEXT NOT NULL REFERENCES publications(id),
        revision_number INTEGER NOT NULL CHECK(revision_number > 0),
        payload_hash TEXT NOT NULL, content_hash TEXT NOT NULL,
        payload_json TEXT NOT NULL, ingested_at TEXT NOT NULL,
        UNIQUE(publication_id, payload_hash), UNIQUE(publication_id, revision_number))""",
    "CREATE INDEX idx_content_hash ON publication_revisions(content_hash)",
    """CREATE TABLE intake_requests (
        request_key TEXT PRIMARY KEY, payload_hash TEXT NOT NULL,
        revision_id TEXT NOT NULL REFERENCES publication_revisions(id))""",
    """CREATE TABLE registry_snapshots (
        hash TEXT PRIMARY KEY, records_json TEXT NOT NULL, recorded_at TEXT NOT NULL)""",
    """CREATE TABLE processing_runs (
        id TEXT PRIMARY KEY, revision_id TEXT NOT NULL REFERENCES publication_revisions(id),
        registry_hash TEXT NOT NULL REFERENCES registry_snapshots(hash),
        resolver_version TEXT NOT NULL, config_hash TEXT NOT NULL, config_json TEXT NOT NULL,
        started_at TEXT NOT NULL, finished_at TEXT,
        status TEXT NOT NULL CHECK(status IN ('running','completed','failed')),
        error_code TEXT, error_message TEXT)""",
    "CREATE INDEX idx_runs_revision ON processing_runs(revision_id, started_at)",
    """CREATE TABLE entity_mentions (
        run_id TEXT NOT NULL REFERENCES processing_runs(id), participant_id TEXT NOT NULL,
        status TEXT NOT NULL CHECK(status IN ('verified','probable','ambiguous','unmatched','conflicting')),
        selected_borrower_id TEXT, details_json TEXT NOT NULL,
        PRIMARY KEY(run_id, participant_id),
        CHECK((status = 'verified' AND selected_borrower_id IS NOT NULL)
              OR (status != 'verified' AND selected_borrower_id IS NULL)))""",
    """CREATE TABLE entity_candidates (
        run_id TEXT NOT NULL, participant_id TEXT NOT NULL, borrower_id TEXT NOT NULL,
        rank_score REAL NOT NULL, details_json TEXT NOT NULL,
        PRIMARY KEY(run_id, participant_id, borrower_id),
        FOREIGN KEY(run_id, participant_id) REFERENCES entity_mentions(run_id, participant_id))""",
    "CREATE INDEX idx_candidate_borrower ON entity_candidates(borrower_id)",
)


def now():
    return datetime.now(timezone.utc).isoformat()


def new_id():
    return uuid.uuid4().hex


class IntakeStore:
    def __init__(self, path, migrate=False, llm=None):
        self.llm = ModelExtractor.from_env() if llm is None else llm
        self.path = str(path)
        self.migration_backup = None
        if self.path == ":memory:":
            raise ValueError("Use a file-backed V2 database so intake survives process failure.")
        self.initialize(migrate)
        if self.llm:
            # Optional metadata column is compatible with older, column-named inserts.
            # Only model-enabled stores upgrade it; deterministic archives stay identical.
            with self.connection() as db, db:
                db.execute("BEGIN IMMEDIATE")
                columns = {r[1] for r in db.execute("PRAGMA table_info(processing_runs)")}
                if "llm_report_json" not in columns:
                    db.execute("ALTER TABLE processing_runs ADD COLUMN llm_report_json TEXT")

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def initialize(self, migrate=False):
        with self.connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            app_id = db.execute("PRAGMA application_id").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]
            tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if app_id == APPLICATION_ID and version in (1, SCHEMA_VERSION):
                expected = {"publications", "publication_revisions", "intake_requests", "registry_snapshots",
                            "processing_runs", "entity_mentions", "entity_candidates"}
                if version == SCHEMA_VERSION:
                    expected.add("event_observations")
                if {row[0] for row in tables} != expected:
                    raise ValueError("V2 schema is incomplete; restore a verified database backup.")
                if version == 1:
                    if not migrate:
                        raise ValueError("This V2 database needs an explicit upgrade: run the 'migrate' subcommand first.")
                    self.migration_backup = backup_schema1(self.path)
                    add_event_schema(db)
                return
            if tables or app_id or version:
                raise ValueError("Refusing to modify a V1, unknown, or unsupported-version database. Use a new V2 path.")
            for statement in SCHEMA:
                db.execute(statement)
            for table in ("publications", "publication_revisions", "intake_requests", "registry_snapshots",
                          "entity_mentions", "entity_candidates"):
                for action in ("UPDATE", "DELETE"):
                    db.execute(f"""CREATE TRIGGER immutable_{table}_{action.lower()} BEFORE {action} ON {table}
                                   BEGIN SELECT RAISE(ABORT, 'Immutable evidence record'); END""")
            db.execute("""CREATE TRIGGER terminal_runs BEFORE UPDATE ON processing_runs
                          WHEN OLD.status != 'running'
                          BEGIN SELECT RAISE(ABORT, 'Completed processing attempt is immutable'); END""")
            db.execute("""CREATE TRIGGER retain_runs BEFORE DELETE ON processing_runs
                          BEGIN SELECT RAISE(ABORT, 'Processing history must be retained'); END""")
            db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            add_event_schema(db)

    def accept(self, article, registry, request_key=None, reprocess=False, *, retry_failed=False):
        """Persist source before extraction; atomically reserve a single processing attempt."""
        if not isinstance(article, Article):
            raise ValueError("Use a validated Article for intake.")
        if request_key is not None and (not isinstance(request_key, str) or not 1 <= len(request_key) <= 200):
            raise ValueError("request_key must be 1–200 characters.")
        payload_hash = article.payload_hash
        with self.connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            prior_request = db.execute("SELECT * FROM intake_requests WHERE request_key=?", (request_key,)).fetchone()
            if prior_request and prior_request["payload_hash"] != payload_hash:
                raise ValueError("This request key has already been used with different article data.")
            publication = db.execute("SELECT id FROM publications WHERE publication_key=?",
                                     (article.publication_key,)).fetchone()
            publication_id = publication[0] if publication else new_id()
            if not publication:
                db.execute("INSERT INTO publications VALUES(?,?,?,?)",
                           (publication_id, article.publication_key, article.source_key, now()))
            revision = db.execute("SELECT id FROM publication_revisions WHERE publication_id=? AND payload_hash=?",
                                  (publication_id, payload_hash)).fetchone()
            revision_id = revision[0] if revision else new_id()
            if not revision:
                number = db.execute("SELECT COALESCE(MAX(revision_number),0)+1 FROM publication_revisions WHERE publication_id=?",
                                    (publication_id,)).fetchone()[0]
                db.execute("""INSERT INTO publication_revisions
                    (id,publication_id,revision_number,payload_hash,content_hash,payload_json,ingested_at)
                    VALUES(?,?,?,?,?,?,?)""",
                           (revision_id, publication_id, number, payload_hash, article.content_hash,
                            canonical(asdict(article)), now()))
            if request_key and not prior_request:
                db.execute("INSERT INTO intake_requests VALUES(?,?,?)", (request_key, payload_hash, revision_id))
            db.execute("INSERT OR IGNORE INTO registry_snapshots VALUES(?,?,?)",
                       (registry.snapshot_hash, registry.snapshot, now()))
            pipeline_config = {"resolver": CONFIG, "extractor": EXTRACTOR_CONFIG, "extractor_version": EXTRACTOR_VERSION}
            if self.llm:
                pipeline_config["llm"] = self.llm.config()
            config_hash = digest(pipeline_config)
            previous = db.execute("""SELECT id,status,started_at FROM processing_runs WHERE revision_id=? AND registry_hash=?
                AND resolver_version=? AND config_hash=? AND extractor_version=? ORDER BY rowid DESC LIMIT 1""",
                                  (revision_id, registry.snapshot_hash, RESOLVER_VERSION, config_hash, EXTRACTOR_VERSION)).fetchone()
            if previous and not reprocess:
                stale = (retry_failed and previous["status"] == "running" and
                         datetime.fromisoformat(previous["started_at"]) < datetime.now(timezone.utc) - timedelta(minutes=30))
                if stale:
                    db.execute("""UPDATE processing_runs SET status='failed',finished_at=?,error_code=?,error_message=?
                                  WHERE id=? AND status='running'""",
                               (now(), "interrupted", "The earlier processing attempt did not finish.", previous["id"]))
                elif not retry_failed or previous["status"] != "failed":
                    return previous["id"], False
            run_id = new_id()
            db.execute("""INSERT INTO processing_runs
                (id,revision_id,registry_hash,resolver_version,config_hash,config_json,started_at,status,extractor_version)
                VALUES(?,?,?,?,?,?,?,'running',?)""",
                       (run_id, revision_id, registry.snapshot_hash, RESOLVER_VERSION, config_hash, canonical(pipeline_config), now(), EXTRACTOR_VERSION))
            return run_id, True

    def complete(self, run_id, mentions, observations=(), llm_report=None):
        with self.connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT status,revision_id FROM processing_runs WHERE id=?", (run_id,)).fetchone()
            if not run or run["status"] != "running":
                raise ValueError("Processing attempt is missing or already finished.")
            payload = json.loads(db.execute("SELECT payload_json FROM publication_revisions WHERE id=?",
                                            (run["revision_id"],)).fetchone()[0])
            def validate_span(span):
                if (span.field not in {"headline", "body"} or not 0 <= span.start < span.end <= len(payload[span.field])
                        or payload[span.field][span.start:span.end] != span.text):
                    raise ValueError("Evidence span must match the immutable article text.")

            parties = {mention.participant_id: mention for mention in mentions}
            for mention in mentions:
                if mention.selected_borrower_id is not None and mention.selected_borrower_id not in {
                        c.borrower_id for c in mention.candidates if not c.conflicts}:
                    raise ValueError("Selected borrower must be a nonconflicting candidate.")
                for span in (mention.span,) + tuple(s for c in mention.candidates for s in c.evidence_spans):
                    validate_span(span)
                data = asdict(mention)
                candidates = data.pop("candidates")
                db.execute("INSERT INTO entity_mentions VALUES(?,?,?,?,?)",
                           (run_id, mention.participant_id, mention.status, mention.selected_borrower_id, canonical(data)))
                for candidate in candidates:
                    db.execute("INSERT INTO entity_candidates VALUES(?,?,?,?,?)",
                               (run_id, mention.participant_id, candidate["borrower_id"], candidate["rank_score"], canonical(candidate)))
            for observation in observations:
                if not observation.evidence_spans:
                    raise ValueError("Every event observation needs source evidence.")
                for span in observation.evidence_spans:
                    validate_span(span)
                party = parties.get(observation.affected_participant_id)
                if observation.borrower_id != (party.selected_borrower_id if party else None):
                    raise ValueError("Event borrower must agree with the affected participant's verified identity.")
                if observation.affected_participant_id and not party:
                    raise ValueError("Event participant is missing from this processing run.")
                if observation.counterparty_participant_id and observation.counterparty_participant_id not in parties:
                    raise ValueError("Event counterparty is missing from this processing run.")
                counterparty = parties.get(observation.counterparty_participant_id)
                if observation.counterparty_borrower_id != (counterparty.selected_borrower_id if counterparty else None):
                    raise ValueError("Event counterparty must agree with its verified identity.")
                if observation.assertion not in {"asserted", "negated", "alleged", "uncertain", "retracted"}:
                    raise ValueError("Unsupported event assertion.")
                db.execute("INSERT INTO event_observations VALUES(?,?,?,?,?,?,?,?)",
                           (run_id, observation.observation_id, observation.event_type, observation.claim,
                            observation.borrower_id, observation.affected_participant_id,
                            observation.counterparty_participant_id, canonical(asdict(observation))))
            if llm_report is not None:
                db.execute("UPDATE processing_runs SET llm_report_json=? WHERE id=?", (canonical(llm_report), run_id))
            db.execute("UPDATE processing_runs SET status='completed',finished_at=? WHERE id=?", (now(), run_id))

    def fail(self, run_id, error):
        with self.connection() as db, db:
            db.execute("UPDATE processing_runs SET status='failed',finished_at=?,error_code=?,error_message=? WHERE id=? AND status='running'",
                       (now(), type(error).__name__, str(error)[:1000], run_id))

    def result(self, run_id):
        with self.connection() as db:
            db.execute("BEGIN")  # Keep run status and its evidence in the same read snapshot.
            run = db.execute("SELECT * FROM processing_runs WHERE id=?", (run_id,)).fetchone()
            if not run:
                raise ValueError("Unknown processing run.")
            result = dict(run)
            llm_report = result.pop("llm_report_json", None)
            if llm_report:
                result["llm"] = json.loads(llm_report)
            revision = db.execute("SELECT * FROM publication_revisions WHERE id=?", (run["revision_id"],)).fetchone()
            result.update(publication_id=revision["publication_id"], revision_number=revision["revision_number"],
                          article=json.loads(revision["payload_json"]), ingested_at=revision["ingested_at"],
                          content_hash=revision["content_hash"])
            result["published_at_utc"] = Article.from_mapping(result["article"]).published_at_utc
            result["config"] = json.loads(result.pop("config_json"))
            result["entities"] = []
            for row in db.execute("SELECT * FROM entity_mentions WHERE run_id=? ORDER BY rowid", (run_id,)):
                entity = json.loads(row["details_json"])
                entity["candidates"] = [json.loads(c[0]) for c in db.execute(
                    "SELECT details_json FROM entity_candidates WHERE run_id=? AND participant_id=? ORDER BY rank_score DESC,borrower_id",
                    (run_id, row["participant_id"]))]
                result["entities"].append(entity)
            # Content equality suggests a shared origin; it never creates extra corroboration or merges events.
            result["same_content_revisions"] = [row[0] for row in db.execute(
                "SELECT id FROM publication_revisions WHERE content_hash=? AND id!=? ORDER BY id",
                (revision["content_hash"], revision["id"]))]
            result["events"] = [json.loads(row[0]) for row in db.execute(
                "SELECT details_json FROM event_observations WHERE run_id=? ORDER BY rowid", (run_id,))]
            result["stage"] = "event_observations" if run["extractor_version"] else "identity_only"
            if run["status"] != "completed":
                result["recommended_queue"] = "processing_attention"
            elif not run["extractor_version"]:
                result["recommended_queue"] = "not_evaluated"
            else:
                result["recommended_queue"] = "review" if result["events"] else "unclassified"
            return result

    def compare(self, run_id, observation_id, limit=100):
        """Versioned review aid over latest completed attempts; never mutates evidence."""
        if not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("Comparison limit must be between 1 and 500.")
        with self.connection() as db:
            db.execute("BEGIN")
            query = """SELECT o.run_id,o.observation_id,o.details_json,r.extractor_version,r.revision_id,
                v.publication_id,v.content_hash,v.payload_json,p.source_key
                FROM event_observations o JOIN processing_runs r ON r.id=o.run_id
                JOIN publication_revisions v ON v.id=r.revision_id
                JOIN publications p ON p.id=v.publication_id"""
            target = db.execute(query + " WHERE o.run_id=? AND o.observation_id=? AND r.status='completed'",
                                (run_id, observation_id)).fetchone()
            if not target:
                raise ValueError("Unknown completed event observation.")

            def unpack(row):
                data = dict(row)
                data["observation"] = json.loads(data.pop("details_json"))
                source = json.loads(data.pop("payload_json"))
                data["source_name"] = source["source_name"]
                data["source_url"] = source.get("url", "")
                data["published_at"] = source["published_at"]
                return data

            target = unpack(target)
            candidates = db.execute(query + """ WHERE r.status='completed'
                AND NOT (o.run_id=? AND o.observation_id=?)
                AND ((o.borrower_id=? AND o.event_type=?) OR v.publication_id=?)
                AND NOT EXISTS (SELECT 1 FROM processing_runs newer WHERE newer.revision_id=r.revision_id
                                AND newer.status='completed' AND newer.rowid>r.rowid)
                ORDER BY r.rowid DESC,o.rowid LIMIT ?""",
                                    (run_id, observation_id, target["observation"]["borrower_id"],
                                     target["observation"]["event_type"], target["publication_id"], limit + 1)).fetchall()
            comparisons = []
            for row in candidates[:limit]:
                other = unpack(row)
                comparisons.append({"other": other, **compare_observations(target, other)})
            return {"target": target, "comparisons": comparisons, "truncated": len(candidates) > limit,
                    "comparison_version": COMPARISON_VERSION, "credit_action": "none"}

    def article_for_revision(self, revision_id):
        with self.connection() as db:
            row = db.execute("SELECT payload_json FROM publication_revisions WHERE id=?", (revision_id,)).fetchone()
            if not row:
                raise ValueError("Unknown publication revision.")
            return Article.from_mapping(json.loads(row[0]))

    def latest_article_run(self, article, registry):
        with self.connection() as db:
            row = db.execute("""SELECT r.id FROM processing_runs r
                JOIN publication_revisions v ON v.id=r.revision_id
                JOIN publications p ON p.id=v.publication_id
                WHERE p.publication_key=? AND v.payload_hash=? AND r.registry_hash=?
                ORDER BY r.rowid DESC LIMIT 1""",
                             (article.publication_key, article.payload_hash, registry.snapshot_hash)).fetchone()
        return self.result(row[0]) if row else None

    def runs(self):
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                "SELECT id,revision_id,status,started_at,finished_at,error_code FROM processing_runs ORDER BY rowid DESC")]


def process_article(store, registry, article, request_key=None, reprocess=False, *, retry_failed=False):
    run_id, created = store.accept(article, registry, request_key, reprocess, retry_failed=retry_failed)
    if created:
        try:
            mentions = registry.resolve(article)
            observations = extract_events(article, mentions)
            if store.llm:
                observations, report = store.llm.supplement(article, mentions, observations)
                store.complete(run_id, mentions, observations, report)
            else:
                store.complete(run_id, mentions, observations)
        except Exception as error:
            # The input is already committed. Keep the failed attempt visible and retryable.
            store.fail(run_id, error)
    return store.result(run_id)
