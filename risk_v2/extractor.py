"""Bounded English event rules with local evidence and conservative attribution.

This extracts source assertions, not facts. Unrecognized grammar leaves the
affected participant unresolved; the presence of a tax ID alone never supplies a role.
"""
import re
from datetime import date
from decimal import Decimal

from .contracts import EventObservation, Span

EXTRACTOR_VERSION = "event-extractor/2.1.0"
EXTRACTOR_CONFIG = {"language": "en", "max_observations": 250,
                    "attribution": "explicit-local-grammar", "materiality": "not_assessed"}

DEFENDANT_PREDICATE = (r"(?:was|were|has been|have been)\s+served\s+with\s+(?:a |the )?(?:lawsuit|civil complaint)"
                       r"|(?:faces|faced)\s+(?:a |the )?(?:lawsuit|civil complaint)")
RULES = (
    ("court_claim", re.compile(
        r"\b(?:" + DEFENDANT_PREDICATE + r")\b|"
        r"\b(?:sue|sues|sued|suing)\b|\b(?:file[ds]?|filing|withdrew|withdraws?|dismissed|increased|amended)\s+"
        r"(?:a |the |its )?(?:court )?(?:claim|lawsuit)\b|\b(?:claim|lawsuit)\s+against\b|"
        r"\b(?:claim|lawsuit)\s+(?:(?:was|is)\s+)?(?:filed|dismissed|withdrawn)\b|\bcourt claim\b|\blawsuit\b", re.I)),
    ("bankruptcy", re.compile(r"\bbankrupt(?:cy)?\b|\binsolven(?:t|cy)\b", re.I)),
    ("asset_arrest", re.compile(
        r"\b(?:froze|freeze|seized)\b(?=.{0,100}\b(?:assets|accounts|property)\b)|"
        r"\b(?:assets|accounts|property)\s+(?:(?:were|are|remain)\s+)?(?:frozen|seized|blocked)\b|"
        r"\b(?:asset|account) (?:freeze|arrest)\b", re.I)),
    ("delayed_wages", re.compile(
        r"\b(?:paid|settled)\s+(?:all )?(?:overdue wages|wage arrears)\b|"
        r"\b(?:wage|salary|pay) arrears\b|\b(?:unpaid|delayed) (?:wages|salaries)\b|"
        r"\b(?:\d+|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
        r"(?:days?|weeks?|months?)\s+without (?:pay|wages)\b", re.I)),
    ("contract_loss", re.compile(
        r"\b(?:lost|loses|lose|terminated|cancelled|canceled)\s+(?:a |the |its )?contract\b|"
        r"\bcontract\s+(?:(?:was|is|has been)\s+)?(?:terminated|cancelled|canceled|lost)\b|"
        r"\b(?:will not|won't|did not) renew\s+(?:a |the |its )?contract\b|\bnon[- ]renewal\b", re.I)),
    ("publication_notice", re.compile(r"\bretract(?:s|ed|ing)?\s+(?:the |its |our |an? |earlier )*(?:article|report|story)\b", re.I)),
)
SPLIT = re.compile(r"[;\n]+|[.!?](?=\s|$)|\b(?:but|however|whereas)\b", re.I)
DOCKET = re.compile(r"\b(?:case|docket)\s+(?:(?:no\.?|number)\s*)?[:#]?\s*([A-Z0-9][A-Z0-9-]{1,30}/\d{2,4})\b", re.I)
# Deliberately explicit metadata. A generic 'court' is not a globally unique authority.
AUTHORITY = re.compile(r"\b(?:court|authority)\s*:\s*([^;\n.!?]{2,100})", re.I)
MONEY = re.compile(r"(?<![\w.,])(?:(USD|EUR|GBP|RUB|[$€£])\s*"
                   r"(\d{1,18}(?:,\d{3})*(?:\.\d{1,6})?)\s*(million|thousand|[mk]\b)?|"
                   r"(\d{1,18}(?:,\d{3})*(?:\.\d{1,6})?)\s*(million|thousand|[mk]\b)?\s*(USD|EUR|GBP|RUB))"
                   r"(?!\w|[.,]\d)", re.I)
DURATION = re.compile(r"\b(\d{1,4}|one|two|three|four|five|six|seven|eight|nine|ten)\s+(days?|weeks?|months?)\b", re.I)
WORD_NUMBERS = dict(zip("one two three four five six seven eight nine ten".split(), range(1, 11)))
BRIDGE = re.compile(r"\s*(?:(?:has|had|have|is|was|were|been|being|did|does|do|not|never|may|might|could|will|"
                    r"allegedly|reportedly|denied|denies|confirmed|confirms|reported|reports|entered|declared|"
                    r"declares|file|filed|files|filing|for|to|be|a|an|the|its|experiencing|faces|faced|"
                    r"workers|staff|employees|gone|suffered|announced|says|said|that|rumours|rumors|of|"
                    r"withdrew|withdraws|withdrawn|dismissed|previously|settled|paid|all|plans|intends|considering)\s+)*$", re.I)


