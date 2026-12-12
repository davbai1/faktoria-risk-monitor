"""Server-rendered views; no remote fonts, scripts or services."""
from html import escape
from datetime import datetime, timedelta

import engine
from engine import EVENT_LABELS
from store import ACTIONS

def h(value):
    return escape(str(value), quote=True)


def date(value):
    return datetime.fromisoformat(value).strftime("%d %b %Y · %H:%M")


def chip(code):
    labels = {"alert": "Risk alert", "review": "Needs review", "dismiss": "Archived", "assessed": "Assessed",
              "reopened": "Reassessment due"}
    style = "review" if code == "reopened" else code
    return f'<span class="chip {h(style)}">{labels.get(code, h(code))}</span>'


def surface(title, body):
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport"
      content="width=device-width, initial-scale=1"><title>{h(title)} · Faktoria Risk Monitor</title>
      <link rel="stylesheet" href="/style.css"></head><body>
      <header class="mast"><div class="shell mast-inner"><a class="brand" href="/">
      <span class="mark" aria-hidden="true"><i></i><i></i><i></i></span>Faktoria
      <span class="divider"></span><span class="product">Risk Monitor</span></a>
      <span class="env"><b></b> Offline replay</span></div></header>
      <main class="shell">{body}</main></body></html>'''


def title(title, subtitle=""):
    return f'<div class="page-title"><h1>{h(title)}</h1><p>{h(subtitle)}</p></div>'


def matches(case, borrower, query):
    """Search the borrower, the event and every source text of a case."""
    text = " ".join((case["borrower_id"], borrower.get("name", ""), EVENT_LABELS[case["event_type"]],
                     case["texts"] if "texts" in case.keys() and case["texts"] else ""))
    return query.casefold() in text.casefold()


def home(cases, borrowers, scenarios, tab, query=""):
    counts = {"queue": 0, "archive": 0, "assessed": 0}
    visible = []
    for c in cases:
        key = "assessed" if c["state"] == "assessed" else ("archive" if c["route"] == "dismiss" else "queue")
        counts[key] += 1
        if key == tab and (not query or matches(c, borrowers.get(c["borrower_id"], {}), query)):
            visible.append(c)
    body = title("Analyst queue", "Public signals for the credit risk team")
    labels = {"queue": "Open cases", "archive": "Intake archive", "assessed": "Signed assessments"}
    tabs = "".join(f'<a href="/replay?view={key}" class="tab {"selected" if key == tab else ""}">{label} <span>{counts[key]}</span></a>'
                   for key, label in labels.items())
    tabs += (f'<form class="search" role="search" action="/replay"><input type="hidden" name="view" value="{h(tab)}">'
             f'<input name="q" value="{h(query)}" maxlength="160" aria-label="Search cases" '
             f'placeholder="Search borrower, event or source text"></form>')
    cards = []
    for c in visible:
        b = borrowers.get(c["borrower_id"], {})
        type_name = EVENT_LABELS[c["event_type"]]
        state = c["route"] if c["state"] == "open" else c["state"]
        deadline_label = "Initial deadline" if state == "reopened" else "Due"
        cards.append(f'''<a class="case-row" href="/case/{c['id']}"><div>
          <div class="eyebrow">{h(b.get("analyst_id",""))} · {h(c["borrower_id"])}</div>
          <h3>{h(b.get('name', c['borrower_id']))}</h3><span>{h(type_name)} · {c['sources']} source{'s' if c['sources'] != 1 else ''}</span>
          </div><div class="row-aside">{chip(state)}<small>{deadline_label} {date(c["deadline"])}</small></div></a>''')
    empty = {"queue": "Process a source packet to open the first case.",
             "archive": "Mentions screened out by the rules appear here for retrospective review.",
             "assessed": "Signed decisions appear here with the analyst’s note and audit history."}
    if query and not cards:
        empty[tab] = f"Nothing in {labels[tab].lower()} matches “{h(query)}”."
    case_list = "".join(cards) or f'<div class="empty"><h3>No {labels[tab].lower()}</h3><p>{empty[tab]}</p></div>'
    cards = []
    for key, s in scenarios.items():
        labels_kind = {"typical": "Typical case", "hard": "Hard case", "failure": "Recovery case"}
        cards.append(f'''<a class="packet" href="/input/{h(key)}"><span class="eyebrow">{labels_kind.get(key, h(key))}
          · {len(s["mention_ids"])} source{'s' if len(s["mention_ids"]) != 1 else ''}</span>
          <strong>{h(s['label'])}</strong><span class="packet-link">Inspect input <span aria-hidden="true">→</span></span></a>''')
    body += f'''<div class="workgrid"><section><nav class="tabs" aria-label="Case filters">{tabs}</nav>
      <div class="case-list">{case_list}</div></section><aside class="packets"><h2>Source replay</h2>
      <p>Inspect a packet, then run it through the monitoring rules.</p>{''.join(cards)}</aside></div>'''
    return surface("Analyst queue", body)


def card_source(item, classified=False):
    fields = '<div class="source-heading"><span class="eyebrow">' + h(item["source_type"].replace("_", " ")) + '</span>'
    fields += '<time>' + date(item["source_at"] if classified else item["timestamp"]) + '</time></div>'
    fields += '<h3>' + h(item["headline"] or item["source_name"]) + '</h3><p>' + h(item["snippet"]) + '</p>'
    fields += f'<div class="source-ref">{h(item["source_name"])} · {h(item["mention_id"])}</div>'
    if classified:
        # When the identity line already explains the namesakes, the reason would repeat it.
        explained = "share this name" in item["identity"] and "share this name" in item["reason"]
        text = item["identity"] if explained else f'{item["identity"]} {item["reason"]}'
        fields += f'<div class="finding">{chip(item["route"])} <span>{h(text)}</span></div>'
    return '<article class="source-card">' + fields + '</article>'


def intake(scenario, rows, borrower, token):
    n = len(rows)
    body = '<a class="back" href="/replay">← Demo replay</a>' + title(scenario["label"], "Incoming source packet")
    body += f'''<div class="workgrid"><section class="stack"><h2>Source evidence</h2>
       {''.join(card_source(r) for r in rows)}</section><aside class="panel"><h2>Feed candidate · not yet confirmed</h2>
       {registry_card(borrower)}<form method="post" action="/run/{h(scenario['id'])}">
       <input type="hidden" name="token" value="{h(token)}"><button>Process {n} source{'s' if n != 1 else ''} →</button></form></aside></div>'''
    return surface("Incoming source packet", body)


def registry_card(b):
    def pair(k, v):
        return f'<div><dt>{h(k)}</dt><dd>{h(v)}</dd></div>'
    name = b.get("name", "Unknown borrower")
    exposure = b.get("exposure_usd")
    facts = [("Borrower ID", b.get("borrower_id", "Unlisted")), ("Tax ID", b.get("tax_id", "—")),
             ("Location", ", ".join(filter(None, (b.get("city"), b.get("region")))) or "—"),
             ("Exposure", f"${float(exposure):,.0f}" if exposure else "—"), ("Owner", b.get("analyst_id", "—"))]
    return f'<h3>{h(name)}</h3><dl class="facts">{"".join(pair(k,v) for k,v in facts)}</dl>'


def identity_panel(c, rows, b):
    """Registry card, or, for a post archived because namesakes share the name, the open identity question."""
    open_namesake = (c["state"] != "assessed" and c["route"] == "dismiss"
                     and any("share this name" in r["identity"] for r in rows))
    if not open_namesake:
        return "<h2>Borrower registry</h2>" + registry_card(b)
    day = c["opened_at"][:10]
    registry = engine.default_registry()
    names = [x for x in registry.by_core.get(engine.core_name(b), [b])
             if engine.active(x, day) and x.get("industry") == b.get("industry")]
    items = "".join(f'<li><strong>{h(x["name"])}</strong> · {h(x["borrower_id"])} · {h(x.get("city", ""))}, '
                    f'{h(x.get("region", ""))}{" · feed candidate" if x["borrower_id"] == b.get("borrower_id") else ""}</li>'
                    for x in names)
    return (f'<h2>Identity not confirmed</h2><p>{len(names)} registry borrowers in this industry share this name, '
            'and the source gives no tax ID or site. Confirm a borrower only when a tax ID or site identifies it.</p>'
            f'<ul class="namesakes">{items}</ul><details><summary>Feed candidate</summary>{registry_card(b)}</details>')


def audit(rows):
    items = "".join(f'''<li><strong>{h(r["action"])}</strong><span>{h(r["actor"])} · {date(r["event_at"])}</span>
                <p>{h(r["detail"])}</p><small>Recorded {h(r["recorded_at"])} UTC · #{r['seq']}</small></li>''' for r in rows)
    return f'<section class="audit" id="audit"><h2>Audit history</h2><ol>{items}</ol></section>'


