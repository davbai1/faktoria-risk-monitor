"""Release 2.0 routing rules: roles, exact legal names, namesakes, open types and the repeat rule."""
import sqlite3
import unittest

import engine
import engine_v1
import store


def borrower(bid, name, tax_id, industry, region, city, exposure=1_000_000, active_from="2020-01-01", active_to=""):
    return {"borrower_id": bid, "name": name, "tax_id": tax_id, "industry": industry, "region": region,
            "city": city, "exposure_usd": str(exposure), "analyst_id": "AN-01",
            "active_from": active_from, "active_to": active_to, "status": "active"}


ALPHA = borrower("T1", "Alpharen Foods LLC", "1111111111", "Dairy", "Nordmark", "Helby", exposure=200_000)
BAKERY = borrower("T2", "Corvex LLC", "2222222222", "Bakery and confectionery", "Westra", "Ostby")
DAIRY = borrower("T3", "Corvex LLC", "3333333333", "Dairy", "Eastra", "Penholm")
SHORT = borrower("T4", "Molvenka Trade LLC", "4444444444", "Grocery distribution", "Kesmark", "Rivby")
OPTIMA = borrower("T5", "Optima JSC", "5555555555", "Meat and poultry", "Kesmark", "Rivby")
HOUSE = borrower("T6", "Trading House Optima LLC", "6666666666", "Meat and poultry", "Westra", "Ostby")
REGISTRY = engine.Registry([ALPHA, BAKERY, DAIRY, SHORT, OPTIMA, HOUSE])


def mention(headline, snippet, source_type="regional_news", source_name="Interlink Newswire",
            ts="2026-08-10 09:00:00", mid="X1", candidate="T1"):
    return {"mention_id": mid, "timestamp": ts, "source_type": source_type, "source_name": source_name,
            "headline": headline, "snippet": snippet, "matched_borrower_id": candidate, "match_confidence": "0.9"}


def route(item, who, **kwargs):
    return engine.assess(item, who, REGISTRY, **kwargs)


class RolesAndLegalNames(unittest.TestCase):
    def test_exact_legal_name_in_the_defendant_field_identifies_the_borrower_without_a_tax_id(self):
        item = mention("A10-1/2026 | ALPHAREN FOODS LLC",
                       "PLAINTIFF: Brenn Oil LLC | RESPONDENT: ALPHAREN FOODS LLC | RESPONDENT TAX ID: n/a | CLAIM USD 20000",
                       source_type="court_registry", source_name="Commercial courts registry")
        result = route(item, ALPHA)
        self.assertEqual(result["route"], "alert")
        self.assertIn("exact registered legal name", result["identity"])
        self.assertEqual(engine_v1.assess(item, ALPHA)["route"], "review")

    def test_borrower_listed_as_claimant_is_not_a_risk_event(self):
        item = mention("A10-2/2026 | ALPHAREN FOODS LLC",
                       "PLAINTIFF: ALPHAREN FOODS LLC | RESPONDENT: Brenn Oil LLC | CLAIM USD 90000",
                       source_type="court_registry", source_name="Commercial courts registry")
        self.assertEqual(route(item, ALPHA)["reason"], "The borrower is listed as the claimant.")

    def test_a_longer_company_name_in_the_defendant_field_is_a_different_entity(self):
        item = mention("A10-4/2026 | ALPHAREN FOODS CONSTRUCTION LLC",
                       "PLAINTIFF: Brenn Oil LLC | RESPONDENT: ALPHAREN FOODS CONSTRUCTION LLC | CLAIM USD 90000",
                       source_type="court_registry", source_name="Commercial courts registry")
        self.assertEqual(route(item, ALPHA)["reason"], "The defendant is a different entity.")

    def test_a_claimants_tax_id_does_not_dismiss_the_defendant(self):
        item = mention("Case A10-5/2026: Brenn Oil LLC v. Alpharen Foods LLC",
                       "Claimant: Brenn Oil LLC (TIN 9999999999). Defendant: Alpharen Foods LLC. Claim $90,000.",
                       source_type="court_registry", source_name="Commercial courts registry")
        self.assertEqual(route(item, ALPHA)["route"], "alert")
        self.assertEqual(engine_v1.assess(item, ALPHA)["route"], "dismiss")

    def test_a_different_defendant_is_dismissed(self):
        item = mention("A10-3/2026 | GRAND PLUS LLC",
                       "PLAINTIFF: Brenn Oil LLC | RESPONDENT: GRAND PLUS LLC | CLAIM USD 90000 | Alpharen Foods",
                       source_type="court_registry", source_name="Commercial courts registry")
        self.assertEqual(route(item, ALPHA)["reason"], "The defendant is a different entity.")