def clauses(text):
    start = 0
    for boundary in SPLIT.finditer(text):
        if text[start:boundary.start()].strip():
            yield start, boundary.start()
        start = boundary.end()
    if text[start:].strip():
        yield start, len(text)


def event_bounds(text, matches, index, start, end):
    """Keep attributes and modifiers out of neighboring event predicates."""
    a, b, _ = matches[index]
    lower, upper = start, end
    if index:
        previous_end = matches[index - 1][1]
        separators = list(re.finditer(r"\b(?:and|then|while)\b", text[previous_end:a], re.I))
        if separators:
            lower = previous_end + separators[-1].end()
        elif matches[index - 1][2] == "publication_notice":
            lower = previous_end
        else:
            lower = a  # No reliable boundary: exclude the earlier predicate's attributes.
    if index + 1 < len(matches):
        next_start = matches[index + 1][0]
        separators = list(re.finditer(r"\b(?:and|then|while)\b", text[b:next_start], re.I))
        upper = b + separators[-1].start() if separators else b
    return lower, upper


def footprint(entity, text):
    end = max([entity.span.end] + [s.end for c in entity.candidates for s in c.evidence_spans
                                  if s.field == entity.span.field])
    while end < len(text) and text[end] in ") ]":
        end += 1
    return entity.span.start, end


def local_parties(text, field, start, end, trigger_start, trigger_end, entities, kind):
    local = [(e, *footprint(e, text)) for e in entities
             if e.span.field == field and start <= e.span.start < end]
    left = [(e, a, b) for e, a, b in local if b <= trigger_start]
    right = [(e, a, b) for e, a, b in local if a >= trigger_end]
    before = max(left, key=lambda x: x[2], default=None)
    after = min(right, key=lambda x: x[1], default=None)
    preceding = text[before[2]:trigger_start] if before else ""
    following = text[trigger_end:after[1]] if after else ""
    subject = before[0] if before and BRIDGE.fullmatch(preceding) else None
    affected, counterparty, role = None, None, "unknown"
    trigger = text[trigger_start:trigger_end].casefold()
    if kind == "court_claim":
        if re.fullmatch(DEFENDANT_PREDICATE, trigger):
            affected = subject
        elif trigger in {"sue", "sues", "sued", "suing"}:
            passive = bool(re.search(r"\b(?:was|were|been|being|is)\b", preceding))
            if passive:
                affected = subject
                if after and re.fullmatch(r"\s+by\s+(?:the\s+)?", following, re.I):
                    counterparty = after[0]
            else:
                counterparty = subject
                if after and re.fullmatch(r"\s*(?:the defendant\s*[:,-]?\s*)?", following, re.I):
                    affected = after[0]
        elif "against" in trigger or (after and re.fullmatch(r"\s+against\s+", following, re.I)):
            counterparty = subject
            if after and re.fullmatch(r"\s*(?:against\s+)?", following, re.I):
                affected = after[0]
        if affected:
            role = "defendant"
    elif kind == "asset_arrest":
        if before and re.fullmatch(r"\s*['’]s\s*", preceding):
            affected = before[0]
        elif after and not following.strip() and re.match(r"\s*['’]s\s+(?:assets|accounts|property)\b", text[after[2]:end], re.I):
            affected = after[0]
        elif after and re.fullmatch(r"\s+on\s+", following, re.I):
            affected = after[0]
        if affected:
            role = "asset_owner"
    elif kind != "publication_notice":
        affected = subject
        if kind == "bankruptcy":
            if before and re.fullmatch(r"\s*['’]s\s*", preceding):
                affected = before[0]
            elif after and re.fullmatch(r"\s+(?:petition|filing)\s+against\s+", following, re.I):
                affected = after[0]
        role = {"bankruptcy": "debtor", "delayed_wages": "employer", "contract_loss": "contract_party"}[kind] if affected else "unknown"
    return affected, counterparty, role


