"""Separate V2 database: immutable publications and versioned processing attempts."""
import json
import sqlite3
import uuid
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime, timezone

from .contracts import Article, canonical, digest
from .resolver import CONFIG, RESOLVER_VERSION

APPLICATION_ID = 0x46524D32  # FRM2
SCHEMA_VERSION = 1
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
    def __init__(self, path):
        self.path = str(path)
        if self.path == ":memory:":
            raise ValueError("Use a file-backed V2 database so intake survives process failure.")
        self.initialize()

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            yield db

    def initialize(self):
        with self.connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            app_id = db.execute("PRAGMA application_id").fetchone()[0]
            version = db.execute("PRAGMA user_version").fetchone()[0]
            tables = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            if app_id == APPLICATION_ID and version == SCHEMA_VERSION:
                expected = {"publications", "publication_revisions", "intake_requests", "registry_snapshots",
                            "processing_runs", "entity_mentions", "entity_candidates"}
                if {row[0] for row in tables} != expected:
                    raise ValueError("V2 schema is incomplete; restore a verified database backup.")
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
            db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def accept(self, article, registry, request_key=None, reprocess=False):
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
            config_hash = digest(CONFIG)
            previous = db.execute("""SELECT id FROM processing_runs WHERE revision_id=? AND registry_hash=?
                AND resolver_version=? AND config_hash=? ORDER BY rowid DESC LIMIT 1""",
                                  (revision_id, registry.snapshot_hash, RESOLVER_VERSION, config_hash)).fetchone()
            if previous and not reprocess:
                return previous[0], False
            run_id = new_id()
            db.execute("""INSERT INTO processing_runs
                (id,revision_id,registry_hash,resolver_version,config_hash,config_json,started_at,status)
                VALUES(?,?,?,?,?,?,?,'running')""",
                       (run_id, revision_id, registry.snapshot_hash, RESOLVER_VERSION, config_hash, canonical(CONFIG), now()))
            return run_id, True

    def complete(self, run_id, mentions):
        with self.connection() as db, db:
            db.execute("BEGIN IMMEDIATE")
            run = db.execute("SELECT status,revision_id FROM processing_runs WHERE id=?", (run_id,)).fetchone()
            if not run or run["status"] != "running":
                raise ValueError("Processing attempt is missing or already finished.")
            payload = json.loads(db.execute("SELECT payload_json FROM publication_revisions WHERE id=?",
                                            (run["revision_id"],)).fetchone()[0])
            for mention in mentions:
                if mention.selected_borrower_id is not None and mention.selected_borrower_id not in {
                        c.borrower_id for c in mention.candidates if not c.conflicts}:
                    raise ValueError("Selected borrower must be a nonconflicting candidate.")
                for span in (mention.span,) + tuple(s for c in mention.candidates for s in c.evidence_spans):
                    if (span.field not in {"headline", "body"} or not 0 <= span.start < span.end <= len(payload[span.field])
                            or payload[span.field][span.start:span.end] != span.text):
                        raise ValueError("Evidence span must match the immutable article text.")
                data = asdict(mention)
                candidates = data.pop("candidates")
                db.execute("INSERT INTO entity_mentions VALUES(?,?,?,?,?)",
                           (run_id, mention.participant_id, mention.status, mention.selected_borrower_id, canonical(data)))
                for candidate in candidates:
                    db.execute("INSERT INTO entity_candidates VALUES(?,?,?,?,?)",
                               (run_id, mention.participant_id, candidate["borrower_id"], candidate["rank_score"], canonical(candidate)))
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
            result["stage"] = "identity_only"
            return result

    def article_for_revision(self, revision_id):
        with self.connection() as db:
            row = db.execute("SELECT payload_json FROM publication_revisions WHERE id=?", (revision_id,)).fetchone()
            if not row:
                raise ValueError("Unknown publication revision.")
            return Article.from_mapping(json.loads(row[0]))

    def runs(self):
        with self.connection() as db:
            return [dict(row) for row in db.execute(
                "SELECT id,revision_id,status,started_at,finished_at,error_code FROM processing_runs ORDER BY rowid DESC")]


def process_article(store, registry, article, request_key=None, reprocess=False):
    run_id, created = store.accept(article, registry, request_key, reprocess)
    if created:
        try:
            store.complete(run_id, registry.resolve(article))
        except Exception as error:
            # The input is already committed. Keep the failed attempt visible and retryable.
            store.fail(run_id, error)
    return store.result(run_id)
