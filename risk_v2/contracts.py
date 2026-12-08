"""Validated input and evidence contracts. Offsets refer to original field text."""
import hashlib
import json
import unicodedata
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Optional, Tuple
from urllib.parse import urlsplit

MAX_TEXT = 50_000
MAX_JSON_BYTES = 400_000


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def normalize(value):
    return unicodedata.normalize("NFKC", value).casefold()


def utc_timestamp(value):
    if not isinstance(value, str):
        raise ValueError("published_at must be an ISO timestamp with an explicit UTC offset.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None:
            raise ValueError
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        raise ValueError("published_at must be an ISO timestamp with an explicit UTC offset.") from None


@dataclass(frozen=True)
class Article:
    headline: str
    body: str
    source_name: str
    source_type: str
    published_at: str
    source_id: str = ""
    external_id: str = ""
    url: str = ""

    def __post_init__(self):
        limits = {"headline": 2000, "body": MAX_TEXT, "source_name": 200,
                  "source_type": 80, "source_id": 200, "external_id": 500, "url": 2048}
        for field, limit in limits.items():
            value = getattr(self, field)
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError(f"{field} must be text of at most {limit} characters.")
            if any(unicodedata.category(c) in {"Cc", "Cs"} and c not in "\n\r\t" for c in value):
                raise ValueError(f"{field} contains unsupported control characters.")
        if not (self.headline.strip() or self.body.strip()):
            raise ValueError("Provide a headline or body.")
        if len(self.headline) + len(self.body) > MAX_TEXT:
            raise ValueError(f"Article text must not exceed {MAX_TEXT} characters.")
        if not self.source_name.strip() or not self.source_type.strip():
            raise ValueError("source_name and source_type are required.")
        for field in ("source_id", "external_id"):
            if getattr(self, field) and not getattr(self, field).strip():
                raise ValueError(f"{field} cannot be whitespace only.")
        if self.url:
            try:
                parsed = urlsplit(self.url)
                valid = (parsed.scheme.lower() in {"http", "https"} and parsed.hostname
                         and not parsed.username and not parsed.password
                         and not any(c.isspace() for c in self.url) and "\\" not in self.url)
                parsed.port  # Validate malformed ports; the URL is never fetched.
            except ValueError:
                valid = False
            if not valid:
                raise ValueError("url must be an HTTP(S) reference without credentials or whitespace.")
        utc_timestamp(self.published_at)  # Validate while retaining the source's original timestamp.

    @property
    def published_at_utc(self):
        return utc_timestamp(self.published_at)

    @classmethod
    def from_mapping(cls, value):
        if not isinstance(value, dict):
            raise ValueError("Input must be one JSON object.")
        if any(not isinstance(key, str) for key in value):
            raise ValueError("Input field names must be strings.")
        data = dict(value)
        # Legacy hints are deliberately excluded from both retrieval and verification.
        data.pop("matched_borrower_id", None)
        data.pop("match_confidence", None)
        if "snippet" in data:
            snippet = data.pop("snippet")
            if "body" in data and data["body"] != snippet:
                raise ValueError("Supply either body or snippet, not different values for both.")
            data["body"] = snippet
        if set(data) - set(cls.__dataclass_fields__):
            raise ValueError("Unsupported input fields: " + ", ".join(sorted(set(data) - set(cls.__dataclass_fields__))))
        for field in ("headline", "body"):
            data.setdefault(field, "")
        try:
            return cls(**data)
        except TypeError as exc:
            raise ValueError("Input requires source_name, source_type and published_at.") from exc

    @property
    def source_key(self):
        # Explicit source_id prevents similarly named outlets sharing a namespace.
        return digest(["id", self.source_id]) if self.source_id else digest(
            ["name", normalize(self.source_type.strip()), normalize(self.source_name.strip())])

    @property
    def publication_key(self):
        if self.external_id:
            return digest([self.source_key, "external", self.external_id])
        if self.url:
            return digest([self.source_key, "url", self.url])
        # Without a stable source identifier, changed content is a new publication.
        return digest([self.source_key, "content", self.published_at_utc, self.content_hash])

    @property
    def content_hash(self):
        return digest([self.headline, self.body])

    @property
    def payload_hash(self):
        return digest(asdict(self))


@dataclass(frozen=True)
class Span:
    field: str
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Candidate:
    borrower_id: str
    rank_score: float
    matched_fields: Tuple[str, ...]
    conflicts: Tuple[str, ...]
    evidence_spans: Tuple[Span, ...]
    active_on_publication_date: bool


@dataclass(frozen=True)
class EntityMention:
    participant_id: str
    span: Span
    status: str
    selected_borrower_id: Optional[str]
    candidates: Tuple[Candidate, ...]
    warnings: Tuple[str, ...] = ()


@dataclass(frozen=True)
class EventObservation:
    """What one source says; neither an established fact nor a credit decision."""
    observation_id: str
    event_type: str
    claim: str
    affected_participant_id: Optional[str]
    borrower_id: Optional[str]
    affected_role: str
    counterparty_participant_id: Optional[str]
    counterparty_borrower_id: Optional[str]
    assertion: str
    event_status: str
    temporal_context: str
    event_date: Optional[str]
    attributes: dict
    evidence_spans: Tuple[Span, ...]
    review_reasons: Tuple[str, ...]
