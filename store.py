"""Transactional, repeatable replay and human decisions in local SQLite."""
import csv
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from engine import EVENT_LABELS, assess, same_event_window

BASE = Path(__file__).resolve().parent
SOURCES = BASE / "evidence"
ROUTE_PRIORITY = {"dismiss": 0, "review": 1, "alert": 2}
ACTIONS = {"watch": "Place on watch", "escalate": "Escalate to committee", "close": "Close, no action"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS cases (
 id INTEGER PRIMARY KEY, borrower_id TEXT NOT NULL, event_key TEXT NOT NULL,
 event_type TEXT NOT NULL, route TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'open',
 opened_at TEXT NOT NULL, last_source_at TEXT NOT NULL, deadline TEXT NOT NULL,
 action TEXT DEFAULT '', version INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_event ON cases(event_key);
CREATE TABLE IF NOT EXISTS mentions (
 mention_id TEXT PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
 source_at TEXT NOT NULL, source_name TEXT NOT NULL, source_type TEXT NOT NULL,
 headline TEXT NOT NULL, snippet TEXT NOT NULL, candidate TEXT NOT NULL,
 identity TEXT NOT NULL, route TEXT NOT NULL, reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS credit_flags (
 case_id INTEGER PRIMARY KEY REFERENCES cases(id), borrower_id TEXT NOT NULL,
 action TEXT NOT NULL, assessed_at TEXT NOT NULL, actor TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS journal (
 seq INTEGER PRIMARY KEY, case_id INTEGER NOT NULL REFERENCES cases(id),
 recorded_at TEXT NOT NULL, event_at TEXT NOT NULL, actor TEXT NOT NULL,
 action TEXT NOT NULL, detail TEXT NOT NULL);
"""


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as source:
        return list(csv.DictReader(source))


def registry():
    return {row["borrower_id"]: row for row in read_csv(SOURCES / "borrowers.csv")}


def fixtures():
    with (SOURCES / "demo" / "scenarios.json").open(encoding="utf-8") as source:
        return {s["id"]: s for s in json.load(source)}


def connect(path):
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def initialize(path):
    with closing(connect(path)) as conn:
        conn.executescript(SCHEMA)


def journal(db, case_id, event_at, actor, action, detail):
    recorded = datetime.now(timezone.utc).isoformat(timespec="seconds")
    db.execute("INSERT INTO journal(case_id,recorded_at,event_at,actor,action,detail) VALUES(?,?,?,?,?,?)",
               (case_id, recorded, event_at, actor, action, detail))


def timeless(ts):
    return datetime.fromisoformat(ts).isoformat(sep=" ", timespec="seconds")


def ingest(db, item, borrower):
    existing = db.execute("SELECT case_id FROM mentions WHERE mention_id=?", (item["mention_id"],)).fetchone()
    if existing:
        return existing[0]
    prediction = assess(item, borrower)
    ts = timeless(item["timestamp"])
    event_key = prediction["event_key"]
    candidates = db.execute("SELECT * FROM cases WHERE event_key=? ORDER BY id DESC", (event_key,))
    case = next((c for c in candidates if same_event_window(event_key, c["opened_at"], ts)), None)
    if case:
        case_id = case["id"]
        first, last = min(case["opened_at"], ts), max(case["last_source_at"], ts)
        route = max((prediction["route"], case["route"]), key=ROUTE_PRIORITY.get)
        deadline = (datetime.fromisoformat(first) + timedelta(hours=48)).isoformat(sep=" ")
        db.execute("""UPDATE cases SET route=?, opened_at=?,last_source_at=?,deadline=?,
                      version=version+1 WHERE id=?""", (route, first, last, deadline, case_id))
    else:
        deadline = (datetime.fromisoformat(ts) + timedelta(hours=48)).isoformat(sep=" ")
        case_id = db.execute("""INSERT INTO cases(borrower_id,event_key,event_type,route,opened_at,
                         last_source_at,deadline) VALUES(?,?,?,?,?,?,?)""",
                         (item["matched_borrower_id"], event_key, prediction["event_type"],
                          prediction["route"], ts, ts, deadline)).lastrowid
    db.execute("""INSERT INTO mentions VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
               (item["mention_id"], case_id, ts, item["source_name"], item["source_type"],
                item["headline"], item["snippet"], item["matched_borrower_id"],
                prediction["identity"], prediction["route"], prediction["reason"]))
    journal(db, case_id, ts, "Risk Monitor", "Source linked" if case else "Source routed",
            f"{item['mention_id']} · {item['source_name']} · {prediction['route']}. {prediction['reason']}")
    return case_id


def ingest_batch(path, rows, borrowers):
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        return [ingest(db, row, borrowers.get(row["matched_borrower_id"], {})) for row in rows]


def scenario_rows(scenario):
    source = {r["mention_id"]: r for r in read_csv(SOURCES / "demo" / "mentions.csv")}
    return [source[mid] for mid in scenario["mention_ids"]]


def record_decision(path, case_id, expected_version, actor, action, event_type, note, confirmed, replay_time=None):
    if not (1 <= len(actor.strip()) <= 80 and 3 <= len(note.strip()) <= 2000):
        raise ValueError("Enter an analyst name (up to 80 characters) and a note of 3–2,000 characters.")
    if action not in ACTIONS or event_type not in EVENT_LABELS:
        raise ValueError("Select an action and event type from the list.")
    if action in ("watch", "escalate") and (not confirmed or event_type == "unknown"):
        raise ValueError("Confirm the borrower and choose the identified event type to watch or escalate.")
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        case = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if not case:
            raise ValueError("This case does not exist.")
        if expected_version != case["version"]:
            raise ValueError("This case changed. Reload the case before saving.")
        if case["state"] == "assessed":
            raise ValueError("A signed decision is already on file.")
        # Event time belongs to the historical playback clock. recorded_at is actual UTC.
        last_source = datetime.fromisoformat(case["last_source_at"])
        try:
            when = datetime.fromisoformat(replay_time) if replay_time else last_source + timedelta(minutes=15)
            if when < last_source:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError("Choose a local replay time at or after the latest source.") from None
        event_at = when.isoformat(sep=" ", timespec="seconds")
        db.execute("""UPDATE cases SET event_type=?,state='assessed',action=?,version=version+1
                      WHERE id=?""", (event_type, action, case_id))
        if action in ("watch", "escalate"):
            db.execute("INSERT INTO credit_flags VALUES(?,?,?,?,?)",
                       (case_id, case["borrower_id"], action, event_at, actor.strip()))
        correction = "Recovered from intake archive. " if case["route"] == "dismiss" and action != "close" else ""
        who = "Borrower confirmed. " if confirmed else "Borrower not confirmed. "
        journal(db, case_id, event_at, actor.strip(), ACTIONS[action],
                f"{correction}{who}{EVENT_LABELS[event_type]}. {note.strip()}")
