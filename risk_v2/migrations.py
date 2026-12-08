"""Additive schema migration; preserve source and processing history."""
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

SCHEMA_VERSION = 2
EVENT_SCHEMA = (
    "ALTER TABLE processing_runs ADD COLUMN extractor_version TEXT",
    """CREATE TABLE event_observations (
        run_id TEXT NOT NULL REFERENCES processing_runs(id), observation_id TEXT NOT NULL,
        event_type TEXT NOT NULL, claim TEXT NOT NULL, borrower_id TEXT,
        participant_id TEXT, counterparty_id TEXT, details_json TEXT NOT NULL,
        PRIMARY KEY(run_id,observation_id),
        FOREIGN KEY(run_id,participant_id) REFERENCES entity_mentions(run_id,participant_id),
        FOREIGN KEY(run_id,counterparty_id) REFERENCES entity_mentions(run_id,participant_id))""",
    "CREATE INDEX idx_observation_borrower ON event_observations(borrower_id,event_type)",
)


def add_event_schema(db):
    for statement in EVENT_SCHEMA:
        db.execute(statement)
    for action in ("UPDATE", "DELETE"):
        db.execute(f"""CREATE TRIGGER immutable_events_{action.lower()} BEFORE {action} ON event_observations
                       BEGIN SELECT RAISE(ABORT, 'Event observations are immutable'); END""")
    db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


def backup_schema1(path):
    """Caller holds BEGIN IMMEDIATE; a separate reader snapshots the pre-migration DB."""
    backup = Path(str(path) + f".schema1-{uuid.uuid4().hex}.bak")
    # SQLite's backup API includes committed WAL data, unlike copying the main file.
    with closing(sqlite3.connect(path, timeout=15)) as source, closing(sqlite3.connect(backup)) as target:
        source.backup(target)
        if target.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Database backup integrity check failed; migration was not applied.")
    return str(backup)
