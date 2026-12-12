#!/usr/bin/env python3
"""Run Faktoria Risk Monitor and its optional news collector."""
import argparse
import hmac
import json
import os
import re
import secrets
import tempfile
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import model_layer
import store
import views
from workspace import get_page, post_page
from workspace_data import ReviewJournal
from risk_v2.feeds import FeedPoller
from risk_v2.resolver import Registry
from risk_v2.storage import IntakeStore, process_article
from engine import MODEL_VERSION

DEFAULT_DB = Path.home() / ".faktoria-risk-monitor" / "monitor-v1.sqlite3"


def replay_model():
    """The local model for V1 replay intake, only when FAKTORIA_LLM_PROVIDER=ollama. Otherwise none."""
    if os.getenv("FAKTORIA_LLM_PROVIDER", "off").lower().strip() == "ollama":
        return model_layer.load("ollama")
    return None


class Monitor(BaseHTTPRequestHandler):
    def send(self, code, body, mime="text/html; charset=utf-8", location=None):
        body = body.encode() if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; form-action 'self'; frame-ancestors 'none'")
        self.send_header("Cache-Control", "no-store")
        if location:
            self.send_header("Location", location)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        return True

    def case_page(self, case_id, error=""):
        with closing(store.connect(self.server.db_path)) as db:
            c = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
            if c is None:
                return self.send(404, views.surface("Missing case", views.title("Case not found")))
            source_order = "rowid DESC" if c["state"] == "reopened" else "source_at,mention_id"
            sources = db.execute(f"SELECT * FROM mentions WHERE case_id=? ORDER BY {source_order}", (case_id,)).fetchall()
            flag = db.execute("SELECT * FROM credit_flags WHERE case_id=?", (case_id,)).fetchone()
            journal = db.execute("SELECT * FROM journal WHERE case_id=? ORDER BY seq DESC", (case_id,)).fetchall()
        source_ids = {row["mention_id"] for row in sources}
        packet = next((s for s in self.server.scenarios.values() if source_ids.intersection(s["mention_ids"])), None)
        # Keep a later independent source outside the automated evidence packet.
        body = views.case_detail(c, sources, journal, self.server.borrowers.get(c["borrower_id"], {}),
                                 packet, self.server.token, error, flag)
        return self.send(422 if error else 200, body)

    def local_host(self):
        host = self.headers.get("Host", "").lower().split(":", 1)[0]
        if host in {"127.0.0.1", "localhost"}:
            return True
        self.send(400, "Use the printed localhost address.", "text/plain")
        return False

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if not self.local_host():
            return
        target = urlsplit(self.path)
        if target.path == "/style.css":
            return self.send(200, (store.BASE / "style.css").read_bytes(), "text/css; charset=utf-8")
        assets = {"/workspace.css": ("workspace.css", "text/css"), "/workspace.js": ("workspace.js", "text/javascript")}
        if target.path in assets:
            filename, mime = assets[target.path]
            return self.send(200, (store.BASE / filename).read_bytes(), mime + "; charset=utf-8")
        if target.path == "/replay":
            tab = parse_qs(target.query).get("view", ["queue"])[0]
            if tab not in ("queue", "archive", "assessed"):
                tab = "queue"
            query = parse_qs(target.query).get("q", [""])[0].strip()[:160]
            with closing(store.connect(self.server.db_path)) as db:
                rows = db.execute("""SELECT c.*, count(m.mention_id) sources,
                    group_concat(m.headline || ' ' || m.snippet || ' ' || m.source_name, ' ') texts FROM cases c
                    LEFT JOIN mentions m ON m.case_id=c.id GROUP BY c.id ORDER BY c.deadline, c.id""").fetchall()
            return self.send(200, views.home(rows, self.server.borrowers, self.server.scenarios, tab, query))
        if m := re.fullmatch(r"/case/(\d+)", target.path):
            return self.case_page(int(m[1]))
        if m := re.fullmatch(r"/input/([a-z]+)", target.path):
            if s := self.server.scenarios.get(m[1]):
                return self.send(200, views.intake(s, store.scenario_rows(s), self.server.borrowers[s["borrower_id"]], self.server.token))
        try:
            params = {k: v[0] for k, v in parse_qs(target.query, max_num_fields=16).items()}
        except ValueError:
            return self.send(400, "Invalid query.", "text/plain")
        if (response := get_page(self, target.path, params)) is not None:
            return response
        return self.send(404, views.surface("Missing page", views.title("Page not found")))

    def do_POST(self):
        if not self.local_host():
            return
        if self.headers.get("Content-Type", "").split(";")[0] != "application/x-www-form-urlencoded":
            return self.send(415, "Use the form in Risk Monitor.", "text/plain")
        path = urlsplit(self.path).path
        try:
            size = int(self.headers.get("Content-Length", 0))
            limit = 640_000 if path == "/intake" else 32_768
            if not 0 < size <= limit:
                return self.send(413, "Form is too large.", "text/plain")
            fields = {k: v[0] for k, v in parse_qs(self.rfile.read(size).decode("utf-8"), max_num_fields=12).items()}
        except (ValueError, UnicodeError):
            return self.send(400, "Invalid form.", "text/plain")
        if not hmac.compare_digest(fields.get("token", "").encode(), self.server.token.encode()):
            return self.send(403, "Refresh the page and submit the form again.", "text/plain")
        if (response := post_page(self, path, fields)) is not None:
            return response
        if m := re.fullmatch(r"/run/([a-z]+)", path):
            if s := self.server.scenarios.get(m[1]):
                ids = store.ingest_batch(self.server.db_path, store.scenario_rows(s), self.server.borrowers,
                                         model=replay_model())
                return self.send(303, "", location=f"/case/{ids[0]}")
        if m := re.fullmatch(r"/case/(\d+)/assess", path):
            case_id = int(m[1])
            try:
                store.record_decision(self.server.db_path, case_id, int(fields.get("version", "-1")),
                                      fields.get("actor", ""), fields.get("action", ""), fields.get("event_type", ""),
                                      fields.get("note", ""), fields.get("confirmed") == "yes", fields.get("replay_time"))
            except ValueError as exc:
                return self.case_page(case_id, str(exc))
            return self.send(303, "", location=f"/case/{case_id}#audit")
        return self.send(404, "Unknown action.", "text/plain")


