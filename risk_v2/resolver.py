"""Conservative, deterministic registry retrieval. Identity does not establish event role."""
import csv
import re
import unicodedata
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from types import MappingProxyType

from .contracts import Candidate, EntityMention, Span, canonical, digest, normalize

RESOLVER_VERSION = "entity-resolver/2.1.0"
CONFIG = {"max_mentions": 250, "geography": "adjacent-city-only", "fuzzy": False,
          "tax_id_lengths": [10, 12], "mode": "raw", "eligibility_date_timezone": "UTC",
          "tax_id_apposition": "includes-closing-name-quote"}
LEGAL_FORMS = {"llc", "ltd", "jsc", "pjsc", "inc", "corp", "ооо", "оао", "пао", "зао", "ао"}
TAX = re.compile(r"(?<!\w)(?:tax\s*id|taxpayer\s*id|tin|inn|инн)\s*[:#№]?\s*(\d{1,32})(?!\w)", re.I)


def tokens(text):
    """Normalize token values without changing offsets, including combining accents."""
    start = None
    for i, char in enumerate(text + " "):
        keep = char.isalnum() or (start is not None and unicodedata.category(char).startswith("M"))
        if keep and start is None:
            start = i
        elif not keep and start is not None:
            yield normalize(text[start:i]), start, i
            start = None


def terms(text):
    return tuple(value for value, _, _ in tokens(text))


