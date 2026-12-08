import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import store as course
from risk_v2.rehearsal import rehearsal_articles
from risk_v2.resolver import Registry
from risk_v2.storage import IntakeStore, process_article


class RehearsalAdapterTests(unittest.TestCase):
    def test_packets_retain_source_text_identity_order_and_source_clock(self):
        for scenario_id, packet in course.fixtures().items():
            articles = rehearsal_articles(scenario_id)
            self.assertEqual([a.external_id for a in articles], packet["mention_ids"])
            for article, row in zip(articles, course.scenario_rows(packet)):
                with self.subTest(article=article.external_id):
                    self.assertEqual((article.source_name, article.headline), (row["source_name"], row["headline"]))
                    self.assertTrue(article.body.endswith(row["snippet"]))
                    self.assertEqual(article.source_type, "demo")
                    self.assertEqual(datetime.fromisoformat(article.published_at).replace(tzinfo=None),
                                     datetime.fromisoformat(row["timestamp"]))
                    self.assertNotIn(row["matched_borrower_id"], article.body)
        self.assertEqual(rehearsal_articles("failure")[0].body,
                         course.scenario_rows(course.fixtures()["failure"])[0]["snippet"])

    def test_contract_copy_never_gains_a_location_or_identity_from_the_original(self):
        original, copy = rehearsal_articles("hard")
        self.assertIn("registry cross-check", original.body)
        self.assertIn("Mirprakor Harvest JSC (Novbalico)", original.body)
        self.assertNotIn("Novbalico", copy.body)
        self.assertNotIn("Mirprakor Harvest JSC", copy.body)
        self.assertNotIn("9515602860", original.body + copy.body)
        self.assertNotEqual(original.source_key, copy.source_key)
        ambiguous = {"one": {"name": "Mirprakor One LLC", "city": "Novbalico"},
                     "two": {"name": "Mirprakor Two LLC", "city": "Novbalico"}}
        with patch.object(course, "registry", return_value=ambiguous):
            unverified = rehearsal_articles("hard")[0]
        self.assertNotIn("registry cross-check", unverified.body)
        self.assertNotIn("Mirprakor One", unverified.body)

    def test_inspector_uses_only_the_simulated_evidence_and_has_separate_identity(self):
        note = course.fixtures()["failure"]["analyst_note"]
        initial, = rehearsal_articles("failure")
        reply, = rehearsal_articles("failure", "followup")
        self.assertTrue(reply.body.endswith(note.partition(" Record ")[0]))
        self.assertNotIn("escalate", reply.body)
        self.assertEqual(reply.source_type, "demo")
        self.assertEqual(reply.published_at, "2026-07-30T09:35:00+00:00")
        self.assertNotEqual(initial.external_id, reply.external_id)
        self.assertNotEqual(initial.source_key, reply.source_key)
        for scenario, stage in (("other", "sources"), ("hard", "followup"), ("failure", "assess")):
            with self.subTest(scenario=scenario, stage=stage), self.assertRaises(ValueError):
                rehearsal_articles(scenario, stage)

    def test_actual_v2_intake_all_stages_is_idempotent_and_preserves_the_original_miss(self):
        registry = Registry.from_csv(course.SOURCES / "borrowers.csv")
        with tempfile.TemporaryDirectory() as tmp:
            store = IntakeStore(Path(tmp) / "rehearsal.sqlite3")
            def run():
                return [process_article(store, registry, a) for scenario, stage in
                        (("typical", "sources"), ("hard", "sources"), ("failure", "sources"), ("failure", "followup"))
                        for a in rehearsal_articles(scenario, stage)]
            first = run()
            self.assertEqual([r["id"] for r in run()], [r["id"] for r in first])
            self.assertEqual(len(store.runs()), 5)
            self.assertTrue(all(r["status"] == "completed" for r in first))
            court, original, copy, anonymous, reply = first
            claim, = court["events"]
            self.assertEqual((claim["event_type"], claim["borrower_id"], claim["affected_role"]),
                             ("court_claim", "B43266", "defendant"))
            self.assertEqual((claim["attributes"]["amount"], claim["attributes"]["docket"]),
                             ("369", "A12-96385/2026"))
            self.assertEqual((original["events"][0]["borrower_id"], copy["events"][0]["borrower_id"]), ("B10263", None))
            for report in (original, copy):
                event, = report["events"]
                self.assertEqual((event["event_type"], event["attributes"]["percentage"]), ("contract_loss", "48"))
            self.assertEqual(anonymous["events"], [])
            self.assertEqual(anonymous["entities"][0]["status"], "ambiguous")
            self.assertIsNone(anonymous["entities"][0]["selected_borrower_id"])
            event, = reply["events"]
            self.assertEqual((event["event_type"], event["borrower_id"], event["attributes"]["duration_value"]),
                             ("delayed_wages", "B48430", 5))
            self.assertEqual(reply["recommended_queue"], "review")
            self.assertEqual(store.result(anonymous["id"])["recommended_queue"], "unclassified")
