"""Transactional, repeatable replay and human decisions in local SQLite."""
import csv
import json
import re
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import engine
from engine import EVENT_LABELS, same_event_window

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


def needs_reassessment(db, case, item, route):
    if case["state"] != "assessed" or route == "dismiss":
        return False
    if ROUTE_PRIORITY[route] > ROUTE_PRIORITY[case["route"]]:
        return True

    def normalized(text):
        return " ".join(text.casefold().split())

    headline, snippet = normalized(item["headline"]), normalized(item["snippet"])
    # Aggregators label an excerpt with an ellipsis and sometimes the original outlet.
    # A later full article may add evidence that was absent from the earlier excerpt.
    excerpt = re.fullmatch(r"(.{60,}?)(?:…|\.\.\.)(?:\s*\(source:[^)]*\))?", snippet)
    prior = db.execute("SELECT headline,snippet,route FROM mentions WHERE case_id=?", (case["id"],))
    for source in prior:
        if ROUTE_PRIORITY[source["route"]] >= ROUTE_PRIORITY[route] and normalized(source["headline"]) == headline:
            previous = normalized(source["snippet"])
            if previous == snippet or (excerpt and previous.startswith(excerpt[1].rstrip())):
                return False
    return True


REPEAT_WINDOW = timedelta(days=7)
ROUTE_WORDS = {"alert": "alert", "review": "review", "dismiss": "archived"}


def wants_model(prediction, item, borrower):
    """The model reads a source only when the rules found no event for an active borrower."""
    return (prediction["event_type"] == "unknown" and bool(borrower)
            and engine.active(borrower, str(item.get("timestamp", ""))[:10]))


def claimants(item):
    return engine.parties(engine.CLAIMANT, f"{item['headline']}. {item['snippet']}".lower())


def repeat_claim(db, prediction, item, ts):
    """Repeat rule: a second court filing (another docket) from a different creditor within seven days.

    Both filings must carry a docket, so a news story and the filing it reports are never counted
    as two claims. A case the analyst closed does not count, and a known same claimant does not count.
    """
    if not prediction.get("repeat_rule") or prediction["route"] != "review" or "/docket/" not in prediction["event_key"]:
        return False
    when = datetime.fromisoformat(ts)
    mine = claimants(item)
    for other in db.execute("""SELECT id,opened_at FROM cases WHERE borrower_id=? AND event_type='court_claim'
                               AND route!='dismiss' AND event_key!=? AND event_key LIKE '%/docket/%'
                               AND NOT (state='assessed' AND action='close')""",
                            (prediction["borrower_id"], prediction["event_key"])):
        if abs(datetime.fromisoformat(other["opened_at"]) - when) > REPEAT_WINDOW:
            continue
        theirs = set()
        for source in db.execute("SELECT headline,snippet FROM mentions WHERE case_id=?", (other["id"],)):
            theirs |= claimants(source)
        if mine and theirs and mine & theirs:
            continue
        return True
    return False