def smoke():
    b = store.registry()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "smoke.sqlite3"
        store.initialize(path)
        cs = {}
        for label, packet in store.fixtures().items():
            inputs = store.scenario_rows(packet)
            ids = store.ingest_batch(path, inputs, b)
            if len(set(ids)) != 1 or ids != store.ingest_batch(path, inputs, b):
                raise ValueError(f"{label}: input replay did not yield one stable case")
            with closing(store.connect(path)) as db:
                cs[label] = db.execute("SELECT * FROM cases WHERE id=?", (ids[0],)).fetchone()
                count = db.execute("SELECT count(*) FROM mentions WHERE case_id=?", (ids[0],)).fetchone()[0]
            if count != len(inputs):
                raise ValueError(f"{label}: source count differs")
            print(f"{label}: {cs[label]['route']} / {cs[label]['event_type']} / {count} source(s)")
        if (cs["typical"]["route"], cs["hard"]["route"], cs["failure"]["route"]) != ("alert", "alert", "dismiss"):
            raise ValueError("The rehearsal routes have changed.")
        failure = cs["failure"]
        store.record_decision(path, failure["id"], failure["version"], "Smoke analyst", "escalate",
                              "delayed_wages", "Inspector confirmed the tax ID and arrears.", True)
        with closing(store.connect(path)) as db:
            assertion = db.execute("SELECT state, action FROM cases WHERE id=?", (failure["id"],)).fetchone()
            entries = db.execute("SELECT count(*) FROM journal WHERE case_id=?", (failure["id"],)).fetchone()[0]
            flag = db.execute("SELECT borrower_id FROM credit_flags WHERE case_id=?", (failure["id"],)).fetchone()
            if tuple(assertion) != ("assessed", "escalate") or entries != 2 or flag[0] != failure["borrower_id"]:
                raise ValueError("Signed correction was not retained.")
    print("PASS · three demo paths, duplicate replay and signed recovery · " + MODEL_VERSION)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="Local SQLite path")
    parser.add_argument("--v2-db", type=Path, help="Local V2 article and observation database")
    parser.add_argument("--borrowers-csv", type=Path, help="V2 borrower registry CSV (defaults to the fictional course registry)")
    parser.add_argument("--sources", type=Path, help="JSON configuration for automatic news collection")
    parser.add_argument("--poll-once", action="store_true", help="Check configured news sources once, print the result and exit")
    parser.add_argument("--port", type=int, default=8765, help="Loopback port (default 8765)")
    parser.add_argument("--check", action="store_true", help="Run the four rehearsal sources in a temporary database and exit")
    parser.add_argument("--import-csv", type=Path, metavar="MENTIONS", help="Import source CSV against the included registry, then exit")
    args = parser.parse_args()
    if args.check:
        smoke()
        return
    if args.import_csv:
        args.db.parent.mkdir(exist_ok=True, parents=True)
        store.initialize(args.db)
        borrowers = store.registry()
        rows = store.read_csv(args.import_csv)
        required = {"mention_id", "matched_borrower_id", "timestamp", "headline", "snippet", "source_type", "source_name"}
        if not rows or not required.issubset(rows[0]):
            parser.error("Input needs at least one mention with the source CSV headers.")
        ids = store.ingest_batch(args.db, rows, borrowers)
        print(f"Processed {len(rows)} mention(s) across {len(set(ids))} case(s).")
        return
    try:
        replay_model()  # fail at start-up if the model settings are invalid (non-loopback URL, bad name)
    except ValueError as error:
        parser.error(str(error))
    v2_path = args.v2_db or (args.db.with_name("monitor-v2.sqlite3") if args.db == DEFAULT_DB else
                             args.db.with_name(args.db.stem + "-v2.sqlite3"))
    if args.poll_once and not args.sources:
        parser.error("--poll-once requires --sources.")
    v2_path.parent.mkdir(exist_ok=True, parents=True)
    try:
        registry_v2 = Registry.from_csv(args.borrowers_csv or store.SOURCES / "borrowers.csv")
        intake = IntakeStore(v2_path)
        poller = FeedPoller(
            args.sources,
            v2_path.with_name(v2_path.stem + "-sources.sqlite3"),
            registry_v2,
            lambda article: process_article(intake, registry_v2, article, retry_failed=True),
        )
        if args.borrowers_csv and any(source.kind == "demo" for source in poller.sources):
            parser.error("Use a fictional test source with the built-in course registry.")
        if args.poll_once:
            poller.run_once()
            print(json.dumps(poller.status(), ensure_ascii=False, indent=2))
            return
        reviews = ReviewJournal(v2_path.with_name(v2_path.stem + "-reviews.sqlite3"))
    except (OSError, ValueError) as error:
        parser.error(str(error))
    args.db.parent.mkdir(exist_ok=True, parents=True)
    store.initialize(args.db)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Monitor)
    server.db_path = args.db
    server.borrowers = store.registry()
    server.registry_v2 = registry_v2
    server.demo_registry = args.borrowers_csv is None
    server.intake = intake
    server.poller = poller
    server.reviews = reviews
    server.scenarios = store.fixtures()
    server.token = secrets.token_urlsafe(24)
    print(f"Faktoria Risk Monitor  ·  http://127.0.0.1:{server.server_port}", flush=True)
    print(f"Articles: {v2_path}  ·  Analyst reviews: {reviews.path}  ·  Stop with Ctrl+C", flush=True)
    try:
        poller.start()
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        poller.stop()
        server.server_close()


if __name__ == "__main__":
    main()
