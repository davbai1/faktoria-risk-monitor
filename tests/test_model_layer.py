"""The local model layer is tested with a fake transport. No Ollama and no network are needed."""
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import model_layer  # noqa: E402
import store  # noqa: E402

QUOTE = "have not seen a pay slip since spring"
MENTION = {
    "mention_id": "T-1", "timestamp": "2026-07-30 09:20:00", "source_type": "national_news",
    "source_name": "Daily Wire", "headline": "Wespelard Fresh update",
    "snippet": "Wespelard Fresh LLC (TIN 5760323889) says its drivers " + QUOTE + ".",
    "matched_borrower_id": "B10001", "match_confidence": "0.9",
}


def reply(event_type, quote=""):
    return {"done": True, "done_reason": "stop",
            "message": {"content": json.dumps({"event_type": event_type, "quote": quote})}}


def reviewer(*answers, **options):
    transport = Mock(side_effect=list(answers)) if len(answers) != 1 else Mock(return_value=answers[0])
    return model_layer.load("ollama", transport=transport, **options), transport


def memory_db():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(store.SCHEMA)
    return db


class ReviewTest(unittest.TestCase):
    def test_accepts_a_quote_found_in_the_source(self):
        model, transport = reviewer(reply("delayed_wages", QUOTE))
        result = model.review(MENTION)
        self.assertEqual((result["accepted"], result["event_type"], result["rejection"]), (True, "delayed_wages", ""))
        self.assertEqual(result["model"], "qwen3:4b")
        url, payload, headers, _ = transport.call_args.args
        self.assertEqual(url, "http://127.0.0.1:11434/api/chat")
        self.assertEqual((payload["options"]["temperature"], payload["options"]["seed"]), (0, 0))
        self.assertFalse(payload["stream"])
        self.assertEqual(headers, {})
        self.assertIn("Wespelard Fresh LLC", payload["messages"][1]["content"])

    def test_quote_is_compared_after_unescape_case_and_whitespace(self):
        mention = dict(MENTION, snippet="Wespelard Fresh  LLC said  its drivers   haven&#39;t been paid since spring.")
        model, _ = reviewer(reply("delayed_wages", "Its drivers haven't\nbeen paid since spring"))
        self.assertTrue(model.review(mention)["accepted"])

    def test_rejects_a_quote_that_is_not_in_the_source(self):
        model, _ = reviewer(reply("delayed_wages", "the company stopped paying all of its staff"))
        result = model.review(MENTION)
        self.assertFalse(result["accepted"])
        self.assertIn("not found", result["rejection"])
        self.assertEqual(model.describe()["rejected"], 1)

    def test_rejects_a_short_quote(self):
        model, _ = reviewer(reply("delayed_wages", "pay slip"))
        self.assertFalse(model.review(MENTION)["accepted"])

    def test_rejects_a_type_that_is_not_monitored(self):
        for bad in ("unknown", "predict_default", "approve_credit"):
            model, _ = reviewer(reply(bad, QUOTE))
            result = model.review(MENTION)
            self.assertFalse(result["accepted"], bad)
            self.assertIn("not a monitored type", result["rejection"])

    def test_none_answer_is_no_proposal(self):
        model, _ = reviewer(reply("none", ""))
        self.assertIsNone(model.review(MENTION))
        self.assertEqual(model.describe()["none"], 1)

    def test_provider_failures_return_no_proposal_and_are_counted(self):
        for bad in ({"done": False}, {"done": True, "message": {"content": "not json"}},
                    {"done": True, "message": {"content": '{"event_type": 5, "quote": ""}'}}):
            model, _ = reviewer(bad)
            self.assertIsNone(model.review(MENTION))
            self.assertEqual(model.describe()["errors"], 1)
        model = model_layer.load("ollama", transport=Mock(side_effect=TimeoutError("detail")))
        self.assertIsNone(model.review(MENTION))
        self.assertNotIn("detail", json.dumps(model.describe()))
        self.assertEqual(model.records, {})

    def test_non_loopback_url_is_refused(self):
        for url in ("http://example.org:11434", "http://10.0.0.5:11434", "https://127.0.0.1"):
            with self.assertRaises(ValueError):
                model_layer.load("ollama", url=url)

    def test_model_name_comes_from_the_environment(self):
        from unittest.mock import patch
        with patch.dict("os.environ", {"FAKTORIA_LLM_MODEL": "qwen3:8b"}):
            self.assertEqual(model_layer.load("ollama").model, "qwen3:8b")
        with patch.dict("os.environ", {}, clear=True):
            self.assertEqual(model_layer.load("ollama").model, "qwen3:4b")

    def test_a_repeated_review_asks_the_model_once(self):
        model, transport = reviewer(reply("delayed_wages", QUOTE))
        model.review(MENTION)
        model.review(MENTION)
        transport.assert_called_once()