def assertion_for(prefix, trigger, suffix, kind):
    context = prefix[-120:] + trigger + suffix[:100]
    if re.search(r"\bretract(?:s|ed|ing)?\b", context, re.I) or kind == "publication_notice":
        return "retracted"
    if re.search(r"\b(?:not|never)\s+den(?:y|ied|ies)\b|\bno evidence\b|\bnot\s+(?:been\s+)?denied\b", context, re.I):
        return "uncertain"
    if re.search(r"\bden(?:y|ies|ied|ial)\b", prefix[-100:], re.I):
        return "negated"
    auxiliaries = r"\s+(?:(?:petition|filing|claim|report|allegation)\s+)?(?:(?:has|was|is|had|were|been)\s+)*"
    if re.match(auxiliaries + r"denied\b", suffix, re.I):
        return "negated"
    # 'Will not renew' is an asserted non-renewal, not a negated contract loss.
    nonrenewal = kind == "contract_loss" and re.match(r"(?:will not|won't|did not) renew", trigger, re.I)
    if not nonrenewal and (re.search(r"\b(?:not|never|no)\b[^.!?;]{0,40}$", prefix, re.I)
                          or re.match(auxiliaries + r"(?:not|never)\b", suffix, re.I)):
        return "negated"
    if re.search(r"\b(?:may|might|could|possible|possibly|uncertain|whether|plans|intends|considering|will)\b", context, re.I) and not nonrenewal:
        return "uncertain"
    if re.search(r"\b(?:allegedly|alleged|reportedly|rumou?rs?|unconfirmed)\b", context, re.I):
        return "alleged"
    return "asserted"


def attributes_for(field, text, start, end, kind, excluded=()):
    raw = text[start:end]
    attributes = {"amount": None, "currency": None, "currency_symbol": None,
                  "percentage": None, "duration_value": None, "duration_unit": None,
                  "docket": None, "authority": None}
    spans, reasons = [], []

    def evidence(match):
        return Span(field, start + match.start(), start + match.end(), match[0])

    def usable(match):
        return not any(start + match.start() < b and start + match.end() > a for a, b in excluded)

    if kind == "court_claim":
        amounts = [m for m in MONEY.finditer(raw) if usable(m)]
        if len(amounts) == 1:
            match = amounts[0]
            currency, number, unit = (match[1], match[2], match[3]) if match[1] else (match[6], match[4], match[5])
            factor = {"million": 1_000_000, "m": 1_000_000, "thousand": 1000, "k": 1000}.get((unit or "").lower(), 1)
            if len(number.replace(",", "").replace(".", "")) <= 24:
                attributes["amount"] = format(Decimal(number.replace(",", "")) * factor, "f")
            else:
                reasons.append("Amount exceeds supported precision; review the original source.")
            if currency == "$":
                attributes["currency_symbol"] = "$"
                reasons.append("Dollar symbol does not establish a currency code.")
            else:
                attributes["currency"] = {"€": "EUR", "£": "GBP"}.get(currency, currency.upper())
            spans.append(evidence(match))
        elif len(amounts) > 1:
            reasons.append("Multiple amounts in the event clause; amount attribution requires review.")
    if kind == "contract_loss":
        percentages = [m for m in re.finditer(r"(?<![\w.,])(\d{1,3}(?:\.\d+)?)\s*(?:%|percent\b|per cent\b)", raw, re.I) if usable(m)]
        if len(percentages) == 1 and Decimal(percentages[0][1]) <= 100:
            attributes["percentage"] = percentages[0][1]
            spans.append(evidence(percentages[0]))
        elif percentages:
            reasons.append("Ambiguous or invalid percentage; denominator and ownership require review.")
    if kind == "delayed_wages":
        durations = [m for m in DURATION.finditer(raw) if usable(m)]
        if len(durations) == 1:
            value = durations[0][1].lower()
            attributes["duration_value"] = int(value) if value.isdigit() else WORD_NUMBERS[value]
            attributes["duration_unit"] = durations[0][2].lower().rstrip("s")
            spans.append(evidence(durations[0]))
        elif durations:
            reasons.append("Multiple durations in the event clause; duration attribution requires review.")
    refs = [m for m in DOCKET.finditer(raw) if usable(m)]
    if len(refs) == 1:
        attributes["docket"] = refs[0][1].upper()
        spans.append(evidence(refs[0]))
    elif refs:
        reasons.append("Multiple dockets in the clause; event identity requires review.")
    # The authority often occupies its own metadata clause. It is filled only at publication level below.
    dates = [m for m in re.finditer(r"\b\d{4}-\d{2}-\d{2}\b", raw) if usable(m)]
    event_date = None
    if len(dates) == 1 and re.search(r"\bon\s*$", raw[:dates[0].start()], re.I):
        try:
            event_date = date.fromisoformat(dates[0][0]).isoformat()
            spans.append(evidence(dates[0]))
        except ValueError:
            reasons.append("Invalid event date.")
    elif dates:
        reasons.append("Event date is not unambiguously attached to this observation.")
    return attributes, event_date, spans, reasons


