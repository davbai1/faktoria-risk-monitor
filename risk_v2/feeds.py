"""Opt-in public-source monitor. Source receipts and health live outside product databases."""
import json
import re
import sqlite3
import threading
import uuid
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .contracts import Article, digest
from .feed_sources import FeedError, checked_url, fetch, parse_feed
from .resolver import terms

APP_ID = 0x464B4644
MAX_SOURCES = 16
DEFAULT_QUIET_HOURS = 48


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    kind: str
    interval: int
    url: str = ""
    owner: str = ""
    quiet_after_hours: int = DEFAULT_QUIET_HOURS


def integer(value, low, high, field):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{field} must be an integer from {low} to {high}.")
    return value


def parse_owner(value):
    """Return the owner label for a source. Empty means nobody is responsible yet."""
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > 120 or not value.isprintable():
        raise ValueError("owner must be a short readable text.")
    return value.strip()


def quiet_hours(value):
    if value is None:
        return DEFAULT_QUIET_HOURS
    return integer(value, 1, 8760, "quiet_after_hours")


def is_quiet(newest_item, first_success, hours, now):
    """True when the feed has published nothing newer than `hours` ago.

    `newest_item` is the newest publication time seen in any check, whether or not it matched a
    borrower, so a healthy feed full of unrelated news is not quiet while a feed that keeps serving
    the same old items is. A feed with no dated item is measured from its first successful check."""
    baseline = newest_item or first_success
    if not baseline:
        return False
    return now - datetime.fromisoformat(baseline) > timedelta(hours=hours)


def config_fields(value, allowed, location):
    if not isinstance(value, dict) or set(value) - set(allowed):
        raise ValueError(f"Invalid fields in {location}.")


