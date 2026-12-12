"""Deterministic, offline routing rules for the Faktoria borrower register."""
import hashlib
import re
from datetime import datetime

MODEL_VERSION = "risk-rules/1.0.0"

EVENTS = (
    ("bankruptcy", r"bankrupt|insolven|notice of intent to (file|petition)"),
    ("asset_arrest", r"asset.{0,12}(arrest|freez|frozen|seiz)|arrest.{0,20}(asset|account|property)|interim measure|bailiff|froze.{0,24}(asset|account)|accounts?.{0,15}(block|frozen)"),
    ("delayed_wages", r"unpaid (staff|workers|wages|salaries)|wage.{0,22}(arrear|delay|late|unpaid)|salary.{0,18}(delay|arrear)|delay.{0,18}(wage|salar)|payroll.{0,14}(late|delay)|staff.{0,22}(unpaid|not been paid)|workers.{0,24}(not received|walkout)|pay arrears"),
    ("contract_loss", r"(lost|loses|loss of|cancel|terminat|not renew|non.?renewal|ended|ending).{0,42}(contract|suppl|purchas)|contract.{0,38}(cancel|terminat|not renew|ended)|drop.{0,48}supplier|deliveries (stop|halt|end)|halt.{0,22}purchases|stop.{0,22}purchases"),
    ("owner_change", r"change.{0,9}(ownership|owner|control)|chang.{0,12} hands|new (controlling )?owner|acqui[rs]|takeover|stake|controlling shareholder|buyout|sold.{0,28}shares"),
    ("management_change", r"chief (accountant|executive|financial)|finance director|management change|chief executive|\b(ceo|cfo)\b"),
    ("licence", r"licen[cs]e.{0,32}(suspen|revo|cancel|withdr|expire|denied)|(?:suspend|revok|withdraw).{0,22}licen[cs]e"),
    ("regulatory", r"regulat.{0,22}(restrict|suspend|ban)|(?:operating|production) ban|ordered.{0,18}(closure|halt)|recall of"),
    ("audit", r"(negative|qualified|adverse|disclaimer of) (audit )?opinion|going concern"),
    ("negative_media", r"critici[sz]|accusation|negative (press|media|coverage)|allegation"),
    ("court_claim", r"\b(claim|defendant|lawsuit|sued|sues)\b|commercial court|court.{0,30}(file|action)"),
)
EVENT_LABELS = {
    "court_claim": "Court claim", "asset_arrest": "Asset arrest",
    "bankruptcy": "Bankruptcy filing", "owner_change": "Change of ownership",
    "management_change": "Management change", "delayed_wages": "Delayed wages",
    "contract_loss": "Loss of contract", "regulatory": "Regulatory restriction",
    "licence": "Licence issue", "audit": "Audit opinion", "negative_media": "Negative coverage",
    "unknown": "Unclassified mention",
}
FILING_REF = re.compile(r"\b(?:[a-z]{1,3}\d{1,3}-\d{2,}/(?:\d{2}|\d{4})\b|(?:case|docket|file)\s*(?:no\.?|number|#|:)\s*([a-z0-9][a-z0-9/-]{3,}))", re.I)
CURRENCY = re.compile(r"(?:\$|usd\s*)\s*(\d[\d, ]*(?:\.\d+)?)\s*(million|thousand|m\b|k\b)?|\b(\d[\d, ]*(?:\.\d+)?)\s*(million|thousand|m\b|k\b)?\s*usd\b", re.I)


def words(value):
    return " ".join(re.findall(r"[a-z0-9]+", str(value).lower()))


def contains(haystack, needle):
    return bool(needle) and f" {needle} " in f" {haystack} "


def source_amount(raw):
    match = CURRENCY.search(raw)
    if not match:
        return None
    number, unit = (match[1], match[2]) if match[1] else (match[3], match[4])
    factor = {"million": 1_000_000, "m": 1_000_000, "thousand": 1_000, "k": 1_000}
    return float(number.replace(" ", "").replace(",", "")) * factor.get((unit or "").lower(), 1)


def signature(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:20]