def case_detail(c, rows, logs, b, s, token, error="", flag=None):
    step = c["route"] if c["state"] == "open" else c["state"]
    name = b.get("name", c["borrower_id"])
    body = '<a class="back" href="/replay">← Demo replay</a>' + title(name, f'Case {c["id"]:04d} · {EVENT_LABELS[c["event_type"]]}'
                 + (" · identity not confirmed" if c["state"] != "assessed" and c["route"] == "dismiss"
                    and any("share this name" in r["identity"] for r in rows) else ""))
    signed = c["state"] == "assessed"
    status = h(ACTIONS.get(c["action"], "")) if signed else {
        "alert": "Check the evidence and sign an assessment.", "review": "Verify this signal before taking credit action.",
        "dismiss": "This mention was screened out. An analyst can recover it from the intake archive.",
        "reopened": "Review the new source and sign a follow-up assessment."
    }[step]
    deadline_label = "Initial assessment due" if step == "reopened" else "Assessment due"
    body += f'''<div class="statusline">{chip(step)}<strong>{status}</strong><span>
         {deadline_label} <time>{date(c["deadline"])}</time></span></div>'''
    evidence = f'<section class="stack"><h2>Source evidence <small>{len(rows)}</small></h2>' + ''.join(card_source(r, True) for r in rows) + '</section>'
    handoff = ''
    if s and s["id"] == "failure":
        handoff = f'''<details class="handoff"><summary>Open inspector follow-up</summary>
          <p>{h(s["analyst_note"])}</p></details>'''
    form = ''
    # In the recovery case the inspector's reply is the evidence, so it becomes the draft note.
    followup_note = s["analyst_note"] if s and s["id"] == "failure" else ""
    if not signed:
        options = ''.join(f'<option value="{h(k)}" {"selected" if k == c["event_type"] else ""}>{h(v)}</option>' for k,v in EVENT_LABELS.items())
        acts = ''.join(f'<option value="{h(k)}">{h(v)}</option>' for k,v in ACTIONS.items())
        latest_event = max((entry["event_at"] for entry in logs), default=c["last_source_at"])
        replay = (datetime.fromisoformat(max(c["last_source_at"], latest_event)) + timedelta(minutes=15)).isoformat(timespec="seconds")
        flag_notice = ("<p>The previous credit flag is still active. Signing <strong>Close, no action</strong> "
                       "clears that flag after you verify the borrower.</p>") if flag else ""
        form = f'''<section class="decision" id="decision"><h2>Record assessment</h2>
          {flag_notice}
          {('<p class="error" role="alert">'+h(error)+'</p>') if error else ''}
          <form method="post" action="/case/{c["id"]}/assess"><input type="hidden" name="token" value="{h(token)}">
          <input type="hidden" name="version" value="{c['version']}">
          <div class="form-grid"><label>Analyst<input required name="actor" maxlength="80" value="{h(b.get('analyst_id',''))}"></label>
          <label>Event type<select name="event_type">{options}</select></label></div>
          <div class="form-grid"><label>Action<select required name="action"><option value="">Select an action</option>{acts}</select></label>
          <label>Assessment time · replay clock<input type="datetime-local" step="1" name="replay_time" value="{h(replay)}" required></label></div>
          <label>Assessment note<textarea name="note" required minlength="3" maxlength="2000" rows="2"
             placeholder="Record the evidence behind your decision">{h(followup_note)}</textarea></label>
          <label class="check"><input type="checkbox" name="confirmed" value="yes"> I verified the borrower's identity.</label>
          <button>Sign assessment</button></form></section>'''
    receipt = ""
    has_followup = any(entry["action"] == "Reassessment requested" for entry in logs)
    if flag:
        lateness = "within 48 hours" if flag["assessed_at"] <= c["deadline"] else "after the 48-hour deadline"
        if has_followup:
            lateness = ("within the original 48-hour window" if flag["assessed_at"] <= c["deadline"]
                        else "after the original 48-hour deadline")
        receipt_title = "Previous credit flag in force" if step == "reopened" else "Credit flag recorded"
        receipt = (f'<section class="receipt"><h2>{receipt_title}</h2><p>{h(ACTIONS[flag["action"]])} · '
                   f'{h(flag["borrower_id"])} · {h(flag["actor"])}. Signed {date(flag["assessed_at"])}, {lateness}.</p>'
                   '<small>Stored in the local credit-system simulator.</small></section>')
    if has_followup:
        initial = next(entry for entry in reversed(logs) if entry["action"] in ACTIONS.values())
        timing = ("within 48 hours of the first publication" if initial["event_at"] <= c["deadline"]
                  else "more than 48 hours after the first publication")
        receipt += (f'<p>{h(initial["actor"])} signed the <strong>initial assessment</strong> '
                    f'({h(initial["action"])}) on {date(initial["event_at"])}, {timing}.</p>')
    body += f'''<div class="workgrid"><div>{evidence}{handoff}{form}{receipt}{audit(logs)}</div>
       <aside class="panel">{identity_panel(c, rows, b)}
       <div class="clock"><span class="eyebrow">48-hour clock</span><strong>First public source</strong>
       <span>{date(c["opened_at"])}</span><strong>Assessment deadline</strong><span>{date(c["deadline"])}</span>
       <small>Historical replay in source-local time.</small></div></aside></div>'''
    return surface("Borrower case", body)
