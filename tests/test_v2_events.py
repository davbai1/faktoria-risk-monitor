"""Synthetic development cases for event extraction, conflicting sources and schema upgrades."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

from risk_v2.comparison import compare_observations
from risk_v2.contracts import Span, canonical
from risk_v2.extractor import EXTRACTOR_VERSION, extract_events
from risk_v2.resolver import Registry
from risk_v2.storage import APPLICATION_ID, SCHEMA, IntakeStore, process_article
from test_v2_intake import article, borrower

ROOT = Path(__file__).resolve().parents[1]
A = "Acme Foods LLC (TIN 1111111111)"
B = "Beta Bank LLC (TIN 2222222222)"
REF = " in Case A12-100/2026 on 2026-08-03; Court: Northport Commercial Court."


def registry():
    return Registry([borrower(), borrower("B", "Beta Bank LLC", "2222222222", "Southport")])


def extract(body):
    source = article(body)
    return extract_events(source, registry().resolve(source))


def bankruptcy(body=None, **changes):
    return article(body or A + " filed for bankruptcy" + REF, **changes)


class ExtractionTest(unittest.TestCase):
    def test_active_and_passive_voice_assign_defendant(self):
        for body in (f"{B} sues {A} for USD 150,000{REF}",
                     f"{A} was sued by {B} for USD 150,000{REF}"):
            with self.subTest(body=body):
                event, = extract(body)
                self.assertEqual((event.borrower_id, event.affected_role), ("A", "defendant"))
                self.assertIsNotNone(event.counterparty_participant_id)
                self.assertEqual(event.attributes["amount"], "150000")
                self.assertEqual(event.attributes["currency"], "USD")

    def test_borrower_suing_bank_is_not_the_defendant(self):
        event, = extract(f"{A} sues {B} for USD 369.")
        self.assertEqual(event.borrower_id, "B")
        self.assertEqual(event.affected_role, "defendant")

    def test_service_of_a_lawsuit_assigns_the_reported_defendant(self):
        event, = extract(f"{A} was served with a lawsuit.")
        self.assertEqual((event.borrower_id, event.affected_role, event.assertion),
                         ("A", "defendant", "asserted"))

    def test_unknown_defendant_does_not_inherit_claimants_identity(self):
        event, = extract(f"{A} sues Unknown Services LLC for USD 369.")
        self.assertIsNone(event.borrower_id)
        self.assertIsNone(event.affected_participant_id)

    def test_supplier_insolvency_is_not_assigned_to_borrower(self):
        event, = extract(f"{A} confirmed its supplier entered bankruptcy.")
        self.assertIsNone(event.borrower_id)
        event, = extract(f"{A} said supplier {B} entered bankruptcy.")
        self.assertEqual(event.borrower_id, "B")

    def test_multiple_events_and_parties_are_kept(self):
        events = extract(f"{A} filed for bankruptcy. {B} has wage arrears for five weeks.")
        self.assertEqual([(e.event_type, e.borrower_id) for e in events], [("bankruptcy", "A"), ("delayed_wages", "B")])

    def test_coordinated_event_without_explicit_subject_abstains(self):
        events = extract(f"{A} filed for bankruptcy and has wage arrears for five weeks.")
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0].borrower_id, "A")
        self.assertIsNone(events[1].borrower_id)

    def test_two_court_claims_do_not_share_amounts_or_modifiers(self):
        events = extract(f"{B} sues {A} for USD 100,000 and {A} reportedly sues {B} for EUR 200,000.")
        self.assertEqual(len(events), 2)
        self.assertEqual([(e.borrower_id, e.attributes["amount"], e.attributes["currency"], e.assertion) for e in events],
                         [("A", "100000", "USD", "asserted"), ("B", "200000", "EUR", "alleged")])

    def test_second_court_claim_does_not_inherit_first_amount(self):
        events = extract(f"{B} sues {A} for USD 100,000 and {A} sues {B}.")
        self.assertIsNone(events[1].attributes["amount"])

    def test_denial_and_actual_asset_freeze_are_not_collapsed(self):
        events = extract(f"{A} is not bankrupt. Court froze {A}'s accounts.")
        self.assertEqual([(e.event_type, e.assertion) for e in events], [("bankruptcy", "negated"), ("asset_arrest", "asserted")])
        self.assertTrue(all(e.borrower_id == "A" for e in events))

    def test_bankruptcy_filing_is_distinct_from_insolvency_claim(self):
        filing, = extract(A + " filed for bankruptcy" + REF)
        insolvency, = extract(A + " denied insolvency" + REF)
        self.assertEqual(filing.claim, "bankruptcy.filing")
        self.assertEqual(insolvency.claim, "bankruptcy.insolvency")
        self.assertEqual(insolvency.assertion, "negated")

    def test_denials_uncertainty_and_allegations_remain_distinct(self):
        for wording, expected in (("denied filing for bankruptcy", "negated"),
                                  ("did not deny filing for bankruptcy", "uncertain"),
                                  ("may be insolvent", "uncertain"),
                                  ("reportedly filed for bankruptcy", "alleged"),
                                  ("filed for bankruptcy", "asserted")):
            with self.subTest(wording=wording):
                event, = extract(f"{A} {wording}.")
                self.assertEqual(event.assertion, expected)

    def test_planned_filing_is_not_reported_as_completed_filing(self):
        event, = extract(A + " plans to file for bankruptcy" + REF)
        self.assertEqual((event.assertion, event.event_status, event.claim),
                         ("uncertain", "proposed", "bankruptcy.filing_intent"))
        event, = extract(f"{B} may sue {A}.")
        self.assertEqual((event.borrower_id, event.assertion, event.event_status), ("A", "uncertain", "proposed"))

    def test_historical_and_negated_are_independent_dimensions(self):
        event, = extract(A + " previously denied filing for bankruptcy" + REF)
        self.assertEqual(event.temporal_context, "historical")
        self.assertEqual(event.assertion, "negated")
        self.assertEqual(event.borrower_id, "A")

    def test_negation_after_event_noun_is_preserved(self):
        event, = extract(A + "'s bankruptcy petition was not filed" + REF)
        self.assertEqual(event.assertion, "negated")
        self.assertEqual(event.borrower_id, "A")
        event, = extract(A + "'s insolvency was denied" + REF)
        self.assertEqual(event.assertion, "negated")

    def test_risk_reducing_updates_are_retained_without_clearing_flags(self):
        for wording, status in (("withdrew its bankruptcy petition", "withdrawn"),
                                ("'s bankruptcy petition was dismissed", "dismissed"),
                                ("'s asset freeze was lifted", "lifted"),
                                ("paid all overdue wages", "paid")):
            with self.subTest(wording=wording):
                event, = extract(A + " " + wording + REF)
                self.assertEqual(event.event_status, status)
                self.assertEqual(event.borrower_id, "A")

    def test_retraction_keeps_the_retracted_claim_and_notice(self):
        events = extract("The outlet retracted its report that " + A + " filed for bankruptcy" + REF)
        self.assertEqual([e.event_type for e in events], ["publication_notice", "bankruptcy"])
        self.assertTrue(all(e.assertion == "retracted" for e in events))
        self.assertEqual(events[1].borrower_id, "A")

    def test_retraction_does_not_negate_next_sentence(self):
        events = extract("The outlet retracted its report. " + A + " filed for bankruptcy" + REF)
        self.assertEqual(events[1].assertion, "asserted")

    def test_hearing_postponement_does_not_hide_claim_increase(self):
        event, = extract(f"Hearing postponed. {B} increased its claim against {A} to USD 150,000.")
        self.assertEqual((event.event_status, event.borrower_id), ("amended", "A"))

    def test_wage_paraphrase_and_duration(self):
        event, = extract(f"Workers at {A} have gone five weeks without pay.")
        self.assertEqual((event.event_type, event.borrower_id), ("delayed_wages", "A"))
        self.assertEqual((event.attributes["duration_value"], event.attributes["duration_unit"]), (5, "week"))

    def test_unrelated_percentage_in_another_sentence_is_not_materiality_evidence(self):
        event, = extract(f"{A} lost a contract representing 5% of sales. Tourism grew 50%.")
        self.assertEqual(event.attributes["percentage"], "5")
        self.assertIn("Materiality", event.review_reasons[0])

    def test_multiple_amounts_abstain_and_decimal_amount_is_exact(self):
        event, = extract(f"{B} sues {A} for USD 100,000, including USD 20,000 interest.")
        self.assertIsNone(event.attributes["amount"])
        self.assertTrue(any("Multiple amounts" in r for r in event.review_reasons))
        event, = extract(f"{B} sues {A} for EUR 1.244 million.")
        self.assertEqual(event.attributes["amount"], "1244000.000")
        self.assertEqual(event.attributes["currency"], "EUR")

    def test_bare_dollar_symbol_does_not_invent_currency(self):
        event, = extract(f"{B} sues {A} for $369.")
        self.assertEqual(event.attributes["amount"], "369")
        self.assertIsNone(event.attributes["currency"])

    def test_unsupported_numeric_formats_are_not_silently_truncated(self):
        for value in ("USD 1234567890123456789", "USD 1.23456789", "USD 1,5", "USD 123abc",
                      "USD 999,999,999,999,999,999,999,999,999"):
            with self.subTest(value=value):
                event, = extract(f"{B} sues {A} for {value}.")
                self.assertIsNone(event.attributes["amount"])

    def test_nonrenewal_is_not_treated_as_negation_of_contract_loss(self):
        event, = extract(f"{A} will not renew its contract.")
        self.assertEqual(event.assertion, "asserted")

    def test_missing_or_conflicting_identity_retains_event_without_borrower(self):
        event, = extract("Acme Foods LLC (TIN 2222222222) filed for bankruptcy.")
        self.assertEqual(event.event_type, "bankruptcy")
        self.assertIsNone(event.borrower_id)

    def test_identifiers_in_other_sentences_are_not_assigned_to_event(self):
        event, = extract(A + " filed for bankruptcy. Separate proceedings in Case B20-999/2026; Court: Southport Court.")
        self.assertIsNone(event.attributes["docket"])
        self.assertIsNone(event.attributes["authority"])

    def test_evidence_spans_match_original_source(self):
        body = f"{B} sues {A} for USD 150,000{REF}"
        event, = extract(body)
        for span in event.evidence_spans:
            self.assertEqual(span.text, getattr(article(body), span.field)[span.start:span.end])

    def test_unknown_event_is_not_invented(self):
        self.assertEqual(extract(A + " opened a new office."), ())

    def test_company_names_and_court_metadata_are_not_event_signals(self):
        companies = Registry([borrower(name="May Foods LLC"), borrower("B", "Bankruptcy Advisory LLC", "2222222222")])
        source = article("May Foods LLC (TIN 1111111111) filed for bankruptcy" + REF.replace("Commercial", "Bankruptcy"))
        event, = extract_events(source, companies.resolve(source))
        self.assertEqual((event.assertion, event.event_status), ("asserted", "filed"))
        source = article("Bankruptcy Advisory LLC (TIN 2222222222) opened an office.")
        self.assertEqual(extract_events(source, companies.resolve(source)), ())

    def test_money_in_company_name_is_not_claim_amount(self):
        companies = Registry([borrower(), borrower("B", "USD 100 Million LLC", "2222222222")])
        source = article(f"USD 100 Million LLC (TIN 2222222222) sues {A}.")
        event, = extract_events(source, companies.resolve(source))
        self.assertIsNone(event.attributes["amount"])


class EventStoreTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "v2.sqlite3"
        self.store = IntakeStore(self.path)
        self.registry = registry()

    def process(self, value=None, **options):
        return process_article(self.store, self.registry, value or bankruptcy(), **options)

    def pair(self, first, second):
        a = self.process(first)
        b = self.process(second)
        comparisons = self.store.compare(a["id"], a["events"][0]["observation_id"])["comparisons"]
        return a, b, next(c for c in comparisons if c["other"]["run_id"] == b["id"])

    def test_observations_survive_restart_with_versioned_pipeline(self):
        result = self.process()
        self.assertEqual(result["stage"], "event_observations")
        self.assertEqual(result["extractor_version"], EXTRACTOR_VERSION)
        self.assertEqual(result["recommended_queue"], "review")
        self.assertEqual(IntakeStore(self.path).result(result["id"]), result)
        with self.store.connection() as db, self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE event_observations SET borrower_id='B'")

    def test_workspace_queue_loads_the_source_subject(self):
        from workspace_data import read_activity

        result = self.process()
        runs, observations = read_activity(self.store)
        self.assertEqual(runs[0]["run_id"], result["id"])
        self.assertEqual(observations[0]["subject"], "Acme Foods LLC")

    def test_extractor_version_change_creates_new_run_without_overwriting(self):
        first = self.process()
        with patch("risk_v2.storage.EXTRACTOR_VERSION", "event-extractor/test-next"):
            second = self.process()
        self.assertNotEqual(first["id"], second["id"])
        self.assertNotEqual(first["config_hash"], second["config_hash"])
        self.assertEqual(self.store.result(first["id"]), first)

    def test_conflicting_sources_same_claim_date_and_docket_need_review(self):
        a, b, relation = self.pair(bankruptcy(source_name="Outlet One"),
                                  bankruptcy(A + " denied filing for bankruptcy" + REF, source_name="Outlet Two"))
        self.assertEqual(relation["relation"], "conflicting_reports")
        self.assertTrue(relation["same_event_supported"])
        self.assertTrue(relation["requires_review"])
        self.assertEqual(self.store.result(a["id"])["events"][0]["assertion"], "asserted")
        self.assertEqual(self.store.result(b["id"])["events"][0]["assertion"], "negated")

    def test_no_date_makes_opposing_reports_a_potential_conflict(self):
        ref = REF.replace(" on 2026-08-03", "")
        _, _, relation = self.pair(bankruptcy(A + " filed for bankruptcy" + ref, source_name="One"),
                                  bankruptcy(A + " denied filing for bankruptcy" + ref, source_name="Two"))
        self.assertEqual(relation["relation"], "potential_conflict")

    def test_insolvency_denial_does_not_contradict_existence_of_filing(self):
        _, _, relation = self.pair(bankruptcy(source_name="One"),
                                  bankruptcy(A + " denied insolvency" + REF, source_name="Two"))
        self.assertEqual(relation["relation"], "different_claim")

    def test_different_docket_or_authority_never_merges(self):
        for change in (REF.replace("A12-100", "A12-101"), REF.replace("Northport", "Southport")):
            with self.subTest(change=change):
                _, _, relation = self.pair(bankruptcy(source_name="One"),
                                          bankruptcy(A + " denied filing for bankruptcy" + change, source_name=change))
                self.assertEqual(relation["relation"], "different_event")
                self.assertFalse(relation["same_event_supported"])

    def test_same_borrower_without_reliable_event_id_only_suggests_review(self):
        _, _, relation = self.pair(bankruptcy(A + " filed for bankruptcy.", source_name="One"),
                                  bankruptcy(A + " denied filing for bankruptcy.", source_name="Two"))
        self.assertEqual(relation["relation"], "link_review")
        self.assertFalse(relation["same_event_supported"])

    def test_syndicated_text_is_not_independent_corroboration(self):
        _, _, relation = self.pair(bankruptcy(source_name="One"), bankruptcy(source_name="Two"))
        self.assertEqual(relation["relation"], "republication")

    def test_later_lifecycle_status_is_not_a_contradiction(self):
        _, _, relation = self.pair(article(f"{B} filed a claim against {A}{REF}", source_name="One"),
                                  article(f"{B} withdrew its claim against {A}{REF}", source_name="Two"))
        self.assertEqual(relation["relation"], "status_change")

    def test_different_event_dates_require_chronology_review(self):
        _, _, relation = self.pair(bankruptcy(source_name="One"),
                                  bankruptcy(A + " denied filing for bankruptcy" + REF.replace("on 2026-08-03", "on 2026-08-04"), source_name="Two"))
        self.assertEqual(relation["relation"], "temporal_difference")

    def test_differing_amounts_same_claim_are_visible(self):
        _, _, relation = self.pair(article(f"{B} sues {A} for USD 100,000{REF}", source_name="One"),
                                  article(f"{B} sues {A} for USD 150,000{REF}", source_name="Two"))
        self.assertEqual(relation["relation"], "attribute_disagreement")

    def test_distinct_creditors_in_same_docket_are_not_one_claim(self):
        self.registry = Registry([borrower(), borrower("B", "Beta Bank LLC", "2222222222"),
                                  borrower("C", "Cedar Bank LLC", "3333333333")])
        _, _, relation = self.pair(article(f"{B} sues {A} for USD 100,000{REF}", source_name="One"),
                                  article(f"Cedar Bank LLC (TIN 3333333333) sues {A} for USD 150,000{REF}", source_name="Two"))
        self.assertEqual(relation["relation"], "different_event")

    def test_unknown_creditor_requires_link_review_even_with_docket(self):
        _, _, relation = self.pair(article(f"{B} sues {A}{REF}", source_name="One"),
                                  article(f"Unknown Bank sues {A}{REF}", source_name="Two"))
        self.assertEqual(relation["relation"], "link_review")

    def test_contradiction_inside_one_article_is_not_a_republication(self):
        source = bankruptcy(A + " filed for bankruptcy in Case A12-100/2026 on 2026-08-03. " +
                            A + " denied filing for bankruptcy" + REF)
        result = self.process(source)
        comparison, = self.store.compare(result["id"], "e1")["comparisons"]
        self.assertEqual(comparison["relation"], "conflicting_reports")

    def test_retraction_notice_in_revision_is_retained_for_review(self):
        original = self.process(bankruptcy(external_id="story-1"))
        revised = self.process(bankruptcy("The outlet retracted its report.", external_id="story-1"))
        relation, = self.store.compare(original["id"], "e1")["comparisons"]
        self.assertEqual(relation["relation"], "source_revision")
        self.assertEqual(relation["other"]["observation"]["assertion"], "retracted")
        self.assertNotEqual(original["revision_id"], revised["revision_id"])

    def test_reprocessing_is_not_counted_as_another_source(self):
        original = self.process()
        latest = self.process(reprocess=True)
        comparisons = self.store.compare(original["id"], "e1")["comparisons"]
        self.assertEqual(len(comparisons), 1)
        self.assertEqual(comparisons[0]["relation"], "same_source_revision")
        self.assertEqual(comparisons[0]["other"]["run_id"], latest["id"])

    def test_comparison_is_bounded_and_reports_truncation(self):
        original = self.process(bankruptcy(source_name="Original"))
        for i in range(3):
            self.process(bankruptcy(source_name=f"Outlet {i}"))
        result = self.store.compare(original["id"], "e1", limit=2)
        self.assertEqual(len(result["comparisons"]), 2)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["credit_action"], "none")

    def test_bad_event_evidence_rolls_back_entities_and_observations(self):
        event, = extract(A + " filed for bankruptcy" + REF)
        invalid = replace(event, evidence_spans=(Span("body", 0, 4, "FAKE"),))
        with patch("risk_v2.storage.extract_events", return_value=(invalid,)):
            result = self.process()
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["events"], [])
        self.assertEqual(result["entities"], [])
        self.assertEqual(result["article"]["body"], bankruptcy().body)

    def test_event_cannot_silently_change_affected_borrower(self):
        event, = extract(A + " filed for bankruptcy" + REF)
        with patch("risk_v2.storage.extract_events", return_value=(replace(event, borrower_id="B"),)):
            result = self.process()
        self.assertEqual(result["status"], "failed")
        self.assertIn("verified identity", result["error_message"])

    def test_unknown_text_remains_unclassified_and_no_flags_exist(self):
        result = self.process(article("Routine office update."))
        self.assertEqual(result["recommended_queue"], "unclassified")
        with self.store.connection() as db:
            self.assertFalse(db.execute("SELECT 1 FROM sqlite_master WHERE name='credit_flags'").fetchone())

    def test_cli_compare_round_trip(self):
        first = self.process(bankruptcy(source_name="One"))
        self.process(bankruptcy(A + " denied filing for bankruptcy" + REF, source_name="Two"))
        result = subprocess.run([sys.executable, "-m", "risk_v2", "--db", str(self.path),
                                 "compare", first["id"], "e1"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["comparisons"][0]["relation"], "conflicting_reports")


class MigrationTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "old-v2.sqlite3"
        with closing(sqlite3.connect(self.path)) as db, db:
            for statement in SCHEMA:
                db.execute(statement)
            db.execute(f"PRAGMA application_id={APPLICATION_ID}")
            db.execute("PRAGMA user_version=1")
            source = bankruptcy()
            snap = registry()
            db.execute("INSERT INTO publications VALUES('pub',?,?,?)", (source.publication_key, source.source_key, source.published_at_utc))
            db.execute("INSERT INTO publication_revisions VALUES('rev','pub',1,?,?,?,?)",
                       (source.payload_hash, source.content_hash, canonical(asdict(source)), source.published_at_utc))
            db.execute("INSERT INTO registry_snapshots VALUES(?,?,?)", (snap.snapshot_hash, snap.snapshot, source.published_at_utc))
            db.execute("""INSERT INTO processing_runs
                (id,revision_id,registry_hash,resolver_version,config_hash,config_json,started_at,finished_at,status)
                VALUES('old-run','rev',?,'entity-resolver/2.0.0','old-config','{}',?,?,'completed')""",
                       (snap.snapshot_hash, source.published_at_utc, source.published_at_utc))

    def test_upgrade_is_explicit_and_preserves_old_run_with_backup(self):
        before = self.path.read_bytes()
        with self.assertRaisesRegex(ValueError, "explicit upgrade"):
            IntakeStore(self.path)
        self.assertEqual(self.path.read_bytes(), before)
        upgraded = IntakeStore(self.path, migrate=True)
        self.assertIsNotNone(upgraded.migration_backup)
        with closing(sqlite3.connect(upgraded.migration_backup)) as backup:
            self.assertEqual(backup.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(backup.execute("SELECT count(*) FROM publication_revisions").fetchone()[0], 1)
        historical = upgraded.result("old-run")
        self.assertEqual(historical["stage"], "identity_only")
        self.assertEqual(historical["recommended_queue"], "not_evaluated")
        self.assertIsNone(historical["extractor_version"])
        self.assertEqual(historical["events"], [])
        current = process_article(upgraded, registry(), bankruptcy())
        self.assertNotEqual(current["id"], "old-run")
        self.assertEqual(current["revision_id"], "rev")
        self.assertEqual(current["events"][0]["claim"], "bankruptcy.filing")
        self.assertEqual(upgraded.result("old-run"), historical)

    def test_failed_migration_rolls_back_schema_and_keeps_backup(self):
        def partial(db):
            db.execute("ALTER TABLE processing_runs ADD COLUMN extractor_version TEXT")
            raise ValueError("Synthetic migration failure")
        with patch("risk_v2.storage.add_event_schema", side_effect=partial), self.assertRaises(ValueError):
            IntakeStore(self.path, migrate=True)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertNotIn("extractor_version", {r[1] for r in db.execute("PRAGMA table_info(processing_runs)")})
        self.assertEqual(len(list(self.path.parent.glob("*.bak"))), 1)

    def test_wal_data_is_included_in_migration_backup(self):
        with closing(sqlite3.connect(self.path)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("INSERT INTO publications VALUES('wal-pub','wal-key','wal-source','2026-08-03T00:00:00+00:00')")
            writer.commit()
            upgraded = IntakeStore(self.path, migrate=True)
            with closing(sqlite3.connect(upgraded.migration_backup)) as backup:
                self.assertIsNotNone(backup.execute("SELECT id FROM publications WHERE id='wal-pub'").fetchone())

    def test_cli_migration_and_repeat_migration(self):
        command = [sys.executable, "-m", "risk_v2", "--db", str(self.path), "migrate"]
        result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["migrated"])
        again = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertFalse(json.loads(again.stdout)["migrated"])


if __name__ == "__main__":
    unittest.main()