class CacheTest(unittest.TestCase):
    def setUp(self):
        scope = tempfile.TemporaryDirectory()
        self.addCleanup(scope.cleanup)
        self.path = Path(scope.name) / "model-proposals.jsonl"

    def test_round_trip_replays_without_a_model_call(self):
        live, _ = reviewer(reply("delayed_wages", QUOTE))
        recorded = live.review(MENTION)
        other = dict(MENTION, mention_id="T-0")
        live.transport.return_value = reply("none", "")
        live.review(other)
        live.save(self.path)
        ids = [json.loads(line)["mention_id"] for line in self.path.read_text().splitlines()]
        self.assertEqual(ids, sorted(ids))
        cached = model_layer.load("cache", cache_path=self.path)
        self.assertEqual(cached.review(MENTION), recorded)
        self.assertIsNone(cached.review(other))
        self.assertEqual(cached.describe()["from_cache"], 2)
        self.assertEqual(cached.describe()["prompt_version"], model_layer.PROMPT_VERSION)

    def test_changed_text_or_model_or_prompt_invalidates_the_entry(self):
        live, _ = reviewer(reply("delayed_wages", QUOTE))
        live.review(MENTION)
        live.save(self.path)
        cached = model_layer.load("cache", cache_path=self.path)
        with self.assertRaises(model_layer.CacheMiss):
            cached.review(dict(MENTION, snippet=MENTION["snippet"] + " Edited."))
        with self.assertRaises(model_layer.CacheMiss):
            model_layer.load("cache", cache_path=self.path, model="qwen3:8b").review(MENTION)
        keys = {model_layer.cache_key(MENTION, "qwen3:4b"),
                model_layer.cache_key(MENTION, "qwen3:4b", "event-review/2")}
        self.assertEqual(len(keys), 2)

    def test_a_cached_quote_is_checked_again_against_the_source(self):
        live, _ = reviewer(reply("delayed_wages", QUOTE))
        live.review(MENTION)
        live.save(self.path)
        rows = [json.loads(line) for line in self.path.read_text().splitlines()]
        rows[0]["quote"] = "words that the article never contains"
        self.path.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
        self.assertFalse(model_layer.load("cache", cache_path=self.path).review(MENTION)["accepted"])

    def test_missing_cache_file_says_how_to_record_it(self):
        with self.assertRaises(FileNotFoundError) as caught:
            model_layer.load("cache", cache_path=self.path)
        self.assertIn("--model ollama", str(caught.exception))


