"""Synthetic development cases; no frozen/pilot labels are used by V2 inference."""
import csv
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

import store as legacy_store
from risk_v2.contracts import Article, MAX_TEXT, Span
from risk_v2.resolver import Registry
from risk_v2.storage import IntakeStore, process_article

ROOT = Path(__file__).resolve().parents[1]


def borrower(identifier="A", name="Acme Foods LLC", tin="1111111111", city="Northport", **changes):
    row = dict(borrower_id=identifier, name=name, tax_id=tin, city=city, region="Northern Region",
               active_from="2026-01-01", active_to="", exposure_usd="1000000.00")
    return dict(row, **changes)


def article(body="Acme Foods LLC (TIN 1111111111) announced a company update.", **changes):
    return Article.from_mapping(dict(dict(headline="Company update", body=body, source_name="Synthetic News",
                                         source_type="news", published_at="2026-08-03T10:00:00+03:00"), **changes))


class ContractTest(unittest.TestCase):
    def test_timezone_is_explicit_and_original_is_retained(self):
        value = article()
        self.assertEqual(value.published_at, "2026-08-03T10:00:00+03:00")
        self.assertEqual(value.published_at_utc, "2026-08-03T07:00:00+00:00")
        for timestamp in ("2026-08-03", "2026-08-03 10:00:00", "not-a-date", None):
            with self.subTest(timestamp=timestamp), self.assertRaises(ValueError):
                article(published_at=timestamp)

    def test_empty_oversized_and_control_text_is_rejected(self):
        for changes in (dict(headline="", body=" "), dict(body="x" * (MAX_TEXT + 1)),
                        dict(body="\x00bad"), dict(source_name=""), dict(external_id="  ")):
            with self.subTest(changes=list(changes)), self.assertRaises(ValueError):
                article(**changes)

    def test_urls_are_provenance_only_and_unsafe_schemes_are_rejected(self):
        self.assertEqual(article(url="https://news.example/story").url, "https://news.example/story")
        for url in ("javascript:alert(1)", "file:///etc/passwd", "https://user:pass@example.com",
                    "https://news.example:bad/", "https://news.example/\nattack", "https://"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                article(url=url)

    def test_legacy_hints_are_ignored_and_gold_fields_rejected(self):
        self.assertEqual(article(), article(matched_borrower_id="WRONG", match_confidence=0.999))
        with self.assertRaises(ValueError):
            article(gold_material=1)

    def test_snippet_alias_does_not_silently_overwrite_body(self):
        data = asdict(article())
        data["snippet"] = data.pop("body")
        self.assertEqual(Article.from_mapping(data), article())
        data["body"] = "different"
        with self.assertRaises(ValueError):
            Article.from_mapping(data)


class ResolverTest(unittest.TestCase):
    def setUp(self):
        self.registry = Registry([borrower(), borrower("B", "Beta Bank LLC", "2222222222", "Southport")])

    def test_raw_tax_id_resolves_without_internal_id(self):
        entity, = self.registry.resolve(article())
        self.assertEqual((entity.status, entity.selected_borrower_id), ("verified", "A"))
        self.assertIn("tax_id", entity.candidates[0].matched_fields)

    def test_wrong_hint_does_not_change_raw_resolution(self):
        self.assertEqual(self.registry.resolve(article()),
                         self.registry.resolve(article(matched_borrower_id="B", match_confidence=1)))

    def test_two_entities_keep_their_own_identifiers(self):
        entities = self.registry.resolve(article(
            "Beta Bank LLC (TIN 2222222222) sues Acme Foods LLC (TIN 1111111111)."))
        self.assertEqual([e.selected_borrower_id for e in entities], ["B", "A"])
        self.assertTrue(all(e.status == "verified" for e in entities))
        self.assertTrue(all("event role" in e.warnings[0] for e in entities))

    def test_conflicting_name_and_tax_id_retains_both_candidates(self):
        entity, = self.registry.resolve(article("Acme Foods LLC (TIN 2222222222) issued a statement."))
        self.assertEqual(entity.status, "conflicting")
        self.assertIsNone(entity.selected_borrower_id)
        self.assertEqual({c.borrower_id for c in entity.candidates}, {"A", "B"})
        self.assertTrue(all(c.conflicts for c in entity.candidates))

    def test_unknown_or_malformed_attached_tax_id_does_not_verify_name(self):
        for tax in ("9999999999", "123"):
            entity, = self.registry.resolve(article(f"Acme Foods LLC (TIN {tax}) issued a statement."))
            self.assertEqual(entity.status, "conflicting")
            self.assertIsNone(entity.selected_borrower_id)

    def test_namesakes_are_ambiguous_without_corroboration(self):
        registry = Registry([borrower(), borrower("C", tin="3333333333", city="Southport")])
        entity, = registry.resolve(article("Acme Foods LLC issued a statement."))
        self.assertEqual(entity.status, "ambiguous")
        self.assertEqual(len(entity.candidates), 2)

    def test_adjacent_city_can_disambiguate_namesakes(self):
        registry = Registry([borrower(), borrower("C", tin="3333333333", city="Southport")])
        entity, = registry.resolve(article("Acme Foods LLC in Southport issued a statement."))
        self.assertEqual((entity.status, entity.selected_borrower_id), ("verified", "C"))

    def test_unrelated_geography_does_not_verify_identity(self):
        entity, = self.registry.resolve(article("Acme Foods LLC issued a statement. Northport hosted a festival."))
        self.assertEqual(entity.status, "probable")
        self.assertIsNone(entity.selected_borrower_id)

    def test_another_partys_tax_id_does_not_globally_veto_identity(self):
        entities = self.registry.resolve(article("Acme Foods LLC in Northport sues Beta Bank LLC (TIN 2222222222)."))
        self.assertEqual([e.selected_borrower_id for e in entities], ["A", "B"])

    def test_unknown_text_and_unknown_tax_remain_unlinked(self):
        self.assertEqual(self.registry.resolve(article("No registered organization is named.")), ())
        entity, = self.registry.resolve(article("TIN 9999999999"))
        self.assertEqual(entity.status, "unmatched")
        self.assertEqual(entity.candidates, ())

    def test_unicode_normalization_preserves_original_offsets(self):
        registry = Registry([borrower(name="Café Nord LLC", aliases=["Кафе Север"])])
        source = article("Cafe\u0301 Nord LLC (TIN 1111111111). Кафе Север in Northport.")
        entities = registry.resolve(source)
        self.assertEqual(len(entities), 2)
        for entity in entities:
            for candidate in entity.candidates:
                for span in candidate.evidence_spans:
                    self.assertEqual(getattr(source, span.field)[span.start:span.end], span.text)
        self.assertEqual(entities[0].span.text, "Cafe\u0301 Nord LLC")

    def test_inactive_company_is_identified_but_not_eligible(self):
        registry = Registry([borrower(active_to="2026-08-02")])
        entity, = registry.resolve(article())
        self.assertEqual(entity.selected_borrower_id, "A")
        self.assertFalse(entity.candidates[0].active_on_publication_date)

    def test_missing_tax_id_and_exposure_are_valid(self):
        registry = Registry([borrower(tin="", exposure_usd="")])
        entity, = registry.resolve(article("Acme Foods LLC in Northport issued a statement."))
        self.assertEqual(entity.status, "verified")
        self.assertEqual(registry.records["A"]["exposure_usd"], "")

    def test_duplicate_tax_id_does_not_pick_arbitrary_borrower(self):
        registry = Registry([borrower(), borrower("B", "Beta LLC")])
        entity, = registry.resolve(article("TIN 1111111111"))
        self.assertEqual(entity.status, "ambiguous")
        self.assertIsNone(entity.selected_borrower_id)

    def test_invalid_registry_fails_early(self):
        for rows in ([borrower(), borrower()], [borrower(exposure_usd="NaN")],
                     [borrower(exposure_usd="-1")], [borrower(active_to="2025-01-01")], []):
            with self.subTest(rows=len(rows)), self.assertRaises(ValueError):
                Registry(rows)

    def test_snapshot_is_order_independent_and_isolated_from_callers(self):
        a, b = borrower(), borrower("B", "Beta LLC", "2222222222")
        one, two = Registry([a, b]), Registry([b, a])
        self.assertEqual(one.snapshot_hash, two.snapshot_hash)
        a["name"] = "changed outside registry"
        self.assertEqual(one.records["A"]["name"], "Acme Foods LLC")


class PersistenceTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.path = Path(temporary.name) / "v2.sqlite3"
        self.store = IntakeStore(self.path)
        self.registry = Registry([borrower()])

    def process(self, value=None, **options):
        return process_article(self.store, self.registry, value or article(), **options)

    def count(self, table):
        with self.store.connection() as db:
            return db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def test_retry_is_idempotent_and_restart_retains_evidence(self):
        first = self.process(request_key="request-1")
        self.assertEqual(first, self.process(request_key="request-1"))
        self.assertEqual(first, IntakeStore(self.path).result(first["id"]))
        self.assertEqual(self.count("processing_runs"), 1)
        self.assertEqual(first["stage"], "event_observations")

    def test_request_key_cannot_be_reused_for_different_content(self):
        self.process(request_key="request-1")
        with self.assertRaisesRegex(ValueError, "different article data"):
            self.process(article("Changed text."), request_key="request-1")
        self.assertEqual(self.count("publication_revisions"), 1)

    def test_republication_keeps_independent_source_provenance(self):
        first = self.process(article(external_id="42"))
        second = self.process(article(external_id="42", source_name="Another outlet"))
        self.assertNotEqual(first["publication_id"], second["publication_id"])
        self.assertEqual(second["same_content_revisions"], [first["revision_id"]])
        self.assertEqual(self.count("publications"), 2)

    def test_source_revision_and_retraction_preserve_prior_text(self):
        first = self.process(article(external_id="42"))
        second = self.process(article("The earlier article is retracted.", external_id="42"))
        self.assertEqual(first["publication_id"], second["publication_id"])
        self.assertEqual((first["revision_number"], second["revision_number"]), (1, 2))
        self.assertEqual(self.store.result(first["id"])["article"]["body"], article().body)
        self.assertEqual(self.process(article(external_id="42"))["id"], first["id"])

    def test_url_can_supply_publication_identity(self):
        first = self.process(article(url="https://example.test/article"))
        second = self.process(article("Updated text.", url="https://example.test/article"))
        self.assertEqual(first["publication_id"], second["publication_id"])

    def test_reprocess_appends_a_run_without_changing_original(self):
        first = self.process()
        second = self.process(reprocess=True)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(first["revision_id"], second["revision_id"])
        self.assertEqual(self.store.result(first["id"]), first)

    def test_changed_registry_is_a_new_run_with_snapshot_preserved(self):
        first = self.process()
        self.registry = Registry([borrower(city="Newport")])
        second = self.process()
        self.assertNotEqual(first["registry_hash"], second["registry_hash"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(self.count("registry_snapshots"), 2)

    def test_failed_processing_retains_source_and_requires_explicit_retry(self):
        with patch.object(self.registry, "resolve", side_effect=ValueError("Synthetic extraction failure")):
            failed = self.process()
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(self.count("publication_revisions"), 1)
        self.assertEqual(self.process()["id"], failed["id"])
        retried = self.process(reprocess=True)
        self.assertEqual(retried["status"], "completed")
        self.assertEqual(self.store.result(failed["id"])["status"], "failed")

    def test_automatic_retry_only_creates_a_new_run_after_failure(self):
        with patch.object(self.registry, "resolve", side_effect=ValueError("Synthetic extraction failure")):
            failed = self.process()
        retried = self.process(retry_failed=True)
        self.assertNotEqual(retried["id"], failed["id"])
        self.assertEqual(retried["status"], "completed")
        self.assertEqual(self.store.result(failed["id"])["status"], "failed")
        self.assertEqual(self.process(retry_failed=True)["id"], retried["id"])

    def test_interrupted_attempt_remains_visible_and_can_be_reprocessed(self):
        run_id, created = self.store.accept(article(), self.registry)
        self.assertTrue(created)
        self.assertEqual(self.process()["status"], "running")
        self.assertEqual(self.process(reprocess=True)["status"], "completed")
        self.assertEqual(self.store.result(run_id)["status"], "running")

    def test_atomic_completion_rolls_back_partial_candidates(self):
        entity, = self.registry.resolve(article())
        with patch.object(self.registry, "resolve", return_value=(entity, entity)):
            result = self.process()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.count("entity_mentions"), 0)
        self.assertEqual(self.count("entity_candidates"), 0)

    def test_fabricated_evidence_span_is_rejected(self):
        entity, = self.registry.resolve(article())
        with patch.object(self.registry, "resolve", return_value=(replace(entity, span=Span("body", 0, 4, "FAKE")),)):
            result = self.process()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.count("entity_mentions"), 0)

    def test_original_evidence_and_terminal_runs_are_immutable(self):
        result = self.process()
        with self.store.connection() as db:
            for query in ("UPDATE publication_revisions SET payload_json='{}'",
                          "DELETE FROM publication_revisions", "UPDATE registry_snapshots SET records_json='[]'",
                          "UPDATE processing_runs SET status='running'", "DELETE FROM entity_mentions"):
                with self.subTest(query=query), self.assertRaises(sqlite3.IntegrityError):
                    db.execute(query)
        self.assertEqual(self.store.result(result["id"]), result)

    def test_concurrent_retries_reserve_only_one_run(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(lambda _: self.process(), range(2)))
        self.assertEqual(len({result["id"] for result in outcomes}), 1)
        self.assertEqual(self.count("processing_runs"), 1)
        self.assertEqual(self.store.result(outcomes[0]["id"])["status"], "completed")

    def test_unknown_article_is_retained_without_forced_borrower_or_flag(self):
        result = self.process(article("No registered organizations are named."))
        self.assertEqual((result["status"], result["entities"]), ("completed", []))
        with self.store.connection() as db:
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertNotIn("credit_flags", tables)

    def test_v1_database_is_refused_without_modification(self):
        legacy = self.path.with_name("v1.sqlite3")
        legacy_store.initialize(legacy)
        before = legacy.read_bytes()
        with self.assertRaisesRegex(ValueError, "Refusing"):
            IntakeStore(legacy)
        self.assertEqual(legacy.read_bytes(), before)

    def test_unknown_schema_version_is_refused(self):
        with self.store.connection() as db:
            db.execute("PRAGMA user_version=999")
        with self.assertRaisesRegex(ValueError, "unsupported"):
            IntakeStore(self.path)

    def test_cli_ingest_read_and_reprocess(self):
        source = self.path.with_suffix(".json")
        source.write_text(json.dumps(asdict(article())), encoding="utf-8")
        registry_path = self.path.with_suffix(".csv")
        with registry_path.open("w", newline="", encoding="utf-8") as target:
            writer = csv.DictWriter(target, fieldnames=borrower())
            writer.writeheader()
            writer.writerow(borrower())
        command = [sys.executable, "-m", "risk_v2", "--db", str(self.path), "--registry", str(registry_path)]
        ingested = subprocess.run(command + ["ingest", str(source)], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(ingested.returncode, 0, ingested.stderr)
        result = json.loads(ingested.stdout)
        self.assertEqual(result["entities"][0]["selected_borrower_id"], "A")
        shown = subprocess.run(command + ["show", result["id"]], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        self.assertEqual(json.loads(shown.stdout), result)
        retried = subprocess.run(command + ["reprocess", result["revision_id"]], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(retried.returncode, 0, retried.stderr)
        self.assertNotEqual(json.loads(retried.stdout)["id"], result["id"])

    def test_cli_invalid_input_exits_nonzero_without_creating_database(self):
        source = self.path.with_suffix(".json")
        source.write_text('{"body": "missing required metadata"}', encoding="utf-8")
        destination = self.path.with_name("not-created.sqlite3")
        result = subprocess.run([sys.executable, "-m", "risk_v2", "--db", str(destination), "ingest", str(source)],
                                cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertFalse(destination.exists())

    def test_too_many_entities_are_bounded_and_source_is_retained(self):
        result = self.process(article("TIN 1111111111; " * 251))
        self.assertEqual(result["status"], "failed")
        self.assertIn("Too many entity mentions", result["error_message"])
        self.assertEqual(self.count("entity_mentions"), 0)
        self.assertEqual(self.count("publication_revisions"), 1)


if __name__ == "__main__":
    unittest.main()
