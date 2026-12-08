"""Course replay packets for V2. All readings and the inspector's reply are fictional."""
import re
from datetime import datetime, timedelta, timezone

import store as course

from .contracts import Article


def replay_time(value):
    """The CSV uses a source-local clock without an offset. Use UTC as the fictional replay zone."""
    stamp = datetime.fromisoformat(value)
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def court_reading(row):
    fields = re.fullmatch(
        r"([^.]+)\. Claimant: ([^.]+)\. Defendant: ([^.]+)\. Subject: recovery of loan debt, "
        r"\$([\d,.]+)\. Filed ([\d-]+)\. Status: accepted for proceedings\.", row["snippet"])
    docket = re.match(r"Case ([\w/-]+):", row["headline"])
    if not fields or not docket:
        return ""
    authority, claimant, defendant, amount, filed = fields.groups()
    return (f"Rehearsal paraphrase of the court record\n"
            f"{claimant} sued {defendant} for USD {amount} on {filed} in Case {docket[1]}; Court: {authority}.")


def contract_reading(row):
    names = re.fullmatch(r"(.+) does not renew contract with (.+)", row["headline"])
    if not names:
        return ""
    customer, short_name = names.groups()
    company = short_name
    label = "Rehearsal paraphrase of the report"
    location = re.search(r"operates a distribution centre in ([^.]+)\.", row["snippet"])
    if location:
        city = location[1]
        matches = [r for r in course.registry().values() if r["city"].casefold() == city.casefold()
                   and r["name"].casefold().startswith(short_name.casefold() + " ")]
        if len(matches) == 1:
            company = f"{matches[0]['name']} ({city})"
            label = f"Rehearsal reading with a registry cross-check for the source name {short_name} in {city}"
    share = re.search(r"roughly (\d+(?:\.\d+)?)% of the company's shipments, according to market estimates", row["snippet"])
    qualification = f", a chain estimated to account for roughly {share[1]}% of shipments" if share else ""
    return f"{label}\n{company} lost its contract with {customer}{qualification}."


def inspector_followup(packet, anonymous):
    # The final sentence instructs the course analyst. It is not part of the inspector's evidence.
    note, _, _ = packet["analyst_note"].partition(" Record ")
    details = re.search(r"bakery is ([^,]+), TIN (\d+)\. Its night shift is owed ([^.]+) of wages\.", note)
    body = note
    if details:
        company, tin, duration = details.groups()
        body = (f"Rehearsal paraphrase of the simulated reply\n{company} (TIN {tin}) has wage arrears "
                f"for its night shift covering {duration}."
                f"\n\nOriginal simulated inspector reply\n{note}")
    return Article(headline="Simulated inspector follow-up on the Gribalenz bakery", body=body,
                   source_name="Simulated labour inspectorate", source_type="demo", source_id="course:simulated-inspector",
                   external_id="DEMO-INSPECTOR-01",
                   published_at=(replay_time(anonymous["timestamp"]) + timedelta(minutes=15)).isoformat())


def rehearsal_articles(scenario_id, stage="sources"):
    """Read a course stage without passing legacy borrower matches or analyst decisions to V2."""
    packet = course.fixtures().get(scenario_id)
    if packet is None or stage not in {"sources", "followup"} or (stage == "followup" and scenario_id != "failure"):
        raise ValueError("Unknown course scenario or stage.")
    rows = course.scenario_rows(packet)
    if stage == "followup":
        return (inspector_followup(packet, rows[0]),)

    articles = []
    for row in rows:
        reading = ""
        if scenario_id == "typical":
            reading = court_reading(row)
        elif scenario_id == "hard":
            reading = contract_reading(row)
        original = row["snippet"]
        body = f"{reading}\n\nOriginal source text\n{original}" if reading else original
        articles.append(Article(headline=row["headline"], body=body,
                                source_name=row["source_name"], source_type="demo",
                                source_id="course:" + row["source_name"], external_id=row["mention_id"],
                                published_at=replay_time(row["timestamp"]).isoformat()))
    return tuple(articles)