def ingest(db, item, borrower, rules=None, model=None):
    """Route one source.

    `rules` defaults to the current release; the scorer can pass engine_v1 for the baseline.
    `model` is an optional model_layer reviewer. It reads a source only when the rules found
    no event, and its proposal counts only if its quote is found in the source text.
    """
    existing = db.execute("SELECT case_id FROM mentions WHERE mention_id=?", (item["mention_id"],)).fetchone()
    if existing:
        return existing[0]
    rules = rules or engine
    prediction = rules.assess(item, borrower)
    model_note, model_added = None, False
    if model is not None and rules is engine and wants_model(prediction, item, borrower):
        proposal = model.review(item)
        if proposal and proposal.get("accepted"):
            hinted = rules.assess(item, borrower, event_hint=proposal["event_type"])
            prediction = {**hinted, "reason": f"Local model addition, quote checked against the source. {hinted['reason']}"}
            model_added = hinted["event_type"] != "unknown"
            model_note = f"Model {proposal.get('model', '')} proposed {proposal['event_type']}: “{proposal.get('quote', '')}”. Quote found in the source."
        elif proposal:
            model_note = f"Model {proposal.get('model', '')} proposal rejected: {proposal.get('rejection', 'not supported by the source')}."
    ts = timeless(item["timestamp"])
    if repeat_claim(db, prediction, item, ts):
        prediction = {**prediction, "route": "alert",
                      "reason": "A second court filing from a different creditor within seven days (repeat rule)."}
    if model_added and prediction["route"] == "alert":
        # A model addition only opens a case for review; it never raises an automatic alert.
        prediction = {**prediction, "route": "review",
                      "reason": prediction["reason"] + " Model additions go to review, not to an automatic alert."}
    event_key = prediction["event_key"]
    candidates = db.execute("SELECT * FROM cases WHERE event_key=? ORDER BY id DESC", (event_key,))
    case = next((c for c in candidates if same_event_window(event_key, c["opened_at"], ts)), None)
    reopen = False
    if case:
        case_id = case["id"]
        reopen = needs_reassessment(db, case, item, prediction["route"])
        first, last = min(case["opened_at"], ts), max(case["last_source_at"], ts)
        route = max((prediction["route"], case["route"]), key=ROUTE_PRIORITY.get)
        deadline = (datetime.fromisoformat(first) + timedelta(hours=48)).isoformat(sep=" ")
        db.execute("""UPDATE cases SET route=?,opened_at=?,last_source_at=?,deadline=?,state=?,
                      version=version+1 WHERE id=?""",
                   (route, first, last, deadline, "reopened" if reopen else case["state"], case_id))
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
            f"{item['mention_id']} · {item['source_name']} · {ROUTE_WORDS[prediction['route']]}. {prediction['reason']}")
    if model_note:
        journal(db, case_id, ts, "Local model", "Model proposal", model_note)
    if reopen:
        journal(db, case_id, ts, "Risk Monitor", "Reassessment requested",
                f"{item['mention_id']} from {item['source_name']} requires another assessment. "
                f"Previous decision: {ACTIONS[case['action']]}.")
    return case_id


class _Answered:
    """Model answers fetched before the write transaction, so a slow model never holds the database lock."""

    def __init__(self, answers):
        self.answers = answers

    def review(self, item):
        return self.answers.get(item["mention_id"])


def ingest_batch(path, rows, borrowers, model=None):
    if model is not None:
        answers = {}
        for row in rows:
            borrower = borrowers.get(row["matched_borrower_id"], {})
            if wants_model(engine.assess(row, borrower), row, borrower):
                answers[row["mention_id"]] = model.review(row)
        model = _Answered(answers)
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        return [ingest(db, row, borrowers.get(row["matched_borrower_id"], {}), model=model) for row in rows]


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
        # A late-arriving report may predate a decision already made on the replay clock.
        latest_event = db.execute("SELECT MAX(event_at) FROM journal WHERE case_id=?", (case_id,)).fetchone()[0]
        earliest = datetime.fromisoformat(max(case["last_source_at"], latest_event or ""))
        try:
            when = datetime.fromisoformat(replay_time) if replay_time else earliest + timedelta(minutes=15)
            if when < earliest:
                raise ValueError
        except (ValueError, TypeError):
            raise ValueError("Choose a local replay time at or after the latest source or signed decision.") from None
        event_at = when.isoformat(sep=" ", timespec="seconds")
        had_credit_flag = case["state"] == "reopened" and case["action"] in ("watch", "escalate")
        if action == "close" and had_credit_flag and not confirmed:
            raise ValueError("Confirm the borrower's identity before clearing the existing credit flag.")
        db.execute("""UPDATE cases SET event_type=?,state='assessed',action=?,version=version+1
                      WHERE id=?""", (event_type, action, case_id))
        if action in ("watch", "escalate"):
            db.execute("""INSERT INTO credit_flags VALUES(?,?,?,?,?) ON CONFLICT(case_id) DO UPDATE SET
                          action=excluded.action,assessed_at=excluded.assessed_at,actor=excluded.actor""",
                       (case_id, case["borrower_id"], action, event_at, actor.strip()))
        correction = "Recovered from intake archive. " if case["route"] == "dismiss" and action != "close" else ""
        if action == "close" and had_credit_flag:
            db.execute("DELETE FROM credit_flags WHERE case_id=?", (case_id,))
            correction = "Previous credit flag cleared. "
        who = "Borrower confirmed. " if confirmed else "Borrower not confirmed. "
        journal(db, case_id, event_at, actor.strip(), ACTIONS[action],
                f"{correction}{who}{EVENT_LABELS[event_type]}. {note.strip()}")
