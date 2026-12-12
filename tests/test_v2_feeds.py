import gzip
import json
import os
import socket
import sqlite3
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

from risk_v2 import feed_sources
from risk_v2.feed_sources import FeedError, MAX_BYTES, MAX_ENTRIES, canonical_url, fetch, parse_feed
from risk_v2.feeds import FeedPoller
from risk_v2.resolver import Registry
from risk_v2.storage import IntakeStore, process_article


RSS_URL = "https://news.example.com/feed"
RSS_CONFIG = {"feeds": [{"id": "test", "name": "Test News", "url": RSS_URL}]}
STAMP = "Wed, 05 Aug 2026 10:00:00 +0300"
REGISTRY = Registry([
    {"borrower_id": "B10001", "name": "Wespelard Fresh LLC", "tax_id": "5760323889"},
    {"borrower_id": "B2", "name": "Copper Fruit LLC", "tax_id": "1112223334"},
    {"borrower_id": "B3", "name": "Inactive Fruit LLC", "active_to": "2025-01-01"},
])


def item(title="Wespelard Fresh LLC", link="https://news.example.com/report", body="A report.", date=STAMP):
    return f"<item><title>{escape(title)}</title><link>{escape(link)}</link><description>{escape(body)}</description><pubDate>{escape(date)}</pubDate></item>"


def rss(*items):
    return ("<rss><channel>" + "".join(items) + "</channel></rss>").encode()