class Registry:
    def __init__(self, rows):
        records = {}
        for original in rows:
            row = {k: v.strip() if isinstance(v, str) else v for k, v in original.items()}
            identifier = row.get("borrower_id")
            if not isinstance(identifier, str) or not identifier or not row.get("name"):
                raise ValueError("Registry rows require borrower_id and name.")
            if identifier in records:
                raise ValueError(f"Duplicate borrower_id: {identifier}")
            for field in ("name", "tax_id", "city", "region", "active_from", "active_to", "exposure_usd"):
                row.setdefault(field, "")
                if not isinstance(row[field], str):
                    raise ValueError(f"Registry {field} must be a string.")
            for field in ("active_from", "active_to"):
                if row[field]:
                    date.fromisoformat(row[field])
            if row["active_from"] and row["active_to"] and row["active_from"] > row["active_to"]:
                raise ValueError("Registry active_from must not be after active_to.")
            if row["exposure_usd"]:
                try:
                    amount = Decimal(row["exposure_usd"])
                    if not amount.is_finite() or amount <= 0:
                        raise InvalidOperation
                except InvalidOperation:
                    raise ValueError("Exposure must be a positive finite decimal or empty.") from None
            aliases = row.get("aliases", ())
            if not isinstance(aliases, (tuple, list)) or any(not isinstance(a, str) or not a.strip() for a in aliases):
                raise ValueError("Approved aliases must be a list of nonempty strings.")
            row["aliases"] = tuple(aliases)
            records[identifier] = MappingProxyType(row)
        if not records:
            raise ValueError("Registry must contain at least one borrower.")
        self.records = MappingProxyType(records)
        self.snapshot = canonical([dict(records[k]) for k in sorted(records)])
        self.snapshot_hash = digest([dict(records[k]) for k in sorted(records)])
        self.tax_ids = defaultdict(set)
        self.names = defaultdict(dict)
        self.first_tokens = defaultdict(set)
        for identifier, row in records.items():
            if row["tax_id"]:
                if not re.fullmatch(r"[0-9]{10}|[0-9]{12}", row["tax_id"]):
                    raise ValueError("Registry tax IDs must contain 10 or 12 ASCII digits.")
                self.tax_ids[row["tax_id"]].add(identifier)
            variants = [(terms(row["name"]), "legal_name")]
            base = list(terms(row["name"]))
            while base and base[-1] in LEGAL_FORMS:
                base.pop()
            while base and base[0] in LEGAL_FORMS:
                base.pop(0)
            variants += [(tuple(base), "normalized_name")]
            variants += [(terms(alias), "approved_alias") for alias in row["aliases"]]
            for phrase, kind in variants:
                if phrase:
                    self.names[phrase].setdefault(identifier, kind)
                    self.first_tokens[phrase[0]].add(phrase)

    @classmethod
    def from_csv(cls, path):
        with open(path, newline="", encoding="utf-8-sig") as source:
            return cls(csv.DictReader(source))

    def _name_matches(self, text):
        parts = list(tokens(text))
        values = [p[0] for p in parts]
        matches = []
        i = 0
        while i < len(parts):
            phrases = [phrase for phrase in self.first_tokens.get(values[i], ())
                       if tuple(values[i:i + len(phrase)]) == phrase]
            if not phrases:
                i += 1
                continue
            phrase = max(phrases, key=lambda p: (len(p), p))
            matches.append((parts[i][1], parts[i + len(phrase) - 1][2], self.names[phrase]))
            i += len(phrase)
        return matches

    def resolve(self, article):
        mentions = []
        day = article.published_at_utc[:10]
        for field in ("headline", "body"):
            text = getattr(article, field)
            taxes = list(TAX.finditer(text))
            attached = set()
            names = self._name_matches(text)
            anchors = []
            for start, end, matches in names:
                linked = []
                # Only immediate apposition supports attaching an ID to a named entity.
                # An ID elsewhere in the sentence must not verify or veto this name.
                cursor = end
                for n, tax in enumerate(taxes):
                    gap = text[cursor:tax.start()]
                    if tax.start() >= cursor and len(gap) <= 16 and re.fullmatch(r'[»”"]?[\s,(\[:]*', gap):
                        linked.append(tax)
                        attached.add(n)
                        cursor = tax.end()
                anchors.append((start, end, matches, linked))
            for n, tax in enumerate(taxes):
                if n not in attached:
                    anchors.append((tax.start(), tax.end(), {}, [tax]))
            for start, end, names_by_id, linked in sorted(anchors, key=lambda a: (a[0], a[1])):
                span = Span(field, start, end, text[start:end])
                ids = {tax[1] for tax in linked}
                tax_candidates = set().union(*(self.tax_ids.get(value, set()) for value in ids)) if ids else set()
                candidate_ids = set(names_by_id) | tax_candidates
                conflicts = bool(ids and names_by_id and
                                 (len(ids) != 1 or not tax_candidates.intersection(names_by_id)))
                unknown_tax = bool(ids and any(value not in self.tax_ids for value in ids))
                if len(ids) > 1:
                    conflicts = True
                candidates = []
                for identifier in sorted(candidate_ids):
                    row = self.records[identifier]
                    matched = []
                    evidence = []
                    problems = []
                    if identifier in names_by_id:
                        matched.append(names_by_id[identifier])
                        evidence.append(span)
                    if row["tax_id"] and row["tax_id"] in ids:
                        matched.append("tax_id")
                        evidence.extend(Span(field, tax.start(1), tax.end(1), tax[1])
                                        for tax in linked if tax[1] == row["tax_id"])
                    elif ids and identifier in names_by_id:
                        problems.append("Attached tax ID does not match this registry record.")
                    if conflicts and identifier in tax_candidates and identifier not in names_by_id:
                        problems.append("Attached organization name identifies a different registry candidate.")
                    # Restrict geography to an immediate 'in/from/of City' or '(City)' apposition.
                    tail = text[end:]
                    city = terms(row["city"])
                    location = re.match(r"\s+(?:in|from|of)\s+|\s*\(\s*", tail, re.I)
                    if identifier in names_by_id and city and location:
                        offset = end + location.end()
                        suffix = list(tokens(text[offset:]))
                        if tuple(p[0] for p in suffix[:len(city)]) == city:
                            stop = offset + suffix[len(city) - 1][2]
                            matched.append("city")
                            evidence.append(Span(field, offset, stop, text[offset:stop]))
                    active = (not row["active_from"] or day >= row["active_from"]) and (
                        not row["active_to"] or day <= row["active_to"])
                    score = 100.0 if "tax_id" in matched else (70.0 if "legal_name" in matched else 50.0)
                    score += 10.0 if "city" in matched else 0.0
                    candidates.append(Candidate(identifier, score, tuple(matched), tuple(problems), tuple(evidence), active))
                candidates.sort(key=lambda c: (-c.rank_score, c.borrower_id))
                eligible = [c for c in candidates if not c.conflicts]
                tax_verified = [c for c in eligible if "tax_id" in c.matched_fields]
                city_supported = [c for c in eligible if "city" in c.matched_fields]
                selected = None
                if conflicts:
                    status = "conflicting"
                elif len(tax_verified) == 1:
                    status, selected = "verified", tax_verified[0].borrower_id
                elif len(tax_verified) > 1:
                    status = "ambiguous"
                elif unknown_tax:
                    status = "unmatched"
                elif len(city_supported) == 1:
                    status, selected = "verified", city_supported[0].borrower_id
                elif len(candidates) > 1:
                    status = "ambiguous"
                elif candidates:
                    status = "probable"
                else:
                    status = "unmatched"
                warnings = ("Identity only: event role and materiality have not been assessed.",)
                if unknown_tax:
                    warnings += ("An explicit tax ID is absent from the registry snapshot.",)
                mentions.append(EntityMention(f"p{len(mentions) + 1}", span, status, selected,
                                              tuple(candidates), warnings))
                if len(mentions) > CONFIG["max_mentions"]:
                    raise ValueError("Too many entity mentions; split the article for bounded processing.")
        return tuple(mentions)
