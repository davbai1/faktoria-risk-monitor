"""Server-rendered analyst workspace for Faktoria."""
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from html import escape
from urllib.parse import quote, urlencode

from risk_v2.contracts import Article
from risk_v2.rehearsal import rehearsal_articles
from risk_v2.storage import process_article
from workspace_data import ACTIONS, CONFLICTS, observation_key, read_activity

ICONS = {"queue": "☷", "intake": "+", "borrowers": "◇", "monitoring": "▥",
         "rehearsal": "▷", "replay": "↺"}
NAV = (("queue", "/", "Risk Queue"), ("intake", "/intake", "Article Intake"),
       ("borrowers", "/borrowers", "Borrowers"), ("monitoring", "/monitoring", "Monitoring"))
EVENTS = {"court_claim": "Court claim", "bankruptcy": "Bankruptcy / insolvency",
          "asset_arrest": "Asset freeze", "delayed_wages": "Wage arrears",
          "contract_loss": "Contract loss", "publication_notice": "Publication notice"}
ASSERTIONS = {"asserted": "Reported", "negated": "Denied", "alleged": "Alleged",
              "uncertain": "Uncertain", "retracted": "Retracted"}
PRIORITY = {"conflicting_reports": 0, "potential_conflict": 1, "attribute_disagreement": 2,
            "retraction": 3, "different_claim": 4, "status_change": 5, "temporal_difference": 6,
            "source_revision": 7, "uncertain_reports": 8, "consistent_reports": 9, "link_review": 10}
RELATIONS = {"conflicting_reports": "Reports disagree", "potential_conflict": "Possible disagreement",
             "attribute_disagreement": "Reported details differ", "retraction": "Retracted report",
             "different_claim": "Different claims", "status_change": "Status changed",
             "temporal_difference": "Different dates", "source_revision": "Source revision",
             "uncertain_reports": "Uncertain reports", "consistent_reports": "Compatible reports",
             "link_review": "Possible related report"}
REHEARSAL = {
    "typical": "Check the defendant’s tax ID and open the court evidence behind the claim.",
    "hard": "Compare the trade article and its NewsHub repost on the contract loss.",
    "failure": "Start with the anonymous report. Then add the inspector’s reply and verify the borrower.",
}
REHEARSAL_CASE = re.compile(r"/rehearsal/(typical|hard|failure)")


def h(value):
    return escape(str(value if value is not None else ""), quote=True)


def pretty(value):
    return str(value or "Unknown").replace("_", " ").capitalize()


def date_label(value, full=False):
    if not value:
        return "Unknown"
    fmt = "%d %b %Y · %H:%M UTC" if full else "%d %b %Y"
    try:
        time = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if full and time.tzinfo:
            time = time.astimezone(timezone.utc)
        return time.strftime(fmt)
    except ValueError:
        return str(value)


def meta(label, value):
    return f"<div><dt>{h(label)}</dt><dd>{h(value or 'Unknown')}</dd></div>"


def chip(label, kind="neutral"):
    return f'<span class="chip {h(kind)}"><i></i>{h(label)}</span>'