def read_config(path, registry):
    if path is None:
        return [], set(), 30
    try:
        with Path(path).open("rb") as file:
            body = file.read(65537)
        if len(body) > 65536:
            raise ValueError
        data = json.loads(body)
    except (OSError, ValueError, UnicodeError, RecursionError):
        raise ValueError("Cannot read the feed configuration as a bounded JSON file.") from None
    config_fields(data, {"feeds", "watchlist", "interval_minutes", "demo", "demo_owner", "demo_quiet_after_hours"}, "feed configuration")
    interval = integer(data.get("interval_minutes", 30), 5, 1440, "interval_minutes")
    feed_list = data.get("feeds", [])
    if not isinstance(feed_list, list) or len(feed_list) > MAX_SOURCES:
        raise ValueError(f"Configure at most {MAX_SOURCES} RSS/Atom feeds.")
    ids, sources = set(), []
    for entry in feed_list:
        config_fields(entry, {"id", "name", "url", "owner", "quiet_after_hours"}, "feed")
        sid, name, url = (entry.get(field) for field in ("id", "name", "url"))
        if not isinstance(sid, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", sid) or sid in ids:
            raise ValueError("Each feed requires a unique short alphanumeric id.")
        if not isinstance(name, str) or not name.strip() or len(name) > 120 or not name.isprintable():
            raise ValueError("Each feed requires a readable publisher name.")
        checked_url(url, fetching=True)
        sources.append(Source(sid, name.strip(), "rss", interval, url, parse_owner(entry.get("owner")),
                              quiet_hours(entry.get("quiet_after_hours"))))
        ids.add(sid)
    watch = data.get("watchlist", [])
    if not isinstance(watch, list) or len(watch) > 500 or any(
        not isinstance(key, str) or key not in registry.records for key in watch
    ):
        raise ValueError("watchlist must contain at most 500 existing borrower IDs.")
    if len(set(watch)) != len(watch):
        raise ValueError("watchlist contains repeated borrower IDs.")
    demo = data.get("demo", False)
    if type(demo) is not bool:
        raise ValueError("demo must be true or false.")
    if demo:
        sources.append(Source("example:offline", "Offline filing, denial and payroll reports", "demo", interval, "",
                              parse_owner(data.get("demo_owner")), quiet_hours(data.get("demo_quiet_after_hours"))))
    return sources, set(watch), interval


def demo_articles():
    company = "Wespelard Fresh LLC (TIN 5760323889)"
    case = " in Case Q10-101/2026 on 2026-08-03; Court: Northport Commercial Court."
    return [Article("Publisher reports a filing", company + " filed for bankruptcy" + case,
                    "Example Finance Wire", "demo", "2026-08-03T11:00:00+00:00"),
            Article("Publisher challenges filing report", company + " denied filing for bankruptcy" + case,
                    "Example Trade Desk", "demo", "2026-08-04T10:00:00+00:00"),
            Article("Payroll update at Wespelard Fresh", company + " missed its monthly payroll on 2026-08-05.",
                    "Example Finance Wire", "demo", "2026-08-06T09:00:00+00:00")]


def matches_watchlist(registry, article, watched):
    for mention in registry.resolve(article):
        multiword = len(terms(mention.span.text)) >= 2
        for candidate in mention.candidates:
            if not candidate.active_on_publication_date or (watched and candidate.borrower_id not in watched):
                continue
            fields = set(candidate.matched_fields)
            if fields & {"tax_id", "legal_name"}:
                return True
            if "city" in fields and mention.selected_borrower_id == candidate.borrower_id:
                return True
            if multiword and fields & {"approved_alias", "normalized_name"}:
                return True
    return False


class FeedPoller:
    def __init__(self, config_path, state_path, registry, ingest, *, fetcher=None, clock=None):
        self.sources, self.watchlist, self.interval_minutes = read_config(config_path, registry)
        self.path = Path(state_path)
        self.registry = registry
        self.ingest = ingest
        self.fetch = fetcher or fetch
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        self._gate = threading.Lock()
        self._lifecycle = threading.Lock()
        self._stop = threading.Event()
        self._scheduler = None
        self._worker = None
        if self.sources:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._initialize()

    def _connect(self):
        db = sqlite3.connect(str(self.path), timeout=5)
        db.row_factory = sqlite3.Row
        return db

    def _initialize(self):
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            app = db.execute("PRAGMA application_id").fetchone()[0]
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if (app, tables) not in ((0, set()), (APP_ID, {"sources", "receipts"})):
                raise ValueError("Feed state must use its own SQLite database.")
            db.execute(f"PRAGMA application_id = {APP_ID}")
            db.execute("""CREATE TABLE IF NOT EXISTS sources(
                id TEXT PRIMARY KEY, config TEXT NOT NULL, last_checked TEXT, last_success TEXT,
                next_check TEXT, lease_until TEXT, lease_id TEXT, error TEXT, processed INTEGER DEFAULT 0,
                skipped INTEGER DEFAULT 0, duplicates INTEGER DEFAULT 0, invalid INTEGER DEFAULT 0,
                truncated INTEGER DEFAULT 0)""")
            columns = {r[1] for r in db.execute("PRAGMA table_info(sources)")}
            for column in ("last_delivered", "first_success", "newest_item"):
                if column not in columns:
                    db.execute(f"ALTER TABLE sources ADD COLUMN {column} TEXT")
            db.execute("CREATE TABLE IF NOT EXISTS receipts(fingerprint TEXT PRIMARY KEY, run_id TEXT, received TEXT NOT NULL)")
            for source in self.sources:
                config = digest([source.url, source.interval, source.name,
                                 sorted(self.watchlist), self.registry.snapshot_hash])
                db.execute("""INSERT INTO sources(id,config) VALUES(?,?)
                    ON CONFLICT(id) DO UPDATE SET config=excluded.config,next_check=NULL,error=NULL
                    WHERE sources.config!=excluded.config""", (source.id, config))

    def status(self):
        rows = {}
        lease_active = False
        if self.sources:
            with closing(self._connect()) as db:
                rows = {r["id"]: dict(r) for r in db.execute("""SELECT id,last_checked,last_success,last_delivered,first_success,newest_item,
                            next_check,error,processed,skipped,duplicates,invalid,truncated,lease_until FROM sources""")}
            stamp = self.clock().isoformat()
            for source in self.sources:
                until = rows[source.id].pop("lease_until")
                if until and until > stamp:
                    lease_active = True
        now = self.clock()
        sources = []
        for s in self.sources:
            row = rows[s.id]
            # The fictional example source replays fixed August reports, so silence means nothing there.
            quiet = s.kind != "demo" and is_quiet(row["newest_item"], row.pop("first_success"), s.quiet_after_hours, now)
            sources.append({**row, "name": s.name, "kind": s.kind, "interval_minutes": s.interval,
                            "owner": s.owner, "quiet_after_hours": s.quiet_after_hours, "quiet": quiet})
        return {"enabled": bool(sources), "running": self._gate.locked() or lease_active, "interval_minutes": self.interval_minutes,
                "next_check": min((s["next_check"] for s in sources if s["next_check"]), default=None),
                "sources": sources}

    def _claim_source(self, source, force):
        now = self.clock()
        claim = uuid.uuid4().hex
        with closing(self._connect()) as db, db:
            cursor = db.execute("""UPDATE sources SET lease_until=?,lease_id=?,last_checked=?,next_check=?
                WHERE id=? AND (lease_until IS NULL OR lease_until<=?)
                AND (? OR next_check IS NULL OR next_check<=?)""",
                ((now + timedelta(minutes=30)).isoformat(), claim, now.isoformat(),
                 (now + timedelta(minutes=source.interval)).isoformat(), source.id, now.isoformat(),
                 force, now.isoformat()))
            return claim if cursor.rowcount else None

    def _items(self, source):
        if source.kind == "demo":
            return demo_articles(), 0, 0
        if source.kind == "rss":
            return parse_feed(self.fetch(source.url, {"Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml"}),
                              source.name, source.id, source.url)

    def _process_source(self, source, claim):
        counts = dict(processed=0, skipped=0, duplicates=0, invalid=0, truncated=0)
        error = None
        newest = None
        try:
            renew_at = self.clock() + timedelta(minutes=10)
            articles, counts["invalid"], counts["truncated"] = self._items(source)
            newest = max((a.published_at_utc for a in articles), default=None)
            for article in articles:
                if self._stop.is_set():
                    raise FeedError("Source check interrupted; remaining items will be retried.")
                now = self.clock()
                if now >= renew_at:
                    with closing(self._connect()) as db, db:
                        updated = db.execute("UPDATE sources SET lease_until=? WHERE id=? AND lease_id=?",
                                             ((now + timedelta(minutes=30)).isoformat(), source.id, claim))
                        if not updated.rowcount:
                            return
                    renew_at = now + timedelta(minutes=10)
                fingerprint = digest([article.url or article.publication_key, article.content_hash, article.published_at_utc,
                                      self.registry.snapshot_hash])
                with closing(self._connect()) as db:
                    seen = db.execute("SELECT 1 FROM receipts WHERE fingerprint=?", (fingerprint,)).fetchone()
                if seen:
                    counts["duplicates"] += 1
                    continue
                try:
                    eligible = matches_watchlist(self.registry, article, self.watchlist)
                except ValueError:
                    counts["invalid"] += 1
                    continue
                if not eligible:
                    counts["skipped"] += 1
                    continue
                try:
                    result = self.ingest(article)
                    if result.get("status") != "completed" or not result.get("id"):
                        raise ValueError
                except Exception:
                    error = "An intake attempt did not complete. An operator can inspect or retry it in V2."
                    continue
                with closing(self._connect()) as db, db:
                    db.execute("INSERT OR IGNORE INTO receipts VALUES(?,?,?)",
                               (fingerprint, result["id"], self.clock().isoformat()))
                counts["processed"] += 1
        except FeedError as exc:
            error = str(exc)
        except Exception:
            # Provider/transport error messages may contain query text, credentials or article contents.
            error = "Source check failed. Existing articles are retained for the next check."
        finally:
            end = self.clock().isoformat()
            with closing(self._connect()) as db, db:
                db.execute("""UPDATE sources SET lease_until=NULL,lease_id=NULL,error=?,
                             last_success=COALESCE(?,last_success),first_success=COALESCE(first_success,?),
                             last_delivered=COALESCE(?,last_delivered),
                             newest_item=CASE WHEN ? IS NOT NULL AND ? > COALESCE(newest_item,'') THEN ? ELSE newest_item END,
                             processed=?,skipped=?,duplicates=?,invalid=?,truncated=?
                             WHERE id=? AND lease_id=?""", (error, end if not error else None, end if not error else None,
                             end if counts["processed"] else None, newest, newest, newest, counts["processed"],
                             counts["skipped"], counts["duplicates"], counts["invalid"], counts["truncated"], source.id, claim))

    def _cycle(self, force):
        try:
            for source in self.sources:
                if self._stop.is_set():
                    break
                claim = self._claim_source(source, force)
                if claim:
                    self._process_source(source, claim)
        finally:
            self._gate.release()

    def run_once(self):
        if self.sources and not self._stop.is_set() and self._gate.acquire(blocking=False):
            self._cycle(True)
        return self.status()

    def trigger(self):
        """Start a manual check and return immediately; return False if one is active."""
        with self._lifecycle:
            if not self.sources or self._stop.is_set() or not self._gate.acquire(blocking=False):
                return False
            self._worker = threading.Thread(target=self._cycle, args=(True,), name="faktoria-feed-check", daemon=True)
            try:
                self._worker.start()
            except RuntimeError:
                self._gate.release()
                raise
            return True

    def _scheduled(self):
        while not self._stop.is_set():
            if self._gate.acquire(blocking=False):
                self._cycle(False)
            self._stop.wait(15)

    def start(self):
        with self._lifecycle:
            if not self.sources or (self._scheduler and self._scheduler.is_alive()):
                return
            self._stop.clear()
            self._scheduler = threading.Thread(target=self._scheduled, name="faktoria-feed-scheduler", daemon=True)
            self._scheduler.start()

    def stop(self):
        with self._lifecycle:
            self._stop.set()
            threads = [self._scheduler, self._worker]
        for thread in threads:
            if thread and thread is not threading.current_thread():
                thread.join(timeout=3)
