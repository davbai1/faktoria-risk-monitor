import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import workspace
from risk_v2.feeds import FeedPoller
from risk_v2.resolver import Registry
from risk_v2.storage import IntakeStore
from workspace_data import ReviewJournal

FEED = {"id": "wire", "name": "Test Wire", "url": "https://news.example.com/feed"}
REGISTRY = Registry([{"borrower_id": "B1", "name": "Wespelard Fresh LLC", "tax_id": "5760323889"}])
START = datetime(2026, 12, 1, 9, tzinfo=timezone.utc)


class MonitoringSourcesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.clock = START

    def server(self, feeds):
        config = self.root / "sources.json"
        config.write_text(json.dumps({"feeds": feeds}), encoding="utf-8")
        poller = FeedPoller(config, self.root / "state.sqlite", REGISTRY, lambda article: {"id": "r", "status": "completed"},
                            fetcher=lambda url, headers: b"<rss><channel></channel></rss>", clock=lambda: self.clock)
        return SimpleNamespace(intake=IntakeStore(self.root / "v2.sqlite"), reviews=ReviewJournal(self.root / "r.sqlite"),
                               poller=poller, token="t", registry_v2=REGISTRY)

    def test_owner_and_status_are_rendered_on_the_monitoring_page(self):
        server = self.server([{**FEED, "owner": "AN-01 · backup AN-02"}])
        server.poller.run_once()
        page = workspace.monitoring_page(server, {})
        for label in ("Test Wire", "RSS / Atom", "AN-01 · backup AN-02", "Newest publication", "No dated item yet",
                      "Nothing matched yet", "quiet after 48 h", "Check sources now", "Fetched"):
            self.assertIn(label, page)
        self.assertNotIn("Quiet · notify owner", page)
        self.assertNotIn("No owner", page)

    def test_quiet_source_shows_the_notify_owner_badge(self):
        server = self.server([{**FEED, "owner": "AN-01", "quiet_after_hours": 24}])
        server.poller.run_once()
        self.clock += timedelta(hours=25)
        page = workspace.monitoring_page(server, {})
        self.assertIn("Quiet · notify owner", page)
        self.assertIn("Owner: AN-01", page)

    def test_source_without_owner_is_flagged(self):
        server = self.server([FEED])
        server.poller.run_once()
        page = workspace.monitoring_page(server, {})
        self.assertIn("No owner · assign one", page)
        self.assertIn("Not assigned", page)

    def test_failing_source_without_owner_shows_both_badges(self):
        server = self.server([FEED])
        server.poller.fetch = lambda url, headers: (_ for _ in ()).throw(RuntimeError("down"))
        server.poller.run_once()
        page = workspace.monitoring_page(server, {})
        self.assertIn("No owner · assign one", page)
        self.assertIn("Check failed · notify owner", page)

    def test_navigation_has_four_items_and_demo_replay_footer(self):
        page = workspace.monitoring_page(self.server([FEED]), {})
        for label in ("Risk Queue", "Article Intake", "Borrowers", "Monitoring", "Demo replay"):
            self.assertIn(label, page)
        for gone in ("News Sources", "Defense demo", "Classic replay", "Brave"):
            self.assertNotIn(gone, page)
        self.assertIn('href="/replay"', page)
        self.assertNotIn('href="/sources"', page)
        self.assertNotIn('href="/rehearsal"', page)


if __name__ == "__main__":
    unittest.main()
