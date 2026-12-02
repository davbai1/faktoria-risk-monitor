"""Regression cases for evidence received after an analyst has already signed."""
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

import store
import views


class ReassessmentTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.db = Path(temporary.name) / "monitor.sqlite3"
        self.borrowers = store.registry()
        self.original = store.scenario_rows(store.fixtures()["typical"])[0]
        store.initialize(self.db)
        self.case_id = self.ingest(self.original)

    def ingest(self, row):
        return store.ingest_batch(self.db, [row], self.borrowers)[0]

    def rows(self, sql):
        with closing(store.connect(self.db)) as db:
            return db.execute(sql, (self.case_id,)).fetchall()

    def case(self):
        return self.rows("SELECT * FROM cases WHERE id=?")[0]

    def sign(self, action, actor="AN-01", confirmed=True, when=None):
        store.record_decision(self.db, self.case_id, self.case()["version"], actor, action,
                              "court_claim", "Verified the evidence in the docket.", confirmed, when)

    def test_followup_remains_visible_until_signed_and_preserves_every_decision(self):
        first_deadline = self.case()["deadline"]
        self.sign("watch", when="2026-05-30 11:00:00")
        store.initialize(self.db)  # Existing installations are reopened without a schema migration.
        copy = dict(self.original, mention_id="REPRINT", source_name="Another news service",
                    headline=self.original["headline"].upper(), snippet=self.original["snippet"].replace(" ", "   "))
        self.assertEqual(self.ingest(copy), self.case_id)
        self.ingest(dict(self.original, mention_id="HEARING", snippet="Hearing postponed. " + self.original["snippet"]))
        self.assertEqual(self.case()["state"], "assessed")

        # Distinct text, same docket; it was published before the most recent signature.
        followup = dict(self.original, mention_id="COURT-UPDATE", timestamp="2026-05-29 12:00:00",
                        headline="The bank amends its claim in Case A12-96385/2026",
                        snippet="Quilpel Trade Bank increases its claim against the defendant, TIN 8166299633, to $150,000.")
        self.assertEqual(self.ingest(followup), self.case_id)
        self.assertEqual(self.ingest(followup), self.case_id)
        self.assertEqual((self.case()["state"], self.case()["deadline"]), ("reopened", first_deadline))
        self.assertEqual(self.rows("SELECT action FROM credit_flags WHERE case_id=?")[0][0], "watch")
        with self.assertRaisesRegex(ValueError, "latest source or signed decision"):
            self.sign("escalate", when="2026-05-29 13:00:00")
        self.sign("escalate", actor="AN-03")
        flag = self.rows("SELECT * FROM credit_flags WHERE case_id=?")[0]
        self.assertEqual((flag["action"], flag["actor"]), ("escalate", "AN-03"))

        self.ingest(dict(followup, mention_id="COURT-ORDER", snippet=followup["snippet"]+" The court has issued its final order."))
        with self.assertRaisesRegex(ValueError, "clearing the existing credit flag"):
            self.sign("close", confirmed=False)
        self.assertEqual(self.case()["state"], "reopened")
        self.sign("close")
        self.assertEqual(self.case()["state"], "assessed")
        self.assertEqual(self.rows("SELECT * FROM credit_flags WHERE case_id=?"), [])
        log = self.rows("SELECT action,detail FROM journal WHERE case_id=? ORDER BY seq")
        self.assertEqual([r["action"] for r in log if r["action"] in store.ACTIONS.values()],
                         ["Place on watch", "Escalate to committee", "Close, no action"])
        self.assertEqual(sum(r["action"] == "Reassessment requested" for r in log), 2)
        self.assertIn("Previous credit flag cleared", log[-1]["detail"])
        case = self.case()
        page = views.case_detail(case, self.rows("SELECT * FROM mentions WHERE case_id=?"),
                                 self.rows("SELECT * FROM journal WHERE case_id=? ORDER BY seq DESC"),
                                 self.borrowers[case["borrower_id"]], None, "")
        self.assertIn("initial assessment", page)
        self.assertIn("within 48 hours of the first publication", page)

    def test_lower_priority_truncated_republication_keeps_signature(self):
        article, excerpt = store.scenario_rows(store.fixtures()["hard"])
        self.case_id = self.ingest(article)
        store.record_decision(self.db, self.case_id, self.case()["version"], "AN-02", "watch",
                              "contract_loss", "Verified the published loss of the named retailer.", True)
        self.assertEqual(self.ingest(excerpt), self.case_id)
        self.assertEqual(self.case()["state"], "assessed")

    def test_actionable_information_reopens_a_signed_dismissal(self):
        dismissed = dict(self.original, mention_id="CASE-HEARING", headline="Case A25-11350/2026",
                         snippet="Hearing postponed in the claim; defendant TIN 8166299633.")
        self.case_id = self.ingest(dismissed)
        self.assertEqual(self.case()["route"], "dismiss")
        self.sign("close", confirmed=False)
        self.ingest(dict(dismissed, mention_id="CASE-CLAIM", snippet="Quilpel Trade Bank files its claim against defendant TIN 8166299633."))
        self.assertEqual((self.case()["route"], self.case()["state"]), ("alert", "reopened"))


if __name__ == "__main__":
    unittest.main()