def surface(title, active, body, search=""):
    links = []
    for key, path, label in NAV:
        current = ' aria-current="page"' if key == active else ""
        links.append(f'<a href="{path}"{current}><span class="nav-icon" aria-hidden="true">{ICONS[key]}</span>{label}</a>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <meta name="theme-color" content="#172e51"><title>{h(title)} · Faktoria</title>
      <link rel="stylesheet" href="/workspace.css"><script defer src="/workspace.js"></script>
    </head><body><a class="skip" href="#main">Skip to content</a>
      <div class="shell"><aside class="sidebar">
        <a class="brand" href="/" aria-label="Faktoria home"><span class="brand-mark" aria-hidden="true"></span><span>faktoria</span></a>
        <nav aria-label="Workspace">{''.join(links)}</nav>
        <div class="sidebar-foot"><a href="/replay"><span class="nav-icon" aria-hidden="true">{ICONS['replay']}</span>Demo replay</a></div>
      </aside>
      <main id="main"><header class="topbar"><form action="/" method="get" role="search">
        <label class="sr" for="top-search">Search risk queue</label>
        <input id="top-search" name="q" value="{h(search)}" placeholder="Search borrower, event or source" type="search" maxlength="160">
      </form><a class="button primary" href="/intake"><span aria-hidden="true">+</span> Add article</a></header>
      <div class="content">{body}</div></main></div></body></html>"""


def heading(title, description="", extra=""):
    sub = f"<p>{h(description)}</p>" if description else ""
    return f'<div class="headline"><div><h1>{h(title)}</h1>{sub}</div>{extra}</div>'


def empty(title, text, action=""):
    return f'<div class="empty"><span class="empty-mark" aria-hidden="true">◇</span><h2>{h(title)}</h2><p>{h(text)}</p>{action}</div>'


def table(heads, body, label):
    th = "".join(f'<th scope="col">{h(head)}</th>' for head in heads)
    return f'<div class="table-wrap" tabindex="0" role="region" aria-label="{h(label)}"><table><thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def run_url(run_id, event_id="", back=""):
    return f"/evidence/{quote(run_id, safe='')}" + (f"/{quote(event_id, safe='')}" if event_id else "") + (
        f"?{urlencode({'back': back})}" if back else "")


def queue_url(view, query="", event_type="", page=1, newest=False):
    return "/" + "?" + urlencode({k: v for k, v in (("view", view), ("q", query), ("event", event_type), ("page", page if page > 1 else ""), ("sort", "newest" if newest else "")) if v})


def event_name(obs):
    return EVENTS.get(obs["event_type"], pretty(obs["event_type"]))


def claim_name(claim):
    return pretty(claim.rsplit(".", 1)[-1])


def review_state(item, decisions):
    review = decisions.get(observation_key(item))
    if item["conflicts"]:
        if review and any(review["recorded_at"] < item["conflict_times"][key] for key in item["conflicts"]):
            return "New conflicting evidence", "warning"
        if not review:
            return "Conflicting evidence", "warning"
    if review:
        return ("Reviewed", "good") if review["action"] == "reviewed" else ("Follow-up", "warning")
    return "Needs review", "info"


def queue_page(server, params):
    runs, observations = read_activity(server.intake)
    times = {observation_key(item): item["started_at"] for item in observations}
    decisions = server.reviews.latest()
    for item in observations:
        item["conflict_times"] = times
        item["review_state"] = review_state(item, decisions)
        item["borrower_name"] = borrower_records(server).get(item["observation"]["borrower_id"], {}).get("name", "") or item["subject"]
    views = {
        "open": ("Needs review", [a for a in observations if a["review_state"][0] != "Reviewed"]),
        "conflicts": ("Conflicting evidence", [a for a in observations if a["conflicts"]]),
        "reviewed": ("Reviewed", [a for a in observations if a["review_state"][0] == "Reviewed"]),
        "intake": ("Intake log", runs),
    }
    view = params.get("view", "open")
    if view not in views:
        view = "open"
    query = params.get("q", "")[:160].strip()
    selected_type = params.get("event", "") if view != "intake" else ""
    if selected_type not in EVENTS:
        selected_type = ""
    newest = params.get("sort") == "newest"
    page_size = 30
    page_num = params.get("page", "")
    page = max(1, int(page_num)) if re.fullmatch(r"[0-9]{1,6}", page_num) else 1
    items = views[view][1]
    if selected_type:
        items = [a for a in items if a["observation"]["event_type"] == selected_type]
    if query:
        items = [a for a in items if query.casefold() in " ".join(
            str(a.get(k) or "") for k in ("borrower_name", "source_name", "headline")
        ).casefold() or (a.get("observation") and query.casefold() in (
            event_name(a["observation"]) + " " + str(a["observation"]["borrower_id"] or "")).casefold())]
    if view == "open" and not newest:
        items = sorted(items, key=lambda a: a["review_state"][1] != "warning")
    count = len(items)
    max_page = max(1, (count + page_size - 1) // page_size)
    page = min(page, max_page)
    current_url = queue_url(view, query, selected_type, page, newest)
    tabs = []
    stats = []
    for key, (label, values) in views.items():
        link = h(queue_url(key, query, selected_type if key != "intake" else "", newest=newest))
        current = ' aria-current="page"' if key == view else ""
        tabs.append(f'<a href="{link}"{current}>{label}</a>')
        if key != "intake":
            stats.append(f'<a class="metric" href="{link}"{current}><span>{label}</span><strong>{len(values):,}</strong><span>Event observations</span></a>')
    filters = ""
    if view != "intake":
        options = '<option value="">All event types</option>' + "".join(
            f'<option value="{key}" {"selected" if key == selected_type else ""}>{label}</option>' for key, label in EVENTS.items())
        filters = f'''<form class="filters" action="/" method="get"><input type="hidden" name="view" value="{view}">
          <input type="hidden" name="q" value="{h(query)}"><label class="sr" for="event-filter">Event type</label>
          <select id="event-filter" name="event">{options}</select>
          <label class="sr" for="queue-sort">Sort by</label><select id="queue-sort" name="sort">
          <option value="">Review priority</option><option value="newest" {"selected" if newest else ""}>Newest first</option></select>
          <button class="button" type="submit">Apply</button></form>'''
    rows = []
    for a in items[(page - 1) * page_size:page * page_size]:
        demo = ' <span class="demo-label">Example</span>' if a["source_type"] == "demo" else ""
        if view == "intake":
            state = {"failed": ("Failed", "danger"), "running": ("Processing", "info")}.get(a["status"], ("Processed", "good"))
            rows.append(f"""<tr><td><a href="{h(run_url(a['run_id'], back=current_url))}">{h(a['headline'] or a['source_name'])}</a>{demo}</td>
                <td>{h(a['source_name'])}</td><td>{chip(*state)}</td><td>{h(date_label(a['started_at']))}</td></tr>""")
        else:
            obs = a["observation"]
            identity_note = " · identity unresolved" if not obs["borrower_id"] and a["borrower_name"] else ""
            rows.append(f"""<tr><td><a href="{h(run_url(a['run_id'],obs['observation_id'],current_url))}">{h(a['borrower_name'] or 'Identity unresolved')}</a>
                <small>{h(event_name(obs) + identity_note)}</small></td>
                <td>{chip(*a['review_state'])}</td>
                <td>{h(a['source_name'])}{demo}<small>{h(a['headline'])}</small></td>
                <td>{h(date_label(a['published_at']))}</td></tr>""")
    heads = ("Article", "Source", "Processing", "Received") if view == "intake" else ("Borrower / event", "Review status", "Source", "Published")
    if rows:
        results = table(heads, rows, views[view][0])
    elif not observations and not runs and not query:
        results = empty("Your queue is clear", "Matched news and articles you add appear here when an event needs review.",
                        '<a class="button primary" href="/monitoring">View monitoring</a> <a class="button" href="/intake">Add an article</a>')
    else:
        results = empty("No matching records", "Try another view or clear your filters.", '<a class="button" href="/">Reset filters</a>')
    pager = ""
    if max_page > 1:
        previous = f'<a class="button" rel="prev" href="{h(queue_url(view,query,selected_type,page-1,newest))}">Previous</a>' if page > 1 else ""
        next_link = f'<a class="button" rel="next" href="{h(queue_url(view,query,selected_type,page+1,newest))}">Next</a>' if page < max_page else ""
        pager = f'<nav class="pager" aria-label="Queue pages"><span>Page {page} of {max_page}</span>{previous}{next_link}</nav>'
    result_label = f'<p class="search-results">{count:,} results for “{h(query)}”</p>' if query else ""
    body = heading("Risk Queue", "Review borrower events and the reports behind them.")
    body += f'<div class="metrics">{"".join(stats)}</div><section class="panel"><div class="panel-toolbar"><nav class="tabs" aria-label="Queue views">{"".join(tabs)}</nav>{filters}</div>{result_label}{results}{pager}</section>'
    return surface("Risk Queue", "queue", body, query)


def example_article(server, example):
    borrower = next(row for row in server.borrowers.values() if row["tax_id"])
    subject = f'{borrower["name"]} (TIN {borrower["tax_id"]})'
    shared = " in Case Q10-101/2026 on 2026-08-03; Court: Northport Commercial Court."
    is_denial = example == "denial"
    return {"headline": "Publisher challenges filing report" if is_denial else "Publisher reports a filing",
            "source_name": "Example Trade Desk" if is_denial else "Example Finance Wire", "source_type": "demo",
            "published_at": "2026-08-04T10:00:00+00:00" if is_denial else "2026-08-03T11:00:00+00:00",
            "body": subject + (" denied filing for bankruptcy" if is_denial else " filed for bankruptcy") + shared}


def intake_page(server, values=None, error=""):
    values = values or {}
    options = (("news", "News"), ("court_record", "Court record"), ("company_statement", "Company statement"),
               ("public_record", "Public record"), ("other", "Other"), ("demo", "Example"))
    categories = "".join(f'<option value="{k}" {"selected" if values.get("source_type") == k else ""}>{label}</option>' for k, label in options)
    notice = f'<p class="notice danger" role="alert">{h(error)}</p>' if error else ""
    body = heading("Article Intake", "Submit a report to match borrowers and extract evidence for review.")
    examples = ""
    if getattr(server, "demo_registry", True):
        examples = """<section class="panel pad"><h2>Try two example reports</h2>
        <p class="muted">These fictional reports disagree about a filing. Process both, then open either observation to compare them.</p>
        <div class="example-links"><a class="button" href="/intake?example=report">Load first report</a>
        <a class="button" href="/intake?example=denial">Load denial</a></div></section>"""
    body += f"""<div class="columns intake"><section class="panel pad">
      <h2>Article details</h2>{notice}
      <form class="form" action="/intake" method="post">
        <input type="hidden" name="token" value="{h(server.token)}">
        <label>Headline <span>Optional</span><input name="headline" maxlength="2000" value="{h(values.get('headline'))}"></label>
        <div class="form-row"><label>Source name<input name="source_name" maxlength="200" required value="{h(values.get('source_name'))}"></label>
        <label>Source type<select name="source_type">{categories}</select></label></div>
        <div class="form-row"><label>Publication time<input name="published_at" required maxlength="45" placeholder="2026-12-08T14:00:00+03:00" value="{h(values.get('published_at'))}">
        <small>Include the time zone offset, or use Z for UTC.</small></label>
        <label>Original URL <span>Optional</span><input type="url" name="url" maxlength="2048" placeholder="https://" value="{h(values.get('url'))}"></label></div>
        <label>Article text <span>Optional if a headline is provided</span><textarea name="body" rows="10" maxlength="50000" placeholder="Paste the report text…">{h(values.get('body'))}</textarea></label>
        <div><button class="button primary" type="submit" data-busy="Processing article…">Process article <span aria-hidden="true">→</span></button></div>
      </form></section><aside class="stack"><section class="panel pad"><h2>What happens next</h2>
      <ol class="steps"><li>Match organizations to the borrower registry.</li><li>Find reported events and retain the original excerpts.</li><li>Open the evidence for analyst review.</li></ol>
      <a class="quiet-link" href="/monitoring">Automatic news sources →</a></section>{examples}</aside></div>"""
    return surface("Article Intake", "intake", body)


def borrower_records(server):
    registry = getattr(server, "registry_v2", None)
    return registry.records if registry else server.borrowers


def borrower_name(server, identifier):
    return borrower_records(server).get(identifier, {}).get("name", identifier or "Identity unresolved")


def llm_receipt(result):
    report = result.get("llm")
    if not report:
        return ""
    labels = {
        "completed": ("Model check completed", "good"),
        "abstained": ("Model found no supported additions", "neutral"),
        "fallback": ("Model unavailable · rules applied", "warning"),
    }
    state = labels.get(report["status"], ("Model check", "neutral"))
    details = f'{report["provider"]} · {report["model"]} · {report["added"]} added · {report["rejected"]} rejected'
    reason = f'<span>{h(report["reason"])}</span>' if report.get("reason") else ""
    return f'<div class="notice">{chip(*state)}<span>{h(details)}</span>{reason}</div>'


def source_card(source_name, published_at, event, url="", href=""):
    spans = event.get("evidence_spans", [])
    excerpt = h(spans[0]["text"].strip()) if spans else ""
    if len(spans) > 1 and spans[0]["field"] == spans[1]["field"]:
        start = spans[1]["start"] - spans[0]["start"]
        end = spans[1]["end"] - spans[0]["start"]
        if 0 <= start < end <= len(spans[0]["text"]):
            raw = spans[0]["text"]
            excerpt = h(raw[:start]) + f"<mark>{h(raw[start:end])}</mark>" + h(raw[end:])
    link = ""
    if url.startswith(("https://", "http://")):
        link = f'<a class="quiet-link" href="{h(url)}" target="_blank" rel="noopener noreferrer">Original article ↗</a>'
    if href:
        link += f'<a class="quiet-link" href="{h(href)}">Open observation →</a>'
    origin = chip("Model-assisted", "info") if event["attributes"].get("extraction_source") == "llm" else ""
    return f"""<article class="source-card"><div class="source-top"><div><h3>{h(source_name)}</h3>
      <time>{h(date_label(published_at, True))}</time></div>{chip(ASSERTIONS.get(event['assertion'], pretty(event['assertion'])), 'warning' if event['assertion'] != 'asserted' else 'info')}</div>
      <p class="source-claim">{h(claim_name(event['claim']))} {origin}</p><blockquote>{excerpt or 'No excerpt available.'}</blockquote><div class="source-links">{link}</div></article>"""


def identity_matches(server, entities):
    rows = []
    for entity in entities:
        if not entity["candidates"]:
            continue
        candidates = "".join(f'<li>{h(borrower_name(server, c["borrower_id"]))} '
                             f'<small>{h(c["borrower_id"])}</small></li>' for c in entity["candidates"])
        rows.append(f"""<details><summary>{h(entity["span"]["text"])} · {h(pretty(entity["status"]))}
          · {len(entity["candidates"])} registry matches</summary><ul class="related">{candidates}</ul></details>""")
    if not rows:
        return ""
    return f'<section class="panel pad"><h2>Identity check</h2>{"".join(rows)}</section>'


def evidence_page(server, result, event_id="", back="", error=""):
    article = result["article"]
    events = result["events"]
    event = next((e for e in events if e["observation_id"] == event_id), None)
    if event_id and not event:
        raise ValueError("This event observation could not be found.")
    return_to_sources = back == "/monitoring"
    return_to_rehearsal = REHEARSAL_CASE.fullmatch(back)
    back = back if return_to_sources or return_to_rehearsal or (back.startswith("/?") and len(back) < 1600) else "/"
    back_label = "All three cases" if return_to_rehearsal else "Monitoring" if return_to_sources else "Risk Queue"
    base = f'<a class="back quiet-link" href="{h(back)}">← {back_label}</a>'
    if not event:
        body = base + heading(article["headline"] or "Article evidence", article["source_name"])
        labels = {"failed": ("Processing failed", "danger"), "running": ("Processing", "info")}
        state = labels.get(result["status"], ("Processed", "good"))
        body += f'<div class="notice">{chip(*state)} <span>{h(date_label(article["published_at"], True))}</span></div>'
        body += llm_receipt(result)
        if result["status"] == "failed":
            body += f'<p class="notice danger" role="alert">{h(result["error_message"] or "The article was retained. Processing needs attention.")}</p>'
        if events:
            cards = "".join(f"""<a class="observation-link" href="{h(run_url(result['id'], e['observation_id'], back))}">
                    <div><strong>{h(event_name(e))}</strong><small>{h(borrower_name(server, e['borrower_id']))}</small></div><span aria-hidden="true">→</span></a>""" for e in events)
            body += f'<section class="panel pad"><h2>Detected events</h2>{cards}</section>'
        else:
            title = "No event was detected" if result["stage"] != "identity_only" else "Event extraction has not run"
            message = "This article is available in the intake log." if result["status"] == "completed" else "The original text remains available."
            body += f'<section class="panel">{empty(title, message)}</section>'
            body += identity_matches(server, result["entities"])
        original = ""
        if article["url"].startswith(("https://", "http://")):
            original = f'<a class="quiet-link" href="{h(article["url"])}" target="_blank" rel="noopener noreferrer">Original article ↗</a>'
        body += f'<section class="panel pad full-text"><div class="section-head"><h2>Received text</h2>{original}</div><p>{h(article["body"] or article["headline"])}</p></section>'
        return surface("Article evidence", "queue", body)
    comparisons = server.intake.compare(result["id"], event_id)
    related = [c for c in comparisons["comparisons"] if c["relation"] in PRIORITY]
    related.sort(key=lambda c: PRIORITY[c["relation"]])
    primary = related[0] if related else None
    review_path = f'/evidence/{result["id"]}/{event_id}/review'
    history = server.reviews.history(result["id"], event_id)
    latest = history[0] if history else None
    status = chip("Needs review", "info")
    if primary and primary["relation"] in CONFLICTS:
        status = chip("Conflicting evidence", "warning")
    if latest:
        label = "Reviewed" if latest["action"] == "reviewed" else "Follow-up requested"
        status = chip(label, "good" if latest["action"] == "reviewed" else "warning")
        with server.intake.connection() as db:
            conflict_ids = [r["other"]["run_id"] for r in comparisons["comparisons"] if r["relation"] in CONFLICTS]
            if any(db.execute("SELECT started_at FROM processing_runs WHERE id=?", (run_id,)).fetchone()[0] > latest["recorded_at"]
                   for run_id in conflict_ids):
                status = chip("New conflicting evidence", "warning")
    body = base + heading(event_name(event), borrower_name(server, event["borrower_id"]), status)
    first = source_card(article["source_name"], article["published_at"], event, article["url"])
    if primary:
        other = primary["other"]
        first += source_card(other["source_name"], other["published_at"], other["observation"],
                             url=other["source_url"], href=run_url(other["run_id"], other["observation_id"], back))
        comparison = f'<div class="notice {"warning" if primary["relation"] in CONFLICTS else ""}"><strong>{h(RELATIONS[primary["relation"]])}</strong><span>{h(primary["reason"])}</span></div>'
    else:
        comparison = '<p class="muted">Related reports will appear here when the evidence can be compared.</p>'
    extra_links = []
    for item in related[1:]:
        other = item["other"]
        extra_links.append(f"""<li><a href="{h(run_url(other['run_id'], other['observation_id'], back))}">{h(other['source_name'])}</a>
             <span>{h(RELATIONS[item['relation']])} · {h(date_label(other['published_at']))}</span></li>""")
    additional = f"<details><summary>More related reports ({len(extra_links)})</summary><ul class='related'>{''.join(extra_links)}</ul></details>" if extra_links else ""
    if comparisons["truncated"]:
        additional += '<p class="muted">This view shows up to 100 comparisons.</p>'
    participants = {p["participant_id"]: p for p in result["entities"]}
    participant = participants.get(event["affected_participant_id"], {})
    candidates = participant.get("candidates", [])
    identity = f'<dl>{meta("Borrower", borrower_name(server, event["borrower_id"]))}{meta("Event role", pretty(event["affected_role"]))}'
    identity += meta("Identity", pretty(participant.get("status", "unresolved")))
    if not event["borrower_id"] and participant.get("span", {}).get("text"):
        identity += meta("Name as reported", participant["span"]["text"])
    identity += '</dl>'
    if candidates:
        identity += '<details><summary>Registry candidates</summary><ul class="related">' + "".join(
            f'<li><strong>{h(borrower_name(server, c["borrower_id"]))}</strong><span>{h(", ".join(pretty(f) for f in c["matched_fields"]) or "Evidence unavailable")}</span>'
            + "".join(f'<small>{h(problem)}</small>' for problem in c["conflicts"]) + '</li>' for c in candidates) + '</ul></details>'
    attrs = event["attributes"]
    amount = f'{attrs["amount"]} {attrs["currency"] or "· currency unknown"}' if attrs["amount"] is not None else ""
    duration = f'{attrs["duration_value"]} {attrs["duration_unit"]}' if attrs["duration_value"] is not None else ""
    facts = "".join(meta(k, v) for k, v in (("Event date", event["event_date"]),
        ("Reported status", pretty(event["event_status"])), ("Docket", attrs["docket"]), ("Authority", attrs["authority"]),
        ("Reported amount", amount), ("Reported duration", duration),
        ("Reported percentage", f'{attrs["percentage"]}%' if attrs["percentage"] is not None else "")) if v)
    notice = f'<p class="notice danger" role="alert">{h(error)}</p>' if error else ""
    timeline = [(result["ingested_at"], "Article received", article["source_name"], "")]
    if result["finished_at"]:
        timeline.append((result["finished_at"], "Evidence extracted", result["extractor_version"], ""))
    timeline.extend((e["recorded_at"], "Reviewed" if e["action"] == "reviewed" else "Follow-up requested",
                     e["analyst"], e["note"]) for e in history)
    activity = "".join(f'<li><div><strong>{h(title)}</strong><small>{h(date_label(at,True))} · {h(who)}</small>'
                       f'{f"<p>{h(note)}</p>" if note else ""}</div></li>'
                       for at, title, who, note in sorted(timeline, key=lambda a: a[0], reverse=True))
    other_events = "".join(f'<li><a href="{h(run_url(result["id"], e["observation_id"], back))}">{h(event_name(e))}</a></li>'
                           for e in events if e["observation_id"] != event_id)
    body += f"""<div class="columns detail"><div class="stack"><section class="panel pad">
      <div class="section-head"><h2>Compare sources</h2><a class="quiet-link" href="{h(run_url(result['id'], back=back))}">Article and events →</a></div>
      {llm_receipt(result)}{comparison}<div class="source-grid">{first}</div>{additional}</section>
      <section class="panel pad"><h2>Activity</h2><ol class="timeline">{activity}</ol></section>
      {f'<section class="panel pad"><h2>Other observations in this article</h2><ul class="related">{other_events}</ul></section>' if other_events else ''}
      </div><aside class="stack"><section class="panel pad"><h2>Identity</h2>{identity}</section>
      <section class="panel pad"><h2>Materiality</h2><p class="muted">Pending policy assessment</p><dl>{facts}</dl></section>
      <section class="panel pad" id="review"><h2>Analyst review</h2>{notice}
        <form class="form" action="{h(review_path)}" method="post">
          <input type="hidden" name="token" value="{h(server.token)}">
          <input type="hidden" name="expected" value="{latest['id'] if latest else 0}">
          <input type="hidden" name="back" value="{h(back)}">
          <label>Analyst<input required name="analyst" maxlength="80" autocomplete="name"></label>
          <label>Decision<select name="action" required><option value="">Select a decision</option>
            {''.join(f'<option value="{key}">{text}</option>' for key,text in ACTIONS.items())}</select></label>
          <label>Reason<textarea name="note" rows="3" required maxlength="2000"></textarea></label>
          <button class="button primary" type="submit">Record review</button>
        </form></section></aside></div>"""
    return surface(event_name(event), "queue", body)


def borrowers_page(server, params, borrower_id=None):
    borrowers = borrower_records(server)
    if borrower_id:
        borrower = borrowers.get(borrower_id)
        if not borrower:
            raise ValueError("Borrower could not be found.")
        latest = server.reviews.latest()
        rows = []
        _, obs = read_activity(server.intake)
        for a in obs:
            event = a["observation"]
            if event["borrower_id"] != borrower_id:
                continue
            review = latest.get(observation_key(a))
            state = "Reviewed" if review and review["action"] == "reviewed" else "Needs review"
            rows.append(f'<tr><td><a href="{h(run_url(a["run_id"], event["observation_id"]))}">{h(event_name(event))}</a></td>'
                        f'<td>{h(a["source_name"])}</td><td>{h(state)}</td><td>{h(date_label(a["published_at"]))}</td></tr>')
        exposure = borrower.get("exposure_usd")
        body = '<a class="back quiet-link" href="/borrowers">← Borrowers</a>' + heading(borrower["name"], borrower["borrower_id"])
        body += f'<div class="columns"><section class="panel pad"><h2>Event history</h2>{table(("Event","Source","Review","Published"),rows,"Event history") if rows else empty("No linked events","Observed borrower events will appear here.")}</section>'
        body += '<section class="panel pad"><h2>Registry record</h2><dl>'
        body += "".join(meta(label, value) for label, value in (("Tax ID", borrower.get("tax_id")),
            ("Sector", borrower.get("industry")), ("Location", ", ".join(filter(None, (borrower.get("city"), borrower.get("region"))))),
            ("Registered exposure", f'USD {Decimal(exposure):,.0f}' if exposure else ""), ("Registry status", pretty(borrower.get("status")))))
        body += '</dl></section></div>'
        return surface("Borrower details", "borrowers", body)
    query = params.get("q", "")[:160].strip()
    values = sorted(borrowers.values(), key=lambda b: b["name"].casefold())
    if query:
        values = [b for b in values if query.casefold() in " ".join(
            str(b.get(field) or "") for field in ("name", "tax_id", "borrower_id", "city")).casefold()]
    page_size = 30
    page_value = params.get("page", "")
    page = max(1, int(page_value)) if re.fullmatch(r"[0-9]{1,6}", page_value) else 1
    max_page = max(1, (len(values) + page_size - 1) // page_size)
    page = min(page, max_page)
    rows = [f'<tr><td><a href="/borrowers/{quote(b["borrower_id"],safe="")}">{h(b["name"])}</a><small>{h(b["borrower_id"])}</small></td>'
            f'<td>{h(b.get("tax_id") or "—")}</td><td>{h(b.get("city") or "—")}</td><td>{h(pretty(b.get("status")))}</td></tr>'
            for b in values[(page-1)*page_size:page*page_size]]
    prev = f'<a class="button" rel="prev" href="/borrowers?{h(urlencode({"q":query,"page":page-1}))}">Previous</a>' if page > 1 else ""
    next_link = f'<a class="button" rel="next" href="/borrowers?{h(urlencode({"q":query,"page":page+1}))}">Next</a>' if page < max_page else ""
    body = heading("Borrowers", "Find registered companies and review linked events.")
    results = table(("Borrower", "Tax ID", "City", "Registry status"), rows, "Borrowers") if rows else empty("No borrowers found", "Try a name, tax ID, or registry ID.")
    body += f"""<section class="panel"><div class="panel-toolbar"><form class="filters" action="/borrowers" method="get" role="search">
      <label class="sr" for="borrower-search">Search borrowers</label><input id="borrower-search" name="q" type="search" maxlength="160" placeholder="Name, tax ID or city" value="{h(query)}">
      <button class="button" type="submit">Search</button></form><span class="muted">{len(values):,} registry records</span></div>{results}
      <nav class="pager" aria-label="Borrower pages"><span>Page {page} of {max_page}</span>{prev}{next_link}</nav></section>"""
    return surface("Borrowers", "borrowers", body)


def monitoring_page(server, params):
    days = {"7": 7, "30": 30, "90": 90}.get(params.get("days"), 30)
    scope = params.get("scope", "all")
    if scope not in {"all", "reports", "examples"}:
        scope = "all"
    runs, obs = read_activity(server.intake)
    if scope != "all":
        runs = [r for r in runs if (r["source_type"] == "demo") == (scope == "examples")]
        selected = {r["run_id"] for r in runs}
        obs = [item for item in obs if item["run_id"] in selected]
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=days - 1)
    dates = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    in_period = set(dates)
    relevant = [a for a in runs if a["started_at"][:10] in in_period]
    new_events = Counter(a["started_at"][:10] for a in obs)
    reviews = server.reviews.latest()
    keys = {observation_key(a) for a in obs}
    reviewed_by_date = Counter(r["recorded_at"][:10] for r in server.reviews.review_dates()
                               if (r["run_id"], r["observation_id"]) in keys)
    periods = [{"date": d, "opened": new_events[d], "reviewed": reviewed_by_date[d]} for d in dates]
    totals = (sum(new_events[d] for d in dates), sum(reviewed_by_date[d] for d in dates))
    open_items = [a for a in obs if observation_key(a) not in reviews
                  or reviews[observation_key(a)]["action"] != "reviewed"]
    times = {observation_key(a): a["started_at"] for a in obs}
    open_ids = {observation_key(a) for a in open_items}
    for a in obs:
        key = observation_key(a)
        if key not in open_ids and any(reviews[key]["recorded_at"] < times.get(other, "") for other in a["conflicts"]):
            open_items.append(a)
    aging = Counter()
    for a in open_items:
        age = (today - datetime.fromisoformat(a["started_at"]).date()).days
        aging["0–2 days" if age <= 2 else "3–7 days" if age <= 7 else "8+ days"] += 1
    outcomes = Counter("Failed" if a["status"] == "failed" else "Processing" if a["status"] == "running" else
                       "Processed" for a in relevant)
    controls = f"""<form class="filters" method="get" action="/monitoring">
      <label class="sr" for="monitoring-days">Date range</label><select name="days" id="monitoring-days">
      {''.join(f'<option value="{i}" {"selected" if i == days else ""}>Last {i} days</option>' for i in (7,30,90))}
      </select><label class="sr" for="monitoring-scope">Source scope</label><select name="scope" id="monitoring-scope">
      {''.join(f'<option value="{key}" {"selected" if key == scope else ""}>{v}</option>'
               for key,v in (("all","All inputs"),("reports","Reports only"),("examples","Examples only")))}
      </select><button class="button" type="submit">Apply</button></form>"""
    annotation = "Including example reports" if scope == "all" else "Example reports" if scope == "examples" else "Excluding example reports"
    body = heading("Monitoring", f"{date_label(str(start))} – {date_label(str(today))} · UTC · {annotation}", controls)
    if any(totals):
        chart = f'''<div class="chart-area"><canvas id="activity-chart" data-series="{h(json.dumps(periods))}" role="img"
          aria-label="Daily observations and completed reviews. Exact values are available in the table below."></canvas></div>'''
        data_rows = [f'<tr><td>{h(date_label(r["date"]))}</td><td>{r["opened"]}</td><td>{r["reviewed"]}</td></tr>' for r in periods]
        chart += f'<details class="chart-data"><summary>View daily values</summary>{table(("Date","Observations","Reviewed"),data_rows,"Daily values")}</details>'
    else:
        chart = empty("No activity in this period", "Processed observations and completed reviews will appear here.",
                      '<a class="button" href="/intake">Add article</a>')
    body += f"""<div class="columns monitoring"><section class="panel pad chart-panel">
      <div class="section-head"><h2>Review activity</h2></div><div class="chart-stats">
      <div><span class="legend observed"></span><span>Observations recorded</span><strong>{totals[0]:,}</strong></div>
      <div><span class="legend reviewed"></span><span>First reviews completed</span><strong>{totals[1]:,}</strong></div></div>{chart}</section>
      <aside class="stack"><section class="panel pad"><h2>Open by age</h2><p class="muted">Current backlog</p>
      <dl>{''.join(meta(k,str(aging[k])) for k in ("0–2 days","3–7 days","8+ days"))}</dl><a class="quiet-link" href="/">View queue →</a></section>
      <section class="panel pad"><h2>Intake outcomes</h2><p class="muted">Publication revisions received in this period</p>
      <dl>{''.join(meta(k,str(outcomes[k])) for k in ("Processed","Processing","Failed"))}</dl><a class="quiet-link" href="/?view=intake">View intake log →</a></section></aside></div>"""
    body += sources_section(server)
    return surface("Monitoring", "monitoring", body)


def source_health(source):
    """Return the status badge and an owner note for one configured source."""
    if source.get("error"):
        state = chip("Check failed · notify owner", "warning")
    elif source.get("quiet"):
        state = chip("Quiet · notify owner", "warning")
    else:
        state = chip("Fetched", "good") if source.get("last_success") else chip("Pending")
    if not source.get("owner"):
        return chip("No owner · assign one", "danger") + state, ""
    return state, f'Owner: {source["owner"]}'


def sources_section(server):
    poller = getattr(server, "poller", None)
    status = poller.status() if poller else {"enabled": False, "running": False, "sources": []}
    llm = getattr(server.intake, "llm", None)
    model = f"{llm.provider} · {llm.model}" if llm else "Rules only"
    running = status["running"]
    action = ""
    if status["enabled"]:
        action = f"""<form action="/sources/check" method="post">
          <input type="hidden" name="token" value="{h(server.token)}">
          <button class="button primary" type="submit" {'disabled' if running else ''}>
            {'Checking…' if running else 'Check sources now'}</button></form>"""
    state = ("Checking", "info") if running else ("Scheduled", "good") if status["enabled"] else ("Off", "neutral")
    schedule = f'Next check {date_label(status["next_check"], True)}' if status.get("next_check") else ""
    refresh = ' <a class="quiet-link" href="/monitoring">Refresh status</a>' if running else ""
    polling = " data-source-polling" if running else ""
    sources = status["sources"]
    attention = sum(1 for s in sources if not s.get("owner") or s.get("quiet") or s.get("error"))
    body = f"""<div class="notice" role="status"{polling}>{chip(*state)}<span>{h(schedule)}</span>{refresh}</div>
      <div class="metrics source-metrics"><section class="metric">
        <span>Configured sources</span><strong>{len(sources)}</strong>
        <small>{h(f'Feed interval · {status["interval_minutes"]} min' if status["enabled"] else 'Add a sources configuration at startup')}</small>
      </section><section class="metric"><span>Need attention</span><strong>{attention}</strong>
        <small>Quiet, failing or without an owner</small>
      </section><section class="metric"><span>Article analysis</span><strong>{h(model)}</strong>
        <small>{'Review model checks on each article' if llm else 'Enable a model at startup'}</small>
      </section></div>"""
    rows = []
    kinds = {"feed": "RSS / Atom", "rss": "RSS / Atom", "demo": "Fictional test source"}
    for source in sources:
        when = date_label(source.get("last_checked"), True) if source.get("last_checked") else "Awaiting first check"
        next_check = "Next " + date_label(source["next_check"], True) if source.get("next_check") else ""
        health, owner_note = source_health(source)
        if source.get("error"):
            health += f'<small>{h(source["error"])}</small>'
            if source.get("last_success"):
                health += f'<small>Last successful {h(date_label(source["last_success"], True))}</small>'
        if owner_note:
            health += f"<small>{h(owner_note)}</small>"
        newest = date_label(source["newest_item"], True) if source.get("newest_item") else "No dated item yet"
        matched = ("Last matched " + date_label(source["last_delivered"], True)) if source.get("last_delivered") else "Nothing matched yet"
        limit = f'{matched} · quiet after {source.get("quiet_after_hours")} h'
        metrics = (f'{source.get("processed", 0)} added · {source.get("duplicates", 0)} already seen'
                   f' · {source.get("skipped", 0)} skipped') if source.get("last_checked") else "—"
        count_notes = []
        if source.get("invalid"):
            count_notes.append(f'{source["invalid"]} invalid entries')
        if source.get("truncated"):
            count_notes.append(f'{source["truncated"]} beyond check limit')
        metrics_cell = f'{h(metrics)}<small>{h(" · ".join(count_notes))}</small>' if count_notes else h(metrics)
        owner = h(source["owner"]) if source.get("owner") else '<span class="muted">Not assigned</span>'
        rows.append(f"""<tr><td><strong>{h(source["name"])}</strong><small>{h(kinds.get(source["kind"], pretty(source["kind"])))}</small></td>
          <td>{owner}</td><td>{h(when)}<small>{h(next_check)}</small></td><td>{metrics_cell}</td>
          <td>{h(newest)}<small>{h(limit)}</small></td><td>{health}</td></tr>""")
    if rows:
        body += f"""<section class="panel"><div class="panel-toolbar"><h2>News sources</h2>{action}
          <a class="quiet-link" href="/?view=intake">View intake log →</a></div>
          {table(("Source", "Owner", "Schedule", "Articles in last check", "Newest publication", "Status"), rows, "News sources")}</section>"""
    else:
        placeholder = empty("No automatic sources", "Enable feeds or the example source in the sources configuration.",
                            '<a class="button" href="/intake">Add an article</a>')
        body += f'<section class="panel">{placeholder}</section>'
    return f'<div class="sources-block">{body}</div>'


def rehearsal_index(server):
    body = heading("Course cases", "The three course cases, processed in the current workspace.")
    if not getattr(server, "demo_registry", True):
        body += f'<section class="panel">{empty("Course registry required", "Open the demo with the bundled fictional borrower registry.")}</section>'
        return surface("Course cases", "rehearsal", body)
    cases = []
    for case_id, description in REHEARSAL.items():
        scenario = server.scenarios[case_id]
        cases.append(f"""<li class="panel pad rehearsal-case"><div>
          <h2>{h(scenario["label"])}</h2><p>{h(description)}</p></div>
          <a class="button" href="/rehearsal/{case_id}" aria-label="{h('Open ' + scenario['label'])}">Open case →</a></li>""")
    body += f'<ol class="rehearsal-list">{"".join(cases)}</ol>'
    return surface("Course cases", "rehearsal", body)


def rehearsal_runs(server, case_id, stage="sources"):
    return [(article, server.intake.latest_article_run(article, server.registry_v2))
            for article in rehearsal_articles(case_id, stage)]


def rehearsal_form(server, path, stage, label):
    return f"""<form action="{h(path)}" method="post">
      <input type="hidden" name="token" value="{h(server.token)}">
      <input type="hidden" name="stage" value="{h(stage)}">
      <button class="button primary" type="submit" data-busy="Processing…">{h(label)}</button></form>"""


def rehearsal_documents(items, path):
    rows = []
    for article, run in items:
        title = article.headline or article.source_name
        if not run:
            rows.append(f"<tr><td>{h(title)}<small>{h(article.source_name)}</small></td><td>Ready to load</td></tr>")
            continue
        url = run_url(run["id"], back=path)
        if run["status"] == "completed":
            events = (
                f'<a href="{h(run_url(run["id"], e["observation_id"], path))}">{h(event_name(e))}</a>'
                + (" · identity unresolved" if not e["borrower_id"] else "")
                for e in run["events"]
            )
            result = "<br>".join(events)
            if not result:
                ambiguous = max((len(e["candidates"]) for e in run["entities"] if e["status"] == "ambiguous"), default=0)
                result = f"Identity unresolved · {ambiguous} possible borrowers" if ambiguous else "No event extracted"
        else:
            result = chip("Processing failed", "warning") if run["status"] == "failed" else chip("Processing", "info")
        rows.append(f'<tr><td><a href="{h(url)}">{h(title)}</a><small>{h(article.source_name)}</small></td><td>{result}</td></tr>')
    return table(("Publication", "Result"), rows, "Replayed publications")


def rehearsal_page(server, case_id):
    path = "/rehearsal/" + case_id
    title = server.scenarios[case_id]["label"]
    sources = rehearsal_runs(server, case_id)
    ready = all(run and run["status"] == "completed" for _, run in sources)
    load = "Load anonymous report" if case_id == "failure" else "Load publications" if case_id == "hard" else "Load court notice"
    action = rehearsal_form(server, path, "sources", load) if not ready else ""
    back = '<a class="back quiet-link" href="/rehearsal">← All three cases</a>'
    body = back + heading(title, REHEARSAL[case_id], action)
    body += f'<section class="panel">{rehearsal_documents(sources, path)}</section>'
    if case_id == "hard":
        body += '<p class="notice">NewsHub republishes the Retail &amp; Food Journal report. Both source records are available here.</p>'
    if case_id == "failure" and ready:
        followup = rehearsal_runs(server, case_id, "followup")
        followup_ready = all(run and run["status"] == "completed" for _, run in followup)
        reveal = "" if followup_ready else rehearsal_form(server, path, "followup", "Add inspector’s reply")
        followup_table = rehearsal_documents(followup, path) if any(run for _, run in followup) else ""
        body += f"""<section class="panel rehearsal-followup">
            <div class="panel-toolbar"><h2>Inspector’s reply</h2>{reveal}</div>
            {followup_table}</section>"""
    return surface(title, "rehearsal", body)


def get_page(handler, path, params):
    server = handler.server
    if path == "/":
        return handler.send(200, queue_page(server, params))
    if path == "/intake":
        example = params.get("example")
        can_load_example = getattr(server, "demo_registry", True) and example in {"report", "denial"}
        values = example_article(server, example) if can_load_example else None
        return handler.send(200, intake_page(server, values))
    if path == "/monitoring":
        return handler.send(200, monitoring_page(server, params))
    if path == "/sources":
        return handler.send(303, "", location="/monitoring")
    if path == "/rehearsal":
        return handler.send(200, rehearsal_index(server))
    if rehearsal := REHEARSAL_CASE.fullmatch(path):
        if getattr(server, "demo_registry", True):
            return handler.send(200, rehearsal_page(server, rehearsal[1]))
        return handler.send(404, rehearsal_index(server))
    if path == "/borrowers":
        return handler.send(200, borrowers_page(server, params))
    match = re.fullmatch(r"/evidence/([0-9a-f]{32})(?:/(e[1-9][0-9]{0,2}))?", path)
    borrower_path = re.fullmatch(r"/borrowers/([a-zA-Z0-9_-]{1,80})", path)
    try:
        if match:
            return handler.send(200, evidence_page(server, server.intake.result(match[1]), match[2], params.get("back", "")))
        if borrower_path:
            return handler.send(200, borrowers_page(server, params, borrower_path[1]))
    except ValueError:
        return handler.send(404, surface("Record unavailable", "queue", empty("Record unavailable", "Return to the queue to select another record.", '<a href="/" class="button">Risk Queue</a>')))
    return None


def post_page(handler, path, fields):
    server = handler.server
    if rehearsal := REHEARSAL_CASE.fullmatch(path):
        case_id, stage = rehearsal[1], fields.get("stage")
        if not getattr(server, "demo_registry", True):
            return handler.send(404, rehearsal_index(server))
        if stage != "sources" and (case_id != "failure" or stage != "followup"):
            return handler.send(400, "Invalid course replay stage.", "text/plain")
        if stage == "followup" and not all(run and run["status"] == "completed" for _, run in rehearsal_runs(server, case_id)):
            return handler.send(409, rehearsal_page(server, case_id))
        for article in rehearsal_articles(case_id, stage):
            process_article(server.intake, server.registry_v2, article, retry_failed=True)
        return handler.send(303, "", location=path)
    if path == "/sources/check":
        if poller := getattr(server, "poller", None):
            poller.trigger()
        return handler.send(303, "", location="/monitoring")
    if path == "/intake":
        data = {k: fields[k] for k in ("headline", "body", "source_name", "source_type", "published_at", "url") if k in fields}
        try:
            article = Article.from_mapping(data)
        except ValueError as exc:
            return handler.send(422, intake_page(server, data, str(exc)))
        run = process_article(server.intake, server.registry_v2, article)
        obs = run["events"]
        return handler.send(303, "", location=run_url(run["id"], obs[0]["observation_id"] if len(obs) == 1 else ""))
    match = re.fullmatch(r"/evidence/([0-9a-f]{32})/(e[1-9][0-9]{0,2})/review", path)
    if match:
        run_id, event_id = match.groups()
        try:
            result = server.intake.result(run_id)
            if result["status"] != "completed" or not any(e["observation_id"] == event_id for e in result["events"]):
                raise ValueError
        except ValueError:
            return handler.send(404, surface("Record unavailable", "queue", empty("Record unavailable", "Select an event from the queue.")))
        back = fields.get("back", "")
        try:
            server.reviews.append(run_id, event_id, fields.get("expected", ""), fields.get("analyst", ""),
                                  fields.get("action", ""), fields.get("note", ""))
        except ValueError as exc:
            return handler.send(422, evidence_page(server, result, event_id, back, str(exc)))
        return handler.send(303, "", location=run_url(run_id, event_id, back) + "#review")
    return None