class Namesakes(unittest.TestCase):
    def test_industry_separates_two_borrowers_with_the_same_name(self):
        item = mention("Prosecutor opens inquiry into wage arrears at Corvex",
                       "Drivers refused to go out on routes until the debts are paid at the bakery.", candidate="T2")
        result = route(item, BAKERY)
        self.assertEqual(result["route"], "alert")
        self.assertIn("industry separates the registry namesakes", result["identity"])

    def test_the_matcher_candidate_is_rejected_when_the_details_fit_its_namesake(self):
        item = mention("Prosecutor opens inquiry into wage arrears at Corvex",
                       "Drivers refused to go out on routes until the debts are paid at the bakery.", candidate="T3")
        result = route(item, DAIRY)
        self.assertEqual(result["route"], "dismiss")
        self.assertIn("namesake T2", result["reason"])

    def test_the_system_does_not_guess_between_namesakes(self):
        item = mention("", "At Corvex nobody has been paid: three weeks without pay, says an anonymous worker.",
                       source_type="industry_channel", source_name="@workers_chat", candidate="T2")
        result = route(item, BAKERY)
        self.assertEqual(result["event_type"], "delayed_wages")
        self.assertEqual(result["route"], "dismiss")
        self.assertIn("searchable archive", result["reason"])

    def test_short_name_alone_stays_in_review(self):
        item = mention("Molvenka Trade replaces finance director",
                       "No explanation was given for the departure.", candidate="T4")
        result = route(item, SHORT)
        self.assertEqual(result["route"], "review")
        self.assertIn("name alone cannot identify", result["reason"])

    def test_a_source_that_does_not_name_the_borrower_is_not_verified(self):
        item = mention("Employees of dairy company Atlas Group report delayed wages",
                       "Staff say pay is two months late. The plant is in Helby.")
        result = route(item, ALPHA)
        self.assertEqual(result["route"], "review")
        self.assertEqual(result["identity"], "The source does not name this borrower.")

    def test_short_name_cannot_borrow_identity_from_the_outlet_or_industry(self):
        item = mention("Molvenka loses its largest customer", "The wholesale chain accounted for 51% of sales.",
                       source_name="Kesmark Daily", candidate="T4")
        result = route(item, SHORT)
        self.assertEqual(result["route"], "review")
        self.assertIn("Only the short name matches", result["identity"])

    def test_a_longer_registry_name_in_the_text_points_to_that_borrower(self):
        item = mention("Trading House Optima LLC loses licence",
                       "Customers are already switching to other suppliers. The firm is based in Rivby.", candidate="T5")
        result = route(item, OPTIMA)
        self.assertEqual(result["route"], "dismiss")
        self.assertIn("namesake T6", result["reason"])

    def test_regional_outlet_supplies_the_location(self):
        item = mention("Molvenka Trade loses its largest customer",
                       "The chain accounted for 51% of the company's sales.", source_name="Kesmark Daily", candidate="T4")
        result = route(item, SHORT)
        self.assertEqual((result["event_type"], result["route"]), ("contract_loss", "alert"))


class PlainLanguageAndOpenTypes(unittest.TestCase):
    def test_plain_language_events_are_recognised(self):
        cases = {
            "owes wages to 200 employees, the labour inspectorate said": "delayed_wages",
            "director detained; the company names an interim head as investigators look into deals": "management_change",
            "auditor resigns, citing a working capital deficit": "audit",
            "loses licence; it has 60 days to sell remaining stock": "licence",
        }
        for text, kind in cases.items():
            with self.subTest(text=text):
                result = route(mention(f"Alpharen Foods LLC {text}", "The company is based in Helby."), ALPHA)
                self.assertEqual((result["event_type"], result["route"]), (kind, "alert"))

    def test_open_type_without_a_stated_effect_waits_for_the_committee_definition(self):
        result = route(mention("Regulator revokes licence of Alpharen Foods LLC", "The firm is based in Helby."), ALPHA)
        self.assertEqual((result["event_type"], result["route"]), ("licence", "review"))
        self.assertIn("committee has not approved", result["reason"])

    def test_open_type_with_a_stated_effect_alerts(self):
        result = route(mention("Regulator revokes licence of Alpharen Foods LLC",
                               "Customers are already switching to other suppliers. The firm is based in Helby."), ALPHA)
        self.assertEqual(result["route"], "alert")

    def test_a_negated_effect_does_not_pass_the_interim_test(self):
        result = route(mention("Regulator suspends licence of Alpharen Foods LLC",
                               "The company says there will be no stoppage. The firm is based in Helby."), ALPHA)
        self.assertEqual((result["event_type"], result["route"]), ("licence", "review"))

    def test_going_concern_alone_is_not_a_direct_effect(self):
        plain = route(mention("Alpharen Foods LLC auditor adds going concern note", "The firm is based in Helby."), ALPHA)
        self.assertEqual((plain["event_type"], plain["route"]), ("audit", "review"))
        doubt = route(mention("Alpharen Foods LLC auditor adds going concern note",
                              "The auditor cites a material uncertainty. The firm is based in Helby."), ALPHA)
        self.assertEqual(doubt["route"], "alert")

    def test_a_stated_small_share_outweighs_largest_customer(self):
        result = route(mention("Alpharen Foods LLC loses its largest customer",
                               "The chain accounted for 12% of sales. The firm is based in Helby."), ALPHA)
        self.assertEqual((result["event_type"], result["route"]), ("contract_loss", "review"))

    def test_model_hint_is_used_only_when_the_rules_find_nothing(self):
        quiet = mention("Alpharen Foods LLC holds staff meeting", "The company is based in Helby.")
        self.assertEqual(route(quiet, ALPHA)["event_type"], "unknown")
        self.assertEqual(route(quiet, ALPHA, event_hint="delayed_wages")["event_type"], "delayed_wages")
        loud = mention("Alpharen Foods LLC loses licence", "Customers are already switching. Helby.")
        self.assertEqual(route(loud, ALPHA, event_hint="delayed_wages")["event_type"], "licence")


