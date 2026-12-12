"""The evaluation code itself: one-to-one crediting, the inclusive 48-hour clock, intervals and the claims ledger."""
import csv
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evaluation"))

import claims  # noqa: E402
import intervals  # noqa: E402
import score  # noqa: E402


class UniqueCredits(unittest.TestCase):
    def test_one_card_cannot_credit_two_events(self):
        self.assertEqual(len(score.unique_credits({"E1": {7: 0.0}, "E2": {7: 1.0}})), 1)

    def test_maximum_matching_reassigns_a_card_to_cover_both_events(self):
        matched = score.unique_credits({"E1": {7: 0.0, 8: 2.0}, "E2": {7: 1.0}})
        self.assertEqual(matched, {"E1": 8, "E2": 7})


class Clock(unittest.TestCase):
    def evaluate(self, second_hours):
        folder = Path(self.tmp.name) / "evidence" / "clock"
        folder.mkdir(parents=True)
        first = {"mention_id": "C1", "timestamp": "2026-08-10 09:00:00", "source_type": "regional_news",
                 "source_name": "Interlink Newswire", "headline": "Grinovren Household LLC staff meeting",
                 "snippet": "The company is based in Renwick, Sarnova.", "matched_borrower_id": "B86494",
                 "match_confidence": "0.9"}
        hours, minutes = divmod(int(second_hours * 60), 60)
        day, hour = divmod(9 + hours, 24)
        second = dict(first, mention_id="C2", timestamp=f"2026-08-{10 + day:02d} {hour:02d}:{minutes:02d}:00",
                      headline="Grinovren Household LLC owes wages to 200 employees",
                      snippet="The company is based in Renwick, Sarnova. The labour inspectorate confirmed the arrears.")
        for name, data in (("mentions.csv", [first, second]),
                           ("gold.csv", [{"mention_id": m, "event_id": "E1", "borrower_id": "B86494", "material": "1",
                                          "expected_route": "alert", "reason": "test"} for m in ("C1", "C2")])):
            with (folder / name).open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=list(data[0]), lineterminator="\n")
                writer.writeheader()
                writer.writerows(data)
        original = score.ROOT
        score.ROOT = Path(self.tmp.name)
        try:
            return score.evaluate("clock", Path(self.tmp.name), {"start": "", "end": ""})
        finally:
            score.ROOT = original

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_an_alert_at_exactly_48_hours_counts(self):
        self.assertEqual(self.evaluate(48)["detected"], 1)

    def test_an_alert_after_48_hours_does_not(self):
        self.assertEqual(self.evaluate(48.5)["detected"], 0)


class Uncertainty(unittest.TestCase):
    def test_wilson_interval_matches_a_known_value(self):
        self.assertEqual(intervals.wilson(16, 24)["ci95"], [0.4671, 0.8203])

    def test_exact_mcnemar(self):
        self.assertEqual(intervals.mcnemar(3, 0)["p_value"], 0.25)
        self.assertEqual(intervals.mcnemar(0, 0)["p_value"], 1.0)

    def test_kappa_is_one_for_perfect_agreement(self):
        rows = [{"a_material": v, "b_material": v} for v in "1100"]
        self.assertEqual(intervals.kappa(rows)["kappa"], 1.0)


class Ledger(unittest.TestCase):
    def test_every_computed_claim_matches(self):
        results = claims.evaluate()
        self.assertTrue(results)
        self.assertEqual([r for r in results if r["status"] == "MISMATCH"], [])
        self.assertTrue(all(r["kind"] for r in results))


if __name__ == "__main__":
    unittest.main()
