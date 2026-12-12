"""Deterministic, offline routing rules for the Faktoria borrower register · release 2.

Release 2 changes three things against risk-rules/1.0.0 (kept byte-for-byte in engine_v1.py):

1. A wider event extractor that reads who is the defendant, the debtor or the contract party,
   and recognises the plain-language forms the first release missed ("loses its largest
   customer", "owes wages to 200 employees", "director detained", "auditor resigns").
2. Borrower matching by exact legal name and tax ID, with namesakes kept apart. When several
   registry borrowers share a name, a tax ID, site or industry must single one out; otherwise
   the source stays in the searchable archive. The system never guesses between namesakes.
3. An interim materiality test for the four risk types the committee has not yet defined
   (licence, regulatory restriction, audit opinion, negative coverage): an alert needs the
   source itself to state a direct effect on operations or solvency; everything else goes to
   review until the committee approves the definitions.

String similarity is never sufficient proof of identity, and an analyst signs every decision.
"""
import csv
import hashlib
import html
import re
from datetime import datetime
from pathlib import Path

MODEL_VERSION = "risk-rules/2.0.0"
REGISTRY = Path(__file__).resolve().parent / "evidence" / "borrowers.csv"

EVENTS = (
    ("bankruptcy", r"bankrupt|insolven|notice of intent to (file|petition)"),
    ("asset_arrest", r"asset.{0,12}(arrest|freez|frozen|seiz)|arrest.{0,20}(asset|account|property)|interim measure|bailiff|froze.{0,24}(asset|account)|accounts?.{0,15}(block|frozen)"),
    ("delayed_wages", r"unpaid (staff|workers|wages|salaries)|wage.{0,22}(arrear|delay|late|unpaid)|salary.{0,18}(delay|arrear)|delay.{0,18}(wage|salar)|payroll.{0,14}(late|delay)|staff.{0,22}(unpaid|not been paid)|workers.{0,24}(not received|walkout)|pay arrears"
                      r"|\bowes?\s+(?:\w+\s+)?(?:wages|salaries)|\bowed\s+(?:\w+\s+)?(?:wages|salaries)"
                      r"|\b(?:advance|wages?|salar(?:y|ies)|pay)\b.{0,20}\b(?:had|has|have) not (?:arrived|been paid|come)"
                      r"|\bwithout (?:a cent|pay|wages|salary)\b"),
    ("contract_loss", r"\b(lost|loses|loss of|cancel|terminat|not renew|non.?renewal|ended|ending).{0,42}(contract|suppl|purchas)|\bcontract.{0,38}\b(cancel|terminat|not renew|ended)|drop.{0,48}supplier|deliveries (stop|halt|end)|halt.{0,22}purchases|stop.{0,22}purchases"
                      r"|\b(?:lose|loses|lost|losing)\s+(?:its\s+|a\s+|the\s+|their\s+)?(?:largest|biggest|main|key|major|anchor)\s+(?:customer|client|buyer)"
                      r"|\bstop(?:s|ped)?\s+buying\b"),
    ("owner_change", r"change.{0,9}(ownership|owner|control)|chang.{0,12} hands|new (controlling )?owner|acqui[rs]|takeover|stake|controlling shareholder|buyout|sold.{0,28}shares"
                     r"|\bcontrol of\b.{0,60}\bpass(?:es|ed)?\s+to\b"),
    ("management_change", r"chief (accountant|executive|financial)|finance director|management change|chief executive|\b(ceo|cfo)\b"
                          r"|\bdirector\b.{0,60}\b(?:detained|arrested|dismissed|fired|steps? down|stepped down|resign\w*)\b"
                          r"|\binterim (?:head|director|chief)\b"),
    ("licence", r"licen[cs]e.{0,32}(suspen|revo|cancel|withdr|expire|denied)|(?:suspend|revok|withdraw).{0,22}licen[cs]e"
                r"|\b(?:lose|loses|lost|losing)\s+(?:its\s+|the\s+|a\s+)?licen[cs]e"),
    ("regulatory", r"regulat.{0,22}(restrict|suspend|ban)|(?:operating|production) ban|ordered.{0,18}(closure|halt)|recall of"
                   r"|\b(?:production|operations)\b.{0,60}\b(?:stopped|halted|suspended)\b.{0,30}\b(?:inspection|regulator|authorit\w*)"),
    ("audit", r"(negative|qualified|adverse|disclaimer of) (audit )?opinion|going concern"
              r"|\bauditor\b.{0,40}\b(?:resign\w*|withdr\w*|quits?|steps? down)\b"),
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
# The four risk types without a committee-approved materiality definition.
OPEN_TYPES = ("licence", "regulatory", "audit", "negative_media")
# Interim general test for the open types: the source must state a direct effect.
DIRECT_EFFECT = re.compile(
    r"only (?:production )?(?:facility|plant|site)|at least \d+ (?:weeks?|months?)|stoppage"
    r"|\b(?:\d+|thirty|sixty|ninety) days to (?:sell|close|wind|stop)|remaining stock"
    r"|customers? (?:are |is )?(?:already )?(?:switching|moving|leaving)"
    r"|(?:removing|remove|pulled|pulling)\b.{0,40}\bfrom (?:the )?shelves"
    r"|working capital deficit|overdue (?:debts?|payments?)|unpaid suppliers|going concern")
NEGATED = re.compile(r"\b(?:no|not|never|without|denie[sd]|den(?:y|ies)|ruled out|removed|lifted|dropped)\b[^.;]*$")


def direct_effect(event, raw):
    """Interim general test: a stated, non-negated effect on operations or solvency."""
    for match in DIRECT_EFFECT.finditer(raw):
        if NEGATED.search(raw[max(0, match.start() - 40):match.start()]):
            continue
        if event == "audit" and match[0] == "going concern" and not re.search(r"material uncertainty|significant doubt", raw):
            continue
        return True
    return False


FILING_REF = re.compile(r"\b(?:[a-z]{1,3}\d{1,3}-\d{2,}/(?:\d{2}|\d{4})\b|(?:case|docket|file)\s*(?:no\.?|number|#|:)\s*([a-z0-9][a-z0-9/-]{3,}))", re.I)
CURRENCY = re.compile(r"(?:\$|usd\s*)\s*(\d[\d, ]*(?:\.\d+)?)\s*(million|thousand|m\b|k\b)?|\b(\d[\d, ]*(?:\.\d+)?)\s*(million|thousand|m\b|k\b)?\s*usd\b", re.I)
OTHER_TIN = re.compile(r"(?:tax\s*id|taxpayer id|\btin|\binn)\s*[:#]?\s*(\d{10})\b")
# Party fields in court filings, in both registry layouts.
CLAIMANT = re.compile(r"(?<![\w-])(?:claimant|plaintiff|applicant|creditor)\s*[:\-]\s*([^|.;(\n]+)")
DEFENDANT = re.compile(r"(?<![\w-])(?:defendant|respondent|debtor)\s*[:\-]\s*([^|.;(\n]+)")
PARTY_LABEL = re.compile(r"(?<![\w-])(claimant|plaintiff|applicant|creditor|defendant|respondent|debtor)\b")
SHORT_SKIP = {"trading", "house", "trade"}
LEGAL_FORMS = {"llc", "ltd", "jsc", "pjsc", "inc", "plc"}
GENERIC = {"company", "co", "group", "the", "of"}
ANONYMOUS = {"industry_channel"}
# Industry evidence must come from words outside the borrower's own name.
INDUSTRY_WORDS = {
    "Bakery and confectionery": ("bakery", "bakeries", "baker", "bakers", "confectionery"),
    "Dairy": ("dairy", "milk"),
    "Meat and poultry": ("meat", "poultry", "meat processing", "sausage"),
    "Frozen foods": ("frozen foods", "freezing facility", "frozen food"),
    "Beverages": ("beverages", "beverage", "bottling", "brewery"),
    "Household goods": ("household goods",),
    "Grocery distribution": ("grocery", "wholesale"),
    "Fresh produce": ("fresh produce", "vegetables", "greenhouse"),
    "Logistics": ("logistics", "trucking", "freight"),
    "Packaging": ("packaging", "carton"),
}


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


def core_name(borrower):
    """Registry name without its legal form: the name a newspaper would print."""
    return " ".join(w for w in words(borrower.get("name", "")).split() if w not in LEGAL_FORMS | GENERIC)


def short_name(core):
    """The distinctive word of a name: the first one that is not a generic prefix such as 'Trading House'."""
    parts = core.split()
    return next((w for w in parts if w not in SHORT_SKIP), parts[0] if parts else "")


class Registry:
    """Name index used to keep namesakes apart."""

    def __init__(self, rows):
        self.rows = list(rows)
        self.by_core, self.by_short, self.by_legal = {}, {}, {}
        for row in self.rows:
            core = core_name(row)
            if not core:
                continue
            self.by_core.setdefault(core, []).append(row)
            self.by_short.setdefault(short_name(core), []).append(row)
            self.by_legal.setdefault(words(row["name"]), []).append(row)
        # Longer registry names that contain a shorter one ("Trading House Optima" contains "Optima").
        self.longer = {}
        cores = list(self.by_core)
        for core in cores:
            for other in cores:
                if other != core and contains(other, core):
                    self.longer.setdefault(core, []).append(other)


_DEFAULT = None


def default_registry():
    global _DEFAULT
    if _DEFAULT is None:
        with REGISTRY.open(newline="", encoding="utf-8-sig") as source:
            _DEFAULT = Registry(csv.DictReader(source))
    return _DEFAULT


def active(borrower, day):
    return (borrower.get("active_from") or "") <= day and not (borrower.get("active_to") and day > borrower["active_to"])


def evidence(borrower, raw, content, outlet, anonymous):
    """Identity evidence the source gives for one registry borrower."""
    tax_id = str(borrower.get("tax_id", "")).strip()
    own = set(core_name(borrower).split())
    places = [words(borrower.get(f, "")) for f in ("city", "region")]
    industry_text = " ".join(w for w in content.split() if w not in own)
    terms = INDUSTRY_WORDS.get(borrower.get("industry", ""), ())
    return {
        "tax_id": bool(tax_id and re.search(rf"(?<!\d){re.escape(tax_id)}(?!\d)", raw)),
        "place": any(contains(content, p) for p in places),
        # A regional outlet's own title names the region it covers; an anonymous channel's does not.
        "outlet": not anonymous and any(contains(outlet, p) for p in places),
        "industry": any(contains(industry_text, t) or contains(outlet, t) for t in terms),
        "legal": contains(content, words(borrower.get("name", ""))) and len(words(borrower.get("name", "")).split()) >= 2,
    }


def resolve(mention, borrower, raw, content, registry, day):
    """Return (state, evidence, detail). State is verified, unverified, namesake or ambiguous."""
    outlet = words(mention.get("source_name", ""))
    anonymous = mention.get("source_type") in ANONYMOUS
    core = core_name(borrower)
    named = bool(core) and contains(content, core)
    short = bool(core) and contains(content, short_name(core))
    me = borrower.get("borrower_id")
    if named:
        pool = registry.by_core.get(core, [borrower])
    elif short:
        pool = registry.by_short.get(short_name(core), [borrower])
    else:
        pool = [borrower]
    # A longer registry name in the text ("Trading House Optima") points to that borrower, not "Optima".
    longer = [name for name in registry.longer.get(core, ()) if contains(content, name)]
    if longer and not evidence(borrower, raw, content, "", anonymous)["tax_id"]:
        other = registry.by_core[longer[0]][0]
        return "namesake", evidence(borrower, raw, content, "", anonymous), other["borrower_id"]
    pool = [b for b in pool if active(b, day) and b.get("borrower_id") != me]
    pool = [borrower, *pool]
    found = {b["borrower_id"]: evidence(b, raw, content, outlet, anonymous) for b in pool}
    remaining = pool
    if len(pool) > 1:
        # Namesakes: a tax ID, then the exact legal name, then a site, then an industry must
        # single one out. The system does not choose between namesakes on a similarity score.
        narrowed_by = ""
        for test in ("tax_id", "legal", "place", "outlet", "industry"):
            narrowed = [b for b in remaining if found[b["borrower_id"]][test]]
            if narrowed:
                if len(narrowed) < len(remaining):
                    narrowed_by = test
                remaining = narrowed
            if len(remaining) == 1:
                break
        if len(remaining) > 1:
            scope = " in this industry" if narrowed_by == "industry" else ""
            return "ambiguous", found[borrower["borrower_id"]], f"{len(remaining)} registry borrowers{scope} share this name"
        if remaining[0].get("borrower_id") != me:
            return "namesake", found[borrower["borrower_id"]], remaining[0]["borrower_id"]
    proof = found[borrower["borrower_id"]]
    unique_legal = proof["legal"] and len(registry.by_legal.get(words(borrower["name"]), [])) <= 1
    if proof["tax_id"]:
        return "verified", proof, "Tax ID matched the registry."
    if not (named or short):
        return "unverified", proof, "The source does not name this borrower."
    if unique_legal and not anonymous:
        return "verified", proof, "The exact registered legal name appears in the source; no namesake in the registry."
    if proof["place"]:
        return "verified", proof, "Name and registered location match."
    if not named:
        return "unverified", proof, "Only the short name matches; the source gives no tax ID or registered location."
    if proof["outlet"]:
        return "verified", proof, "Name matches and the publishing outlet covers the registered region."
    if proof["industry"] and not anonymous:
        detail = ("Name and registered industry match; the industry separates the registry namesakes."
                  if len(pool) > 1 else "Name and registered industry match; no namesake in the registry.")
        return "verified", proof, detail
    try:
        similarity = float(mention.get("match_confidence") or 0)
    except ValueError:
        similarity = 0
    if (len(core.split()) >= 2 and contains(content, core) and similarity >= .96
            and mention.get("source_type") in {"regional_news", "news_aggregator"}):
        return "verified", proof, ("The named news source gives the complete multi-word name; "
                                   "confirm the identity before action.")
    return "unverified", proof, "The source does not establish the borrower's identity."


def parties(pattern, raw):
    """Core names in a party field of a court filing, compared exactly, never as substrings."""
    match = pattern.search(raw)
    if not match:
        return set()
    return {core_name({"name": p}) for p in re.split(r",|\band\b", match[1])} - {""}


def foreign_tin(raw, tax_id):
    """A labelled tax ID of another entity on the defendant side (a claimant's own tax ID does not count)."""
    for match in OTHER_TIN.finditer(raw):
        if match[1] == tax_id:
            continue
        labels = PARTY_LABEL.findall(raw[:match.end()])
        if labels and labels[-1] in ("claimant", "plaintiff", "applicant", "creditor"):
            continue
        return True
    return False


def assess(mention, borrower, registry=None, event_hint=None):
    """Route one candidate. String similarity is never sufficient proof of identity.

    `event_hint` is a checked addition from the local model: it is used only when the rules
    found no event, and only after model_layer verified its quote against the source text.
    Identity and materiality are still decided by the rules below.
    """
    registry = registry or default_registry()
    raw = html.unescape(f"{mention.get('headline', '')}. {mention.get('snippet', '')}").lower()
    content = words(raw)
    event = next((kind for kind, pattern in EVENTS if re.search(pattern, raw)), "unknown")
    if event == "unknown" and mention.get("source_type") == "court_registry":
        event = "court_claim"
    if event == "unknown" and event_hint in EVENT_LABELS and event_hint != "unknown":
        event = event_hint
    borrower_id = str(borrower.get("borrower_id") or mention.get("matched_borrower_id", ""))
    day = str(mention.get("timestamp", ""))[:10]
    ref = FILING_REF.search(raw) if event in ("court_claim", "bankruptcy", "asset_arrest") else None
    title = words(html.unescape(mention.get("headline", "")))
    seed = "docket/" + (ref[1] or ref[0]).lower() if ref else (
        "headline/" + signature(title) if title else "mention/" + mention["mention_id"]
    )
    event_key = f"{borrower_id}/{event}/{seed}"
    identity = "The source does not establish the borrower's identity."

    def result(route, reason, repeat=False):
        return dict(route=route, borrower_id=borrower_id, event_type=event, reason=reason,
                    event_key=event_key, identity=identity, version=MODEL_VERSION, repeat_rule=repeat)

    if not borrower or not active(borrower, day):
        return result("dismiss", "The registry has no active facility for this borrower on the publication date.")
    if event == "unknown":
        return result("dismiss", "No monitored risk signal was recognised. The source remains in the intake register.")
    state, proof, detail = resolve(mention, borrower, raw, content, registry, day)
    if state == "ambiguous":
        identity = f"{detail}; the source gives no tax ID, site or industry that singles one out."
        return result("dismiss", "Several registry borrowers share this name. The system does not guess: "
                                 "the source stays in the searchable archive until a tax ID or site identifies one.")
    if state == "namesake":
        identity = f"The source's details match registry borrower {detail}, a namesake."
        return result("dismiss", f"The source refers to namesake {detail}, not this borrower.")
    identity = detail
    if not proof["tax_id"] and foreign_tin(raw, str(borrower.get("tax_id", "")).strip()):
        return result("dismiss", "The published tax ID belongs to another entity.")
    name = core_name(borrower)
    if event == "court_claim":
        if re.search(r"hearings? (scheduled|postponed|adjourned)|(?:postponed|adjourned) hearing", raw):
            return result("dismiss", "Procedural follow-up with no substantive change identified.")
        claimants, defendants = parties(CLAIMANT, raw), parties(DEFENDANT, raw)
        if name in claimants and name not in defendants:
            return result("dismiss", "The borrower is listed as the claimant.")
        if defendants and not proof["tax_id"] and name and name not in defendants:
            return result("dismiss", "The defendant is a different entity.")
    if state != "verified":
        return result("review", "A risk signal was found, but the name alone cannot identify the borrower. Verify the source.")
    if event in OPEN_TYPES:
        if direct_effect(event, raw):
            return result("alert", f"{EVENT_LABELS[event]}: the source states a direct effect on operations or solvency "
                                   "(interim general test until the committee approves a definition).")
        return result("review", "The committee has not approved a materiality rule for this event type.")
    if event == "court_claim":
        amount = source_amount(raw)
        exposure = float(borrower.get("exposure_usd") or 0)
        if re.search(r"\bbank\b|tax (authority|service)", raw):
            return result("alert", "A bank or tax authority is named in the court claim. Check the parties and record the assessment.")
        if exposure and amount is not None and amount / exposure >= .05:
            return result("alert", f"The reported claim equals {100*amount/exposure:.1f}% of the registered exposure.")
        return result("review", "Check the amount, the defendant and previous claims before deciding materiality.", repeat=True)
    if event == "management_change" and re.search(r"planned succession|planned retirement|as planned|routine appointment", raw):
        return result("dismiss", "The source describes a planned management transition.")
    if event == "contract_loss":
        shares = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*(?:%|percent|per cent)", raw)]
        # A stated share decides; without one, a stated disruption or the loss of the main customer does.
        disruption = re.search(r"deliveries (stopped|halted)|looking for new buyers|shorter working week"
                               r"|short(?:ened)? working week|built (?:largely |mainly )?to serve", raw)
        main_customer = re.search(r"(?:largest|biggest|main) customer|stop(?:s|ped)? buying", raw)
        if (shares and max(shares) < 33 and not disruption) or (not shares and not (disruption or main_customer)):
            return result("review", "Confirm the customer's share of sales and the impact on the facility.")
    if event == "delayed_wages" and re.search(
        r"inspector|prosecutor|stop.{0,12}work|work stoppage|strike|walkout|refus\w* to (?:go out|work|drive)|"
        r"\b\d{2,}\s+(?:employees|workers|staff)\b|"
        r"(?:[4-9]|[1-9]\d+|four|five|six|seven|eight) weeks?|(?:a|one|two|three|\d+) months?", raw
    ):
        return result("alert", "Wage arrears meet a committee severity trigger. Check the duration and affected staff.")
    if event == "management_change" and re.search(
            r"abrupt|without explanation|no explanation|unexplained|investigat|detained|arrested|shareholder conflict"
            r"|resign.{0,32}(same day|together)", raw):
        return result("alert", "A senior management change is linked to an elevated-risk circumstance.")
    if event == "owner_change" and (re.search(r"controlling (stake|interest)|enforcement of a pledge|newly registered buyer"
                                              r"|little-known|no track record|registered (?:earlier )?this year", raw)
                                    or any(float(p) >= 50 for p in re.findall(r"(\d+(?:\.\d+)?)\s*%", raw))):
        return result("alert", "The source describes a change of controlling interest.")
    if event in ("owner_change", "management_change", "delayed_wages"):
        return result("review", "The borrower was identified. An analyst must assess severity and supporting evidence.")
    return result("alert", f"{EVENT_LABELS[event]} detected for an identified borrower. Analyst assessment required.")


def same_event_window(event_key, first_ts, new_ts):
    if "/docket/" in event_key:
        return True
    return abs((datetime.fromisoformat(first_ts) - datetime.fromisoformat(new_ts)).total_seconds()) <= 7 * 86400
