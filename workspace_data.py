"""Read models and the local analyst review journal for the V2 workspace."""
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from risk_v2.comparison import compare_observations
from risk_v2.storage import now

CONFLICTS = {"conflicting_reports", "potential_conflict", "attribute_disagreement"}
ACTIONS = {"reviewed": "Mark reviewed", "follow_up": "Request follow-up"}


def observation_key(row):
    return row["run_id"], row["observation"]["observation_id"]


def read_activity(intake):
    """Use one latest run per revision, while keeping older evidence addressable."""
    with intake.connection() as db:
        db.execute("BEGIN")
        query = """
            SELECT r.id AS run_id, r.status, r.started_at, r.extractor_version,
                   v.id AS revision_id, v.publication_id, v.content_hash, v.payload_json
            FROM processing_runs r JOIN publication_revisions v ON v.id=r.revision_id
        """
        runs = [dict(row) for row in db.execute(query + """
            WHERE r.rowid IN (SELECT max(rowid) FROM processing_runs GROUP BY revision_id)
            ORDER BY r.started_at DESC
        """)]
        rows = db.execute(query.replace("v.payload_json", "v.payload_json, o.details_json, m.details_json AS subject_json") + """
            JOIN event_observations o ON o.run_id=r.id
            LEFT JOIN entity_mentions m ON m.run_id=o.run_id AND m.participant_id=o.participant_id
            WHERE r.rowid IN (SELECT max(rowid) FROM processing_runs
                              WHERE status='completed' AND extractor_version IS NOT NULL GROUP BY revision_id)
            ORDER BY r.started_at DESC, o.rowid
        """).fetchall()

    def source_fields(item):
        article = json.loads(item.pop("payload_json"))
        item.update({k: article[k] for k in ("headline", "source_name", "source_type", "published_at")})
        return item

    observations = []
    groups = defaultdict(list)
    for row in rows:
        item = source_fields(dict(row))
        details = item.pop("details_json")
        observation = json.loads(details)
        subject = json.loads(item.pop("subject_json") or "{}").get("span", {}).get("text", "")
        item.update(observation=observation, subject=subject, conflicts=set())
        observations.append(item)
        attrs = observation["attributes"]
        if observation["borrower_id"] and attrs["docket"] and attrs["authority"]:
            groups[(observation["borrower_id"], observation["event_type"], observation["claim"],
                    observation["affected_role"], observation["counterparty_borrower_id"],
                    attrs["docket"], attrs["authority"], item["extractor_version"])].append(item)
    for group in groups.values():
        for index, first in enumerate(group):
            for second in group[index + 1:]:
                if compare_observations(first, second)["relation"] in CONFLICTS:
                    first["conflicts"].add(observation_key(second))
                    second["conflicts"].add(observation_key(first))
    return [source_fields(run) for run in runs], observations


class ReviewJournal:
    """Append-only dispositions for immutable observations. No credit flags."""
    def __init__(self, path):
        self.path = Path(path)
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            application = db.execute("PRAGMA application_id").fetchone()[0]
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if application not in (0, 0x46524D52) or tables not in (set(), {"observation_reviews"}):
                raise ValueError(f"{self.path} is not a Faktoria review journal.")
            db.execute("PRAGMA application_id=0x46524D52")
            db.execute("""
                CREATE TABLE IF NOT EXISTS observation_reviews (
                    id INTEGER PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    observation_id TEXT NOT NULL,
                    recorded_at TEXT NOT NULL,
                    analyst TEXT NOT NULL,
                    action TEXT NOT NULL CHECK(action IN ('reviewed','follow_up')),
                    note TEXT NOT NULL
                )
            """)
            db.execute("""CREATE INDEX IF NOT EXISTS idx_observation_reviews
                          ON observation_reviews(run_id, observation_id, id)""")

    def connect(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        return db

    def append(self, run_id, observation_id, expected, analyst, action, note):
        analyst, note = analyst.strip(), note.strip()
        if not analyst or len(analyst) > 80 or not note or len(note) > 2000 or action not in ACTIONS:
            raise ValueError("Enter your name, select a decision, and record a note of up to 2,000 characters.")
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            seen = db.execute("""SELECT coalesce(max(id),0) FROM observation_reviews
                                 WHERE run_id=? AND observation_id=?""", (run_id, observation_id)).fetchone()[0]
            if str(seen) != expected:
                raise ValueError("Another review was recorded. Read the updated history before submitting.")
            db.execute("""INSERT INTO observation_reviews
                          (run_id,observation_id,recorded_at,analyst,action,note) VALUES(?,?,?,?,?,?)""",
                       (run_id, observation_id, now(), analyst, action, note))

    def history(self, run_id, observation_id):
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute("""SELECT * FROM observation_reviews
                        WHERE run_id=? AND observation_id=? ORDER BY id DESC""", (run_id, observation_id))]

    def latest(self):
        with closing(self.connect()) as db:
            rows = db.execute("""SELECT * FROM observation_reviews WHERE id IN
                        (SELECT max(id) FROM observation_reviews GROUP BY run_id,observation_id)""")
            return {(row["run_id"], row["observation_id"]): dict(row) for row in rows}

    def review_dates(self):
        with closing(self.connect()) as db:
            return [dict(row) for row in db.execute("""SELECT run_id,observation_id,min(recorded_at) AS recorded_at
                                   FROM observation_reviews WHERE action='reviewed' GROUP BY run_id,observation_id""")]