class SourceFormatTests(unittest.TestCase):
    def test_atom_full_text_metadata_and_external_id(self):
        atom = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
          <title>News</title><link rel="self" href="/api"/><link rel="alternate" href="/story?utm_source=x&amp;id=5#share"/>
          <summary>Short</summary><content type="html">&lt;b&gt;Entire article&lt;/b&gt;&lt;script&gt;hidden&lt;/script&gt;</content>
          <id>old-link</id><published>2026-08-03T10:00:00+05:00</published><updated>2026-09-04T10:00:00Z</updated>
          </entry><entry><id>urn:demo:10</id><title>Guid only</title><updated>2026-08-03T05:00:00Z</updated></entry></feed>"""
        (first, second), invalid, truncated = parse_feed(atom, "Publisher", "foo", RSS_URL)
        self.assertEqual((invalid, truncated), (0, 0))
        self.assertEqual((first.url, first.body), ("https://news.example.com/story?id=5", "Entire article"))
        self.assertEqual(first.published_at, "2026-08-03T10:00:00+05:00")
        self.assertEqual(first.published_at_utc, "2026-08-03T05:00:00+00:00")
        self.assertEqual((second.external_id, second.source_id), ("urn:demo:10", "feed:foo"))

    def test_rss_encoded_full_content_has_priority_and_is_bounded(self):
        content = item().replace("</item>", "<c:encoded xmlns:c='http://purl.org/rss/1.0/modules/content/'>"
                                  + "x" * 14000 + "</c:encoded></item>")
        (article,), invalid, _ = parse_feed(rss(content, item(date="yesterday")), "Wire", "rss", RSS_URL)
        self.assertEqual((len(article.body), article.body[:1], invalid), (12000, "x", 1))
        self.assertEqual(article.published_at, "2026-08-05T10:00:00+03:00")

    def test_atom_prefers_first_html_link_and_does_not_replace_naive_publication_time(self):
        atom = b"""<feed><entry><title>Gazette</title>
          <link rel="alternate" type="application/json" href="/data.json"/>
          <link rel="alternate" type="text/html" href="/notice/1234"/>
          <link rel="alternate" type="text/html" href="/data.html?view=linked-data"/>
          <content type="xhtml"><div>Publisher <b>story</b><script>hidden</script></div></content>
          <published>2026-12-08T13:10:16Z</published><updated>2026-12-08T22:00:00Z</updated></entry></feed>"""
        (article,), invalid, _ = parse_feed(atom, "Gazette", "gazette", RSS_URL)
        self.assertEqual((article.url, article.body, invalid), ("https://news.example.com/notice/1234", "Publisher story", 0))
        invalid_zone = atom.replace(b"13:10:16Z", b"13:10:16")
        self.assertEqual(parse_feed(invalid_zone, "Gazette", "gazette", RSS_URL), ([], 1, 0))

    def test_rss_guid_permalink_and_embedded_items(self):
        xml = f"""<item><guid>https://portal.example.org/story</guid><title>Update</title>
        <description>News <item><title>Embedded text</title></item></description><pubDate>{STAMP}</pubDate></item>"""
        (article,), invalid, _ = parse_feed(rss(xml), "Wire", "rss", RSS_URL)
        self.assertEqual((article.url, article.source_id, article.body, invalid),
                         ("https://portal.example.org/story", "publisher:news.example.com", "News Embedded text", 0))

    def test_payload_structure_and_entry_limits(self):
        for bad in (b" " * (MAX_BYTES + 1), b"<!DOCTYPE rss><rss/>", b"<rss>" + b"<x/>" * 8100 + b"</rss>",
                    b"<rss>" + b"<x>" * 33 + b"</x>" * 33 + b"</rss>", b"<html/>", b"<rss"):
            with self.subTest(prefix=bad[:12]), self.assertRaises(FeedError):
                parse_feed(bad, "Wire", "test", RSS_URL)
        articles, invalid, truncated = parse_feed(rss(*[item()] * (MAX_ENTRIES + 4)), "Wire", "test", RSS_URL)
        self.assertEqual((len(articles), invalid, truncated), (MAX_ENTRIES, 0, 4))

    def test_safe_destination_checks_and_canonical_identity(self):
        self.assertEqual(canonical_url("https://News.Example.com:443/a?utm_source=x&id=2#top"),
                         "https://news.example.com/a?id=2")
        self.assertEqual(canonical_url("https://news.example.com/a?Sig=a%20b%2Fc&key=x"),
                         "https://news.example.com/a?Sig=a%20b%2Fc&key=x")
        with patch("risk_v2.feed_sources.socket.getaddrinfo") as resolve:
            for url in ("http://example.com/feed", "https://127.0.0.1/feed", "https://[::1]/feed",
                        "https://user:pass@example.com/feed", "https://example.com:444/feed"):
                with self.subTest(url=url), self.assertRaises(FeedError):
                    fetch(url)
            resolve.assert_not_called()
            resolve.return_value = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))]
            with patch("risk_v2.feed_sources.socket.socket") as connect, self.assertRaises(FeedError):
                fetch(RSS_URL)
            connect.assert_not_called()

    def test_redirect_is_origin_bound_and_compressed_response_is_bounded(self):
        with patch.object(feed_sources, "_public_socket") as connect, \
                patch.object(feed_sources.ssl, "create_default_context"), \
                patch.object(feed_sources.http.client, "HTTPSConnection") as https:
            response = https.return_value.getresponse.return_value
            response.status = 302
            response.getheader.side_effect = lambda name: {"Location": "https://other.example.com/feed"}.get(name)
            with self.assertRaisesRegex(FeedError, "redirected"):
                fetch(RSS_URL, {"X-Subscription-Token": "token"})
            self.assertEqual(connect.call_count, 1)
            response.status = 200
            response.getheader.side_effect = lambda name: {"Content-Encoding": "gzip"}.get(name)
            response.read1.side_effect = [gzip.compress(b"x" * (MAX_BYTES + 1)), b""]
            with self.assertRaisesRegex(FeedError, "Inflated"):
                fetch(RSS_URL)


class FeedPollerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.config = self.root / "feeds.json"
        self.state = self.root / "state.sqlite"
        self.clock = datetime(2026, 8, 6, 12, tzinfo=timezone.utc)
        self.accepted = []
        self.payload = rss(item())

    def poller(self, config, fetcher=None, ingest=None, registry=REGISTRY):
        self.config.write_text(json.dumps(config), encoding="utf-8")
        def receive(article):
            self.accepted.append(article)
            return {"id": "run" + str(len(self.accepted)), "status": "completed"}
        return FeedPoller(self.config, self.state, registry, ingest or receive,
                          fetcher=fetcher or (lambda url, headers: self.payload), clock=lambda: self.clock)

    def test_disabled_has_no_network_or_state(self):
        network = MagicMock()
        poller = FeedPoller(None, self.state, REGISTRY, MagicMock(), fetcher=network)
        poller.start()
        self.assertFalse(poller.trigger())
        self.assertEqual(poller.run_once()["sources"], [])
        self.assertFalse(self.state.exists())
        network.assert_not_called()

    def test_watchlist_deduplicates_across_restart_and_accepts_revisions(self):
        tracked = "https://news.example.com/report?id=3&utm_campaign=test"
        self.payload = rss(item(link=tracked), item(link="https://news.example.com/report?id=3"),
                           item(title="Copper Fruit LLC"), item(title="Unrelated supplier"), item(title="Inactive Fruit LLC"))
        cfg = {**RSS_CONFIG, "watchlist": ["B10001"]}
        poller = self.poller(cfg)
        row = poller.run_once()["sources"][0]
        self.assertEqual((row["processed"], row["duplicates"], row["skipped"]), (1, 1, 3))
        self.assertEqual(row["next_check"], (self.clock + timedelta(minutes=30)).isoformat())
        poller = self.poller(cfg)
        self.assertEqual(poller.run_once()["sources"][0]["duplicates"], 2)
        self.payload = rss(item(link=tracked, body="Correction from the publisher."))
        self.assertEqual(poller.run_once()["sources"][0]["processed"], 1)
        self.assertEqual(len(self.accepted), 2)
        self.assertEqual(self.accepted[0].publication_key, self.accepted[1].publication_key)

    def test_failure_retains_health_without_exposing_provider_details(self):
        poller = self.poller(RSS_CONFIG)
        success = poller.run_once()["sources"][0]["last_success"]
        self.clock += timedelta(minutes=5)
        poller.fetch = MagicMock(side_effect=RuntimeError("secret query and credentials"))
        failed = poller.run_once()["sources"][0]
        self.assertTrue(failed["error"])
        self.assertNotIn("secret", failed["error"])
        self.assertEqual(failed["last_success"], success)
        self.assertEqual(failed["last_checked"], self.clock.isoformat())

    def test_generic_token_is_insufficient_but_supported_and_strong_ambiguous_names_enter(self):
        registry = Registry([{"borrower_id": "X1", "name": "Express LLC", "city": "Gorham"},
                             {"borrower_id": "X2", "name": "Express Ltd", "city": "Hartwell"},
                             {"borrower_id": "Y1", "name": "Copper Fruit LLC"},
                             {"borrower_id": "Y2", "name": "Copper Fruit Ltd"}])
        self.payload = rss(item(title="American Express issues an update", link="https://example.com/a"),
                           item(title="Express LLC reports", link="https://example.com/b"),
                           item(title="Express in Gorham reports", link="https://example.com/c"),
                           item(title="Copper Fruit reports", link="https://example.com/d"))
        row = self.poller(RSS_CONFIG, registry=registry).run_once()["sources"][0]
        self.assertEqual((row["processed"], row["skipped"]), (3, 1))
        self.assertEqual(registry.resolve(self.accepted[-1])[0].status, "ambiguous")

    def test_bad_intake_does_not_starve_later_entries_or_create_receipt(self):
        self.payload = rss(item(link="https://example.com/a"), item(link="https://example.com/b"))
        callback = MagicMock(side_effect=[{"status": "failed", "id": "first"}, {"status": "completed", "id": "second"},
                                          {"status": "completed", "id": "retry"}])
        poller = self.poller(RSS_CONFIG, ingest=callback)
        first = poller.run_once()["sources"][0]
        self.assertEqual(first["processed"], 1)
        self.assertIsNotNone(first["error"])
        second = poller.run_once()["sources"][0]
        self.assertEqual((second["processed"], second["duplicates"], second["error"]), (1, 1, None))

    def test_run_now_marks_running_and_respects_other_process_lease(self):
        entered, release, finished = threading.Event(), threading.Event(), threading.Event()
        def waiting_fetch(url, headers):
            entered.set()
            release.wait(5)
            finished.set()
            return self.payload
        first = self.poller(RSS_CONFIG, fetcher=waiting_fetch)
        second = self.poller(RSS_CONFIG, fetcher=MagicMock(side_effect=AssertionError))
        try:
            self.assertTrue(first.trigger())
            self.assertTrue(entered.wait(2))
            self.assertTrue(first.status()["running"])
            self.assertTrue(second.status()["running"])
            self.assertFalse(first.trigger())
            second.run_once()
            second.fetch.assert_not_called()
        finally:
            release.set()
        self.assertTrue(finished.wait(2))
        first._worker.join(3)
        self.assertFalse(first.status()["running"])
        self.assertEqual(first.status()["sources"][0]["processed"], 1)

    def test_search_configuration_and_outside_endpoints_are_gone(self):
        self.assertFalse(hasattr(feed_sources, "BRAVE_ENDPOINT"))
        self.assertFalse(hasattr(feed_sources, "parse_search"))
        for config in ({"search": {"enabled": False}}, {"watchlist": ["B10001"], "search": {"enabled": True}}):
            with self.subTest(config=config), self.assertRaisesRegex(ValueError, "Invalid fields"):
                self.poller(config)

    def test_owner_is_parsed_and_defaults_to_nobody_with_48_hour_quiet_limit(self):
        feed = RSS_CONFIG["feeds"][0]
        row = self.poller(RSS_CONFIG).status()["sources"][0]
        self.assertEqual((row["owner"], row["quiet_after_hours"], row["quiet"]), ("", 48, False))
        owned = {"feeds": [{**feed, "owner": "  AN-01 · backup AN-02 ", "quiet_after_hours": 24}]}
        row = self.poller(owned).status()["sources"][0]
        self.assertEqual((row["owner"], row["quiet_after_hours"]), ("AN-01 · backup AN-02", 24))
        for bad in ({"owner": 7}, {"owner": "x" * 121}, {"owner": "a\nb"}, {"quiet_after_hours": 0},
                    {"quiet_after_hours": "48"}, {"quiet_after_hours": True}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.poller({"feeds": [{**feed, **bad}]})
        demo = self.poller({"demo": True, "demo_owner": "AN-01"}).status()["sources"][0]
        self.assertEqual((demo["owner"], demo["quiet_after_hours"]), ("AN-01", 48))

    def test_quiet_detection_uses_the_newest_publication_and_the_injected_clock(self):
        # STAMP is 5 Aug 2026 07:00 UTC; the clock starts on 6 Aug 12:00 UTC (29 hours later).
        poller = self.poller({"feeds": [{**RSS_CONFIG["feeds"][0], "owner": "AN-01", "quiet_after_hours": 48}]})
        row = poller.run_once()["sources"][0]
        self.assertEqual((row["last_delivered"], row["newest_item"]), (self.clock.isoformat(), "2026-08-05T07:00:00+00:00"))
        self.assertFalse(row["quiet"])
        self.clock += timedelta(hours=19)
        self.assertFalse(poller.status()["sources"][0]["quiet"])
        self.clock += timedelta(minutes=1)
        self.assertTrue(poller.status()["sources"][0]["quiet"])
        # A newer publication resets the quiet period, matched or not.
        self.payload = rss(item(title="Unrelated supplier", link="https://news.example.com/second",
                                date="Fri, 07 Aug 2026 18:00:00 +0000"))
        row = poller.run_once()["sources"][0]
        self.assertEqual((row["processed"], row["newest_item"], row["quiet"]), (0, "2026-08-07T18:00:00+00:00", False))
        # A feed that keeps serving the same old items becomes quiet again (49 hours after 7 Aug 18:00).
        self.clock = datetime(2026, 8, 9, 19, 1, tzinfo=timezone.utc)
        row = poller.run_once()["sources"][0]
        self.assertEqual((row["newest_item"], row["quiet"]), ("2026-08-07T18:00:00+00:00", True))

    def test_healthy_feed_with_only_unrelated_news_is_not_quiet(self):
        def fresh(url, headers):
            return rss(item(title="Unrelated supplier", link=f"https://news.example.com/{self.clock.timestamp()}",
                            date=self.clock.strftime("%a, %d %b %Y %H:%M:%S +0000")))
        poller = self.poller({"feeds": [{**RSS_CONFIG["feeds"][0], "owner": "AN-01", "quiet_after_hours": 24}]},
                             fetcher=fresh)
        for _ in range(4):
            row = poller.run_once()["sources"][0]
            self.assertEqual((row["last_delivered"], row["quiet"]), (None, False))
            self.clock += timedelta(hours=20)

    def test_feed_without_dated_items_is_measured_from_its_first_successful_check(self):
        self.payload = rss()
        poller = self.poller({"feeds": [{**RSS_CONFIG["feeds"][0], "owner": "AN-01", "quiet_after_hours": 24}]})
        first = self.clock
        row = poller.run_once()["sources"][0]
        self.assertEqual((row["newest_item"], row["last_success"], row["quiet"]), (None, first.isoformat(), False))
        self.clock += timedelta(hours=25)
        self.assertTrue(poller.status()["sources"][0]["quiet"])
        # A failure afterwards must not reset the baseline.
        poller.fetch = MagicMock(side_effect=RuntimeError("down"))
        self.assertTrue(poller.run_once()["sources"][0]["quiet"])

    def test_state_database_from_the_previous_release_is_upgraded(self):
        self.poller(RSS_CONFIG)
        with closing(sqlite3.connect(self.state)) as db, db:
            db.execute("ALTER TABLE sources DROP COLUMN last_delivered")
            db.execute("ALTER TABLE sources DROP COLUMN first_success")
        row = self.poller(RSS_CONFIG).run_once()["sources"][0]
        self.assertEqual(row["last_delivered"], self.clock.isoformat())

    def test_offline_demo_enters_real_intake_and_never_uses_custom_names(self):
        store = IntakeStore(self.root / "v2.sqlite")
        network = MagicMock()
        poller = self.poller({"demo": True}, fetcher=network,
                             ingest=lambda article: process_article(store, REGISTRY, article))
        self.assertEqual(poller.run_once()["sources"][0]["processed"], 3)
        self.assertEqual(poller.run_once()["sources"][0]["duplicates"], 3)
        self.assertEqual(len(store.runs()), 3)
        other = self.poller({"demo": True}, registry=Registry([{"borrower_id": "B2", "name": "Real Company LLC"}]))
        self.assertEqual(other.run_once()["sources"][0]["skipped"], 3)
        network.assert_not_called()

    def test_wrong_database_is_refused_and_intact(self):
        with closing(sqlite3.connect(self.state)) as db, db:
            db.execute("CREATE TABLE product_data(value TEXT)")
        with self.assertRaisesRegex(ValueError, "own SQLite"):
            self.poller(RSS_CONFIG)
        with closing(sqlite3.connect(self.state)) as db:
            self.assertEqual(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(),
                             [("product_data",)])