def extract_events(article, entities):
    observations = []
    # Metadata is explicit, and never borrowed across headline/body or multiple dockets.
    for field in ("headline", "body"):
        text = getattr(article, field)
        authorities = list(AUTHORITY.finditer(text))
        references = {match[1].upper() for match in DOCKET.finditer(text)}
        excluded = [footprint(e, text) for e in entities if e.span.field == field]
        excluded += [(m.start(), m.end()) for m in authorities]
        masked = list(text)
        for a, b in excluded:
            masked[a:b] = " " * (b - a)
        semantic_text = "".join(masked)
        for start, end in clauses(semantic_text):
            raw = text[start:end]
            matches = sorted((start + m.start(), start + m.end(), kind)
                             for kind, pattern in RULES for m in pattern.finditer(raw)
                             if not any(start + m.start() < b and start + m.end() > a for a, b in excluded))
            seen = set()
            for index, (a, b, kind) in enumerate(matches):
                # Repeated synonyms in one clause describe one candidate observation.
                # Distinct clauses, parties and event types remain separate.
                affected, counterparty, role = local_parties(text, field, start, end, a, b, entities, kind)
                key = (kind, affected.participant_id if affected else None)
                if key in seen:
                    continue
                seen.add(key)
                lower, upper = event_bounds(semantic_text, matches, index, start, end)
                prefix, trigger, suffix = semantic_text[lower:a], text[a:b], semantic_text[b:upper]
                assertion = assertion_for(prefix, trigger, suffix, kind)
                # A retracted report's subordinate claim stays retracted. A separate
                # later sentence remains a separate observation, with no global negation.
                notices = [(x, y) for x, y, category in matches if category == "publication_notice" and y <= a]
                if any(re.match(r"\s+(?:that|claiming|alleging)\b", text[y:a], re.I) for _, y in notices):
                    assertion = "retracted"
                context = semantic_text[lower:upper]
                status = "reported"
                claim = {"court_claim": "court.claim_filing", "bankruptcy": "bankruptcy.insolvency",
                         "asset_arrest": "assets.freeze", "delayed_wages": "wages.nonpayment",
                         "contract_loss": "contract.termination", "publication_notice": "source.retraction"}[kind]
                if kind == "bankruptcy" and re.search(r"\b(?:file|filed|files|filing|petition)\b", context, re.I):
                    claim, status = "bankruptcy.filing", "filed"
                    if re.search(r"\b(?:withdrew|withdrawn|withdraws)\b", context, re.I):
                        status = "withdrawn"
                    elif re.search(r"\bdismissed\b", context, re.I):
                        status = "dismissed"
                elif kind == "court_claim":
                    status = "filed"
                    for label, pattern in (("dismissed", r"\bdismiss(?:ed|al)\b"), ("withdrawn", r"\b(?:withdrew|withdrawn|withdraws)\b"),
                                           ("amended", r"\b(?:increased|amended)\b")):
                        if re.search(pattern, context, re.I):
                            status = label
                            break
                elif kind == "asset_arrest" and re.search(r"\b(?:lifted|released)\b", context, re.I):
                    status = "lifted"
                elif kind == "delayed_wages" and re.search(r"\b(?:paid|settled)\b", context, re.I):
                    status = "paid"
                if kind in {"court_claim", "bankruptcy"} and re.search(r"\b(?:plans|intends|considering|will|may|might|could)\b", context, re.I):
                    status = "proposed"
                    if re.search(r"\b(?:plans|intends|considering)\b", context, re.I):
                        claim = "court.claim_intent" if kind == "court_claim" else "bankruptcy.filing_intent"
                temporal = "historical" if re.search(r"\b(?:previously|last year|historical)\b", context, re.I) else "unspecified"
                attributes, event_date, attribute_spans, reasons = attributes_for(field, text, lower, upper, kind, excluded)
                if attributes["docket"] and len(references) == 1 and len(authorities) == 1:
                    attributes["authority"] = " ".join(authorities[0][1].casefold().split())
                    attribute_spans.append(Span(field, authorities[0].start(), authorities[0].end(), authorities[0][0]))
                reasons.insert(0, "Materiality policy and human credit action have not been assessed.")
                if not affected:
                    reasons.append("Affected participant or role could not be established from supported local grammar.")
                elif not affected.selected_borrower_id:
                    reasons.append("Affected participant identity is unresolved.")
                if assertion != "asserted":
                    reasons.append("The source assertion requires review; it is not an established event fact.")
                observations.append(EventObservation(
                    f"e{len(observations) + 1}", kind, claim,
                    affected.participant_id if affected else None,
                    affected.selected_borrower_id if affected else None, role,
                    counterparty.participant_id if counterparty else None,
                    counterparty.selected_borrower_id if counterparty else None,
                    assertion, status, temporal, event_date, attributes,
                    (Span(field, start, end, text[start:end]), Span(field, a, b, text[a:b]), *attribute_spans), tuple(reasons)))
                if len(observations) > EXTRACTOR_CONFIG["max_observations"]:
                    raise ValueError("Too many event observations; split the article for bounded processing.")
    return tuple(observations)
