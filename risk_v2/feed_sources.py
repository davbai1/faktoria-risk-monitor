"""Bounded ingestion of public RSS/Atom feeds and Brave News result snippets."""
import gzip
import http.client
import io
import ipaddress
import json
import re
import socket
import ssl
import time
from datetime import datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import unquote_plus, urljoin, urlsplit, urlunsplit
from xml.etree import ElementTree as ET

from .contracts import Article

MAX_BYTES = 1_048_576
MAX_ENTRIES = 100
MAX_XML_NODES = 8000
BRAVE_ENDPOINT = "https://api.search.brave.com/res/v1/news/search"


class FeedError(ValueError):
    """Contains a fixed diagnostic suitable for source health, without request data."""


def public_address(value):
    ip = ipaddress.ip_address(value)
    if ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.teredo or
                            ip in ipaddress.ip_network("64:ff9b::/96")):
        return False
    return ip.is_global and not ip.is_multicast


def checked_url(value, *, fetching=False):
    """Validate metadata references separately from network destinations."""
    if not isinstance(value, str) or not value or len(value) > 2048 or any(
        c.isspace() or ord(c) < 32 or ord(c) == 127 or c == "\\" for c in value
    ):
        raise FeedError("Invalid public URL.")
    try:
        parts = urlsplit(value)
        host = (parts.hostname or "").rstrip(".").encode("idna").decode("ascii").lower()
        port = parts.port
    except (UnicodeError, ValueError):
        raise FeedError("Invalid public URL.") from None
    if (parts.scheme not in ({"https"} if fetching else {"http", "https"}) or not host
            or parts.username is not None or parts.password is not None or "%" in host
            or (port is not None and port != (443 if parts.scheme == "https" else 80))):
        raise FeedError("URL must use a public host, standard port and no credentials.")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        if not public_address(literal):
            raise FeedError("Local and special-use addresses are not allowed.")
    elif (len(host) > 253 or "." not in host or host.endswith((".localhost", ".local", ".internal", ".arpa"))
          or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                 for label in host.split("."))):
        raise FeedError("A public hostname is required.")
    return parts, host


def canonical_url(value):
    parts, host = checked_url(value)
    # Keep meaningful parameters and their ordering; remove known tracking fields and fragments.
    tracking = {"fbclid", "gclid", "mc_cid", "mc_eid"}
    fields = parts.query.split("&")
    if len(fields) > 100:
        raise FeedError("Too many URL parameters.")
    retained = []
    for field in fields:
        key = unquote_plus(field.partition("=")[0]).lower()
        if not key.startswith("utm_") and key not in tracking:
            retained.append(field)
    query = "&".join(retained)
    netloc = "[" + host + "]" if ":" in host else host
    return urlunsplit((parts.scheme, netloc, parts.path or "/", query, ""))


def _public_socket(hostname, timeout):
    results = socket.getaddrinfo(hostname, 443, type=socket.SOCK_STREAM)
    if not results or any(not public_address(address[0]) for _, _, _, _, address in results):
        raise FeedError("Destination resolves to a local or special-use address.")
    # Connect to the IP that was validated. TLS still verifies the configured DNS name.
    deadline = time.monotonic() + timeout
    for family, kind, proto, _, address in results[:4]:
        sock = socket.socket(family, kind, proto)
        try:
            sock.settimeout(max(.1, deadline - time.monotonic()))
            sock.connect(address)
            return sock
        except OSError:
            sock.close()
            if time.monotonic() >= deadline:
                break
    raise FeedError("The source connection failed.")


def fetch(url, headers=None):
    """Use direct HTTPS with a fixed origin; publisher article URLs are never fetched."""
    _, origin = checked_url(url, fetching=True)
    supplied = headers or {}
    for _ in range(4):
        parts, host = checked_url(url, fetching=True)
        if host != origin:
            raise FeedError("The source redirected outside its configured host.")
        context = ssl.create_default_context()
        conn = http.client.HTTPSConnection(host, timeout=8, context=context)
        try:
            # Wrap an already validated socket ourselves so a second DNS lookup cannot rebind the destination.
            raw = _public_socket(host, 8)
            try:
                conn.sock = context.wrap_socket(raw, server_hostname=host)
            except Exception:
                raw.close()
                raise
            request_target = urlunsplit(("", "", parts.path or "/", parts.query, ""))
            conn.request("GET", request_target, headers={"User-Agent": "Faktoria-RiskMonitor/2",
                         "Accept-Encoding": "gzip, identity", **supplied})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise FeedError("Redirect has no destination.")
                url = urljoin(url, location)
                continue
            if response.status != 200:
                raise FeedError(f"Source returned HTTP {response.status}.")
            total = response.getheader("Content-Length")
            if total is not None and (not total.isdecimal() or len(total) > 10 or int(total) > MAX_BYTES):
                raise FeedError("Source response exceeds the size limit.")
            received = bytearray()
            deadline = time.monotonic() + 12
            while len(received) <= MAX_BYTES and time.monotonic() < deadline:
                chunk = response.read1(min(65536, MAX_BYTES + 1 - len(received)))
                if not chunk:
                    break
                received.extend(chunk)
            if time.monotonic() >= deadline or len(received) > MAX_BYTES:
                raise FeedError("Source response exceeds the time or size limit.")
            encoding = (response.getheader("Content-Encoding") or "identity").lower().strip()
            if encoding == "gzip":
                with gzip.GzipFile(fileobj=io.BytesIO(received)) as stream:
                    received = stream.read(MAX_BYTES + 1)
            elif encoding != "identity":
                raise FeedError("Unsupported response encoding.")
            if len(received) > MAX_BYTES:
                raise FeedError("Inflated source response exceeds the size limit.")
            return bytes(received)
        except FeedError:
            raise
        except (OSError, EOFError, http.client.HTTPException, UnicodeError, ValueError):
            raise FeedError("Source connection or response could not be read.") from None
        finally:
            conn.close()
    raise FeedError("Too many feed redirects.")