class IngestTest(unittest.TestCase):
    def setUp(self):
        self.borrowers = store.registry()
        self.db = memory_db()
        self.addCleanup(self.db.close)

    def route(self, mention, model):
        case_id = store.ingest(self.db, mention, self.borrowers[mention["matched_borrower_id"]], model=model)
        return self.db.execute("SELECT c.event_type, m.route FROM cases c JOIN mentions m ON m.case_id=c.id "
                               "WHERE c.id=?", (case_id,)).fetchone(), case_id

    def journal(self, case_id):
        return [r["action"] for r in self.db.execute("SELECT action FROM journal WHERE case_id=?", (case_id,))]

    def test_without_a_model_a_no_signal_report_stays_archived(self):
        row, _ = self.route(MENTION, None)
        self.assertEqual((row["event_type"], row["route"]), ("unknown", "dismiss"))

    def test_accepted_proposal_adds_the_event_and_is_journaled(self):
        model, _ = reviewer(reply("delayed_wages", QUOTE))
        row, case_id = self.route(MENTION, model)
        self.assertEqual((row["event_type"], row["route"]), ("delayed_wages", "review"))
        self.assertIn("Model proposal", self.journal(case_id))
        note = self.db.execute("SELECT detail FROM journal WHERE action='Model proposal'").fetchone()[0]
        self.assertIn(QUOTE, note)

    def test_rejected_proposal_changes_nothing_and_is_logged(self):
        model, _ = reviewer(reply("delayed_wages", "a sentence that is not in the article"))
        row, case_id = self.route(MENTION, model)
        self.assertEqual((row["event_type"], row["route"]), ("unknown", "dismiss"))
        note = self.db.execute("SELECT detail FROM journal WHERE action='Model proposal'").fetchone()[0]
        self.assertIn("rejected", note)

    def test_model_is_not_asked_when_the_rules_found_an_event(self):
        mention = dict(MENTION, snippet="Wespelard Fresh LLC (TIN 5760323889) said a major buyer ended its supply agreement.")
        model, transport = reviewer(reply("delayed_wages", "a major buyer ended its supply agreement"))
        row, _ = self.route(mention, model)
        self.assertEqual(row["event_type"], "contract_loss")
        transport.assert_not_called()

    def test_identity_rules_still_apply_to_an_accepted_proposal(self):
        # No rule event in this text, so the model is really asked; two bakeries named Express stay apart.
        anon = {"mention_id": "T-ANON", "timestamp": "2026-07-30 09:20:00", "source_type": "industry_channel",
                "source_name": "Bakery Workers Channel", "headline": "",
                "snippet": "At Express the night shift has been sent home and nobody knows when pay day is.",
                "matched_borrower_id": "B48430", "match_confidence": "0.76"}
        model, transport = reviewer(reply("delayed_wages", "nobody knows when pay day is"))
        row, _ = self.route(anon, model)
        transport.assert_called_once()
        self.assertEqual((row["event_type"], row["route"]), ("delayed_wages", "dismiss"))
        reason = self.db.execute("SELECT reason FROM mentions WHERE mention_id='T-ANON'").fetchone()[0]
        self.assertIn("Several registry borrowers share this name", reason)

    def test_a_model_addition_never_raises_an_automatic_alert(self):
        mention = dict(MENTION, snippet="Wespelard Fresh LLC (TIN 5760323889) told suppliers that " + QUOTE + ".")
        model, _ = reviewer(reply("bankruptcy", "told suppliers that " + QUOTE))
        row, case_id = self.route(mention, model)
        self.assertEqual((row["event_type"], row["route"]), ("bankruptcy", "review"))
        reason = self.db.execute("SELECT reason FROM mentions WHERE case_id=?", (case_id,)).fetchone()[0]
        self.assertIn("Model additions go to review", reason)

    def test_a_quote_that_only_names_the_company_is_rejected(self):
        model, _ = reviewer(reply("bankruptcy", "Wespelard Fresh LLC"))
        row, _ = self.route(MENTION, model)
        self.assertEqual((row["event_type"], row["route"]), ("unknown", "dismiss"))
        self.assertEqual(model.counts["rejected"], 1)

    def test_batch_passes_the_model_through(self):
        with tempfile.TemporaryDirectory() as scope:
            path = Path(scope) / "v1.sqlite3"
            store.initialize(path)
            model, _ = reviewer(reply("delayed_wages", QUOTE))
            ids = store.ingest_batch(path, [MENTION], self.borrowers, model=model)
            with closing(sqlite3.connect(path)) as db:
                self.assertEqual(db.execute("SELECT event_type FROM cases WHERE id=?", (ids[0],)).fetchone()[0],
                                 "delayed_wages")


if __name__ == "__main__":
    unittest.main()
