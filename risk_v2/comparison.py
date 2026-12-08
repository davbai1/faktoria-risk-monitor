"""Compare source observations without voting on truth or changing credit flags."""

COMPARISON_VERSION = "evidence-comparison/2.0.0"


def compare_observations(left, right):
    """Inputs contain observation and provenance; all conclusions are review aids."""
    a, b = left["observation"], right["observation"]

    def result(relation, reason, linked=False):
        return {"relation": relation, "reason": reason, "same_event_supported": linked,
                "requires_review": relation not in {"same_source_revision", "republication", "different_event"},
                "comparison_version": COMPARISON_VERSION}

    if left["revision_id"] == right["revision_id"] and left["run_id"] != right["run_id"]:
        fields = ("event_type", "claim", "borrower_id", "affected_role", "counterparty_borrower_id",
                  "assertion", "event_status", "event_date", "attributes")
        if any(a[field] != b[field] for field in fields):
            return result("reprocessing_change", "The same source produced different machine observations; review the processing change.")
        return result("same_source_revision", "Reprocessing the same source is not independent evidence.")
    if left["extractor_version"] != right["extractor_version"]:
        return result("incompatible_processing", "Compare observations produced with the same extractor version.")
    if left["content_hash"] == right["content_hash"] and left["revision_id"] != right["revision_id"]:
        return result("republication", "Identical content is not independent corroboration.")
    same_publication = left["publication_id"] == right["publication_id"]
    if not a["borrower_id"] or not b["borrower_id"]:
        return result("source_revision" if same_publication else "unresolved_identity",
                      "An unresolved identity prevents automatic event linking.")
    if a["borrower_id"] != b["borrower_id"] or a["event_type"] != b["event_type"]:
        return result("source_revision" if same_publication else "different_event",
                      "Different affected borrowers or event categories must not be merged.")
    if a["event_type"] == "court_claim":
        if not a["counterparty_borrower_id"] or not b["counterparty_borrower_id"]:
            return result("link_review", "The claimants are not both resolved; the same docket may contain separate claims.")
        if a["counterparty_borrower_id"] != b["counterparty_borrower_id"]:
            return result("different_event", "Different verified claimants can have separate claims within one proceeding.")
    aa, bb = a["attributes"], b["attributes"]
    if (aa["docket"] and bb["docket"] and aa["docket"] != bb["docket"]) or (
            aa["authority"] and bb["authority"] and aa["authority"] != bb["authority"]):
        return result("different_event", "Different docket or authority identifies a separate proceeding.")
    linked = bool(aa["docket"] and aa["authority"] and aa["docket"] == bb["docket"]
                  and aa["authority"] == bb["authority"] and a["affected_role"] == b["affected_role"])
    if not linked:
        return result("source_revision" if same_publication else "link_review",
                      "Borrower/category overlap is insufficient: a matching docket and explicit authority are required.")
    if a["claim"] != b["claim"]:
        return result("different_claim", "The same proceeding can contain different claims, such as filing and insolvency.", True)
    if "retracted" in {a["assertion"], b["assertion"]}:
        return result("retraction", "A report about this claim has been retracted; retain all evidence for reassessment.", True)
    if a["event_status"] != b["event_status"]:
        return result("status_change", "Different reported stages may reflect a lifecycle change; verify chronology.", True)
    if (a["event_date"] and b["event_date"] and a["event_date"] != b["event_date"]) or (
            a["temporal_context"] != b["temporal_context"]):
        return result("temporal_difference", "Claims concern different or differently specified times; verify chronology.", True)
    assertions = {a["assertion"], b["assertion"]}
    if "negated" in assertions and assertions & {"asserted", "alleged"}:
        definite_time = bool(a["event_date"] and a["event_date"] == b["event_date"])
        return result("conflicting_reports" if definite_time else "potential_conflict",
                      "Sources oppose the same claim; human review must establish timing and source evidence.", True)
    if assertions & {"uncertain", "alleged"}:
        return result("uncertain_reports", "Uncertainty or allegations do not become established facts through repetition.", True)
    for field in ("amount", "currency", "percentage", "duration_value", "duration_unit"):
        if aa.get(field) is not None and bb.get(field) is not None and aa[field] != bb[field]:
            return result("attribute_disagreement", f"Sources give different {field} values for the same claim/status.", True)
    return result("consistent_reports", "The extracted claims are compatible; source independence and truth remain unverified.", True)