class _PlainText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style"} and self.hidden:
            self.hidden -= 1

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def plain(value, limit):
    if not isinstance(value, str):
        raise ValueError("Expected text.")
    parser = _PlainText()
    try:
        parser.feed(value[:60000])
        parser.close()
    except AssertionError:
        raise ValueError("Malformed HTML in source text.") from None
    return " ".join(" ".join(parser.parts).split())[:limit]


def published(value):
    if not isinstance(value, str) or not value or len(value) > 100:
        raise ValueError("Missing or invalid source timestamp.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        stamp = value
    except ValueError:
        parsed = parsedate_to_datetime(value)
        stamp = parsed.isoformat()
    if parsed is None or parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Source timestamp lacks a zone.")
    return stamp


def article_from_item(name, feed_id, title, body, date, url, guid="", publisher_host=None):
    link = canonical_url(url) if url else ""
    host = publisher_host or urlsplit(link).hostname
    external = "" if link else str(guid)[:500]
    return Article(headline=plain(title, 1200), body=plain(body, 12000), source_name=name, source_type="news",
                   source_id="publisher:" + host if host else "feed:" + feed_id,
                   published_at=published(date), url=link, external_id=external)


def parse_feed(payload, name, feed_id, feed_url):
    if len(payload) > MAX_BYTES:
        raise FeedError("Feed exceeds the size limit.")
    _, publisher_host = checked_url(feed_url, fetching=True)
    try:
        text = payload.decode("utf-8-sig")
        if "\x00" in text or re.search(r"<!\s*(DOCTYPE|ENTITY)\b", text, re.I):
            raise FeedError("XML declarations for entities or DTDs are not allowed.")
        parser = ET.XMLPullParser(events=("start", "end"))
        count, depth, root = 0, 0, None
        for offset in range(0, len(text), 4096):
            parser.feed(text[offset:offset + 4096])
            for event, node in parser.read_events():
                if event == "start":
                    if root is None:
                        root = node
                    depth += 1
                    count += 1
                    if count > MAX_XML_NODES or depth > 32:
                        raise FeedError("Feed exceeds the XML structure limit.")
                else:
                    depth -= 1
        parser.close()
    except (UnicodeDecodeError, ET.ParseError):
        raise FeedError("Invalid UTF-8 feed or XML.") from None
    def local(node):
        return node.tag.rsplit("}", 1)[-1].lower()

    def body_text(node):
        parts = [node.text or ""]
        for child in node:
            if local(child) not in {"script", "style"}:
                parts.append(body_text(child))
            parts.append(child.tail or "")
        return " ".join(parts).strip()

    kind = local(root)
    if kind not in {"rss", "rdf", "feed"}:
        raise FeedError("Source is not an RSS or Atom feed.")
    containers = [node for node in root if local(node) == "channel"] if kind == "rss" else [root]
    entry_tag = "entry" if kind == "feed" else "item"
    entries = [child for container in containers for child in container if local(child) == entry_tag]
    articles, skipped = [], 0
    for entry in entries[:MAX_ENTRIES]:
        fields = {}
        link, link_rank, permalink = "", 0, ""
        for child in entry:
            key = local(child)
            if key == "link" and child.get("rel", "alternate") == "alternate":
                candidate = (child.get("href") or child.text or "").strip()
                mime = child.get("type", "").partition(";")[0].strip().lower()
                rank = 2 if mime in {"", "text/html", "application/xhtml+xml"} else 1
                if candidate and rank > link_rank:
                    link, link_rank = candidate, rank
            if key == "guid" and child.get("isPermaLink", "true").lower() == "true":
                value = (child.text or "").strip()
                if value.startswith(("https://", "http://")):
                    permalink = value
            fields.setdefault(key, body_text(child))
        try:
            articles.append(article_from_item(name, feed_id, fields.get("title", ""),
                fields.get("encoded") or fields.get("content") or fields.get("description") or fields.get("summary", ""),
                fields.get("published") or fields.get("pubdate") or fields.get("date") or fields.get("updated"),
                urljoin(feed_url, link) if link else permalink, fields.get("guid") or fields.get("id", ""),
                publisher_host if link or permalink else None))
        except (ValueError, TypeError, OverflowError):
            skipped += 1
    return articles, skipped, max(0, len(entries) - MAX_ENTRIES)


def parse_search(payload):
    if len(payload) > MAX_BYTES:
        raise FeedError("Search response exceeds the size limit.")
    try:
        result = json.loads(payload)
        rows = result.get("results")
        if not isinstance(rows, list):
            raise ValueError
    except (ValueError, UnicodeError, AttributeError, RecursionError):
        raise FeedError("Invalid news search response.") from None
    articles, skipped = [], 0
    for row in rows[:20]:
        try:
            url = canonical_url(row["url"])
            source = urlsplit(url).hostname
            articles.append(article_from_item(source, "brave-news", row["title"], row.get("description") or "",
                                              row.get("page_age"), url))
        except (KeyError, ValueError, TypeError, OverflowError):
            skipped += 1
    return articles, skipped, max(0, len(rows) - 20)