class RepeatRule(unittest.TestCase):
    def claim(self, docket, ts, mid):
        return mention(f"{docket} | ALPHAREN FOODS LLC",
                       f"PLAINTIFF: Supplier {mid} LLC | RESPONDENT: ALPHAREN FOODS LLC | RESPONDENT TAX ID: 1111111111 | CLAIM USD 900",
                       source_type="court_registry", source_name="Commercial courts registry", ts=ts, mid=mid)

    def run_claims(self, *items, close_first=False):
        db = sqlite3.connect(":memory:")
        db.row_factory = sqlite3.Row
        db.executescript(store.SCHEMA)
        original, engine.default_registry = engine.default_registry, lambda: REGISTRY
        try:
            for index, item in enumerate(items):
                store.ingest(db, item, ALPHA)
                if close_first and index == 0:
                    db.execute("UPDATE cases SET state='assessed', action='close'")
            return [r["route"] for r in db.execute("SELECT route FROM mentions ORDER BY rowid")]
        finally:
            engine.default_registry = original
            db.close()

    def test_a_news_story_and_the_filing_it_reports_are_one_claim(self):
        story = mention("Supplier sues Alpharen Foods LLC", "Brenn Oil LLC filed a claim for $900. Helby.",
                        ts="2026-08-10 09:00:00", mid="N1")
        routes = self.run_claims(story, self.claim("A2-20/2026", "2026-08-11 09:00:00", "C2"))
        self.assertEqual(routes, ["review", "review"])

    def test_the_same_creditor_twice_is_not_a_repeat(self):
        first = self.claim("A1-10/2026", "2026-08-10 09:00:00", "C1")
        second = dict(self.claim("A2-20/2026", "2026-08-12 09:00:00", "C1"), mention_id="C1b")
        self.assertEqual(self.run_claims(first, second), ["review", "review"])

    def test_a_case_the_analyst_closed_does_not_count(self):
        routes = self.run_claims(self.claim("A1-10/2026", "2026-08-10 09:00:00", "C1"),
                                 self.claim("A2-20/2026", "2026-08-12 09:00:00", "C2"), close_first=True)
        self.assertEqual(routes, ["review", "review"])

    def test_second_distinct_claim_within_seven_days_alerts(self):
        routes = self.run_claims(self.claim("A1-10/2026", "2026-08-10 09:00:00", "C1"),
                                 self.claim("A2-20/2026", "2026-08-14 09:00:00", "C2"))
        self.assertEqual(routes, ["review", "alert"])

    def test_claims_further_apart_stay_in_review(self):
        routes = self.run_claims(self.claim("A1-10/2026", "2026-08-01 09:00:00", "C1"),
                                 self.claim("A2-20/2026", "2026-08-14 09:00:00", "C2"))
        self.assertEqual(routes, ["review", "review"])


class DemoCases(unittest.TestCase):
    def test_three_demo_cases_route_as_presented(self):
        borrowers = store.registry()
        rows = {r["mention_id"]: r for r in store.read_csv(store.SOURCES / "demo" / "mentions.csv")}
        expected = {"M3844402": "alert", "M9521623": "alert", "M7597322": "review", "DEMO-ANON-01": "dismiss"}
        for mid, want in expected.items():
            with self.subTest(mid=mid):
                result = engine.assess(rows[mid], borrowers[rows[mid]["matched_borrower_id"]])
                self.assertEqual(result["route"], want)
        anonymous = engine.assess(rows["DEMO-ANON-01"], borrowers["B48430"])
        self.assertIn("share this name", anonymous["reason"])
        self.assertTrue(anonymous["identity"].startswith("2 registry borrowers"))


if __name__ == "__main__":
    unittest.main()
