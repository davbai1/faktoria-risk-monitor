"""Summarise the released event traces and compare them to the historical manual log."""
import argparse
import csv
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ROUTES = ("automatic_alert", "review_only", "archive_only")


def read_csv(path):
    with path.open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def trace_routes(cohort):
    events = read_csv(REPO / "results" / f"{cohort}-events.csv")
    mentions_by_event = defaultdict(list)
    for row in read_csv(REPO / "results" / f"{cohort}-mentions.csv"):
        if row["gold_material"] == "1":
            mentions_by_event[row["event_id"]].append(row)

    routes = {}
    for event in events:
        event_id = event["event_id"]
        mentions = mentions_by_event[event_id]
        if set(event["source_mentions"].split()) != {r["mention_id"] for r in mentions}:
            raise ValueError(f"{event_id}: published event and mention tables disagree")

        first = datetime.fromisoformat(event["first_public_in_sample"])
        times = [datetime.fromisoformat(r["timestamp"]) for r in mentions]
        if first != min(times):
            raise ValueError(f"{event_id}: first publication differs between tables")

        eligible = [
            r for r, ts in zip(mentions, times)
            if r["predicted_borrower"] == event["borrower_id"] == r["gold_borrower"]
            and first <= ts <= first + timedelta(hours=48)
        ]
        observed = {r["predicted_route"] for r in eligible}
        if "alert" in observed:
            timely_cases = {r["case_id"] for r in eligible if r["predicted_route"] == "alert"}
            if event["within_48h"] != "1" or event["credited_alert_case"] not in timely_cases:
                raise ValueError(f"{event_id}: timely candidate lacks an independently credited card")
            route = "automatic_alert"
        elif "review" in observed:
            route = "review_only"
        elif observed == {"dismiss"}:
            route = "archive_only"
        else:
            raise ValueError(f"{event_id}: no classified mention about the borrower within 48 hours")
        if (route == "automatic_alert") != (event["within_48h"] == "1"):
            raise ValueError(f"{event_id}: diagnostic disagrees with primary score")
        if event_id in routes:
            raise ValueError(f"{event_id}: duplicate material event")
        routes[event_id] = route
    if routes.keys() != mentions_by_event.keys():
        raise ValueError(f"{cohort}: inconsistent event identifiers")
    return routes


def compare_history(pilot):
    historical = read_csv(REPO / "operations/results/historical-timing.csv")
    if len(historical) != len(pilot) or {r["event_id"] for r in historical} != pilot.keys():
        raise ValueError("Historical timing must cover every known material pilot event once")
    groups = defaultdict(list)
    for record in historical:
        event_id = record["event_id"]
        if record["excluded_reason"]:
            outcome = ("excluded", "", "", record["excluded_reason"])
        else:
            flag = record["timely_48h"]
            if flag not in {"0", "1"}:
                raise ValueError(f"{event_id}: historical deadline result missing")
            automatic = int(pilot[event_id] == "automatic_alert")
            outcome = ("eligible", automatic, int(flag), "")
        groups[outcome].append(event_id)

    included = sum(len(ids) for key, ids in groups.items() if key[0] == "eligible")
    rows = []
    for (status, alert, signed, reason), ids in sorted(groups.items()):
        rows.append({"eligibility": status, "automatic_alert_within_48h": alert,
                     "historical_affirmative_assessment_within_48h": signed, "events": len(ids),
                     "eligible_denominator": included, "known_pilot_events": len(pilot),
                     "event_ids": " ".join(sorted(ids)), "exclusion_reason": reason})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Directory for the two diagnostic tables")
    destination = parser.parse_args().out
    destination.mkdir(parents=True, exist_ok=True)
    breakdown = []
    routes = {cohort: trace_routes(cohort) for cohort in ("frozen", "pilot")}
    for cohort, assignments in routes.items():
        for route in ROUTES:
            ids = sorted(event for event, assigned in assignments.items() if assigned == route)
            breakdown.append({"cohort": cohort, "best_route_within_48h": route, "events": len(ids),
                              "known_material_events": len(assignments), "event_ids": " ".join(ids)})
    write_csv(destination / "routing-breakdown.csv", breakdown)
    write_csv(destination / "paired-historical.csv", compare_history(routes["pilot"]))


if __name__ == "__main__":
    main()