def assess(mention, borrower):
    """Route one candidate. String similarity is never sufficient proof of identity."""
    raw = f"{mention.get('headline', '')}. {mention.get('snippet', '')}".lower()
    content = words(raw)
    name = words(borrower.get("name", ""))
    tax_id = str(borrower.get("tax_id", "")).strip()
    exact_id = bool(tax_id and re.search(rf"(?<!\d){re.escape(tax_id)}(?!\d)", raw))
    place = any(contains(content, words(borrower.get(f, ""))) for f in ("city", "region"))
    name_words = [w for w in name.split() if w not in {
        "llc", "ltd", "jsc", "pjsc", "inc", "company", "co", "group", "the", "of",
    }]
    has_name = any(contains(content, w) for w in name_words if len(w) >= 3)
    # A full multi-word legal name from a named news outlet can open a provisional
    # alert even without geography. One-word names and anonymous posts require corroboration.
    try:
        similarity = float(mention.get("match_confidence") or 0)
    except ValueError:
        similarity = 0
    legal_name = (len(name_words) >= 2 and contains(content, name) and similarity >= .96
                  and mention.get("source_type") in {"regional_news", "news_aggregator"})
    verified = exact_id or (has_name and place) or legal_name
    identity = "Tax ID matched the registry." if exact_id else (
        "Name and registered location match." if has_name and place else
        "The named news source gives the complete multi-word legal name; confirm the identity before action."
        if legal_name else "The source does not establish the borrower's identity."
    )
    event = next((kind for kind, pattern in EVENTS if re.search(pattern, raw)), "unknown")
    if event == "unknown" and mention.get("source_type") == "court_registry":
        event = "court_claim"
    borrower_id = str(borrower.get("borrower_id") or mention.get("matched_borrower_id", ""))
    day = str(mention.get("timestamp", ""))[:10]
    # Stable docket IDs group later filings. With no docket, only equivalent headlines
    # are eligible for a merge inside the application's seven-day duplicate window.
    ref = FILING_REF.search(raw) if event in ("court_claim", "bankruptcy", "asset_arrest") else None
    title = words(mention.get("headline", ""))
    seed = "docket/" + (ref[1] or ref[0]).lower() if ref else (
        "headline/" + signature(title) if title else "mention/" + mention["mention_id"]
    )
    event_key = f"{borrower_id}/{event}/{seed}"
    def result(route, reason):
        return dict(route=route, borrower_id=borrower_id, event_type=event, reason=reason,
                    event_key=event_key, identity=identity, version=MODEL_VERSION)
    if not borrower or day < (borrower.get("active_from") or "") or (
        borrower.get("active_to") and day > borrower["active_to"]
    ):
        return result("dismiss", "The registry has no active facility for this borrower on the publication date.")
    if event == "unknown":
        return result("dismiss", "No monitored risk signal was recognised. The source remains in the intake register.")
    if not exact_id and re.search(r"(?:tax\s*id|taxpayer id|\btin|\binn)\s*[:#]?\s*(\d{10})\b", raw):
        return result("dismiss", "The published tax ID belongs to another entity.")
    if event == "court_claim":
        if re.search(r"hearings? (scheduled|postponed|adjourned)|(?:postponed|adjourned) hearing", raw):
            return result("dismiss", "Procedural follow-up with no substantive change identified.")
        if re.search(r"\b(claimant|plaintiff)\s*[:\-]\s*" + re.escape(borrower.get("name", "").lower()), raw):
            return result("dismiss", "The borrower is listed as the claimant.")
    if not verified:
        return result("review", "A risk signal was found, but the name alone cannot identify the borrower. Verify the source.")
    if event in {"regulatory", "licence", "audit", "negative_media"}:
        return result("review", "The committee has not approved a materiality rule for this event type.")
    if event == "court_claim":
        amount = source_amount(raw)
        exposure = float(borrower.get("exposure_usd") or 0)
        if re.search(r"\bbank\b|tax (authority|service)", raw):
            return result("alert", "A bank or tax authority is named in the court claim. Check the parties and record the assessment.")
        if exposure and amount is not None and amount / exposure >= .05:
            return result("alert", f"The reported claim equals {100*amount/exposure:.1f}% of the registered exposure.")
        return result("review", "Check the amount, the defendant and previous claims before deciding materiality.")
    if event == "management_change" and re.search(r"planned succession|planned retirement|as planned|routine appointment", raw):
        return result("dismiss", "The source describes a planned management transition.")
    if event == "contract_loss":
        shares = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*(?:%|percent|per cent)", raw)]
        disruption = re.search(r"deliveries (stopped|halted)|looking for new buyers|largest customer|main customer", raw)
        if (not shares and not disruption) or (shares and max(shares) < 33):
            return result("review", "Confirm the customer's share of sales and the impact on the facility.")
    if event == "delayed_wages" and re.search(
        r"inspector|prosecutor|stop.{0,12}work|work stoppage|strike|walkout|"
        r"(?:[4-9]|[1-9]\d+|four|five|six|seven|eight) weeks?|(?:a|one|two|three|\d+) months?", raw
    ):
        return result("alert", "Wage arrears meet a committee severity trigger. Check the duration and affected staff.")
    if event == "management_change" and re.search(r"abrupt|without explanation|unexplained|investigat|shareholder conflict|resign.{0,32}(same day|together)", raw):
        return result("alert", "A senior management change is linked to an elevated-risk circumstance.")
    if event == "owner_change" and (re.search(r"controlling (stake|interest)|enforcement of a pledge|newly registered buyer", raw)
                                    or any(float(p) >= 50 for p in re.findall(r"(\d+(?:\.\d+)?)\s*%", raw))):
        return result("alert", "The source describes a change of controlling interest.")
    if event in ("owner_change", "management_change", "delayed_wages"):
        return result("review", "The borrower was identified. An analyst must assess severity and supporting evidence.")
    return result("alert", f"{EVENT_LABELS[event]} detected for an identified borrower. Analyst assessment required.")


def same_event_window(event_key, first_ts, new_ts):
    if "/docket/" in event_key:
        return True
    return abs((datetime.fromisoformat(first_ts) - datetime.fromisoformat(new_ts)).total_seconds()) <= 7 * 86400
