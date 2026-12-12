"""Run the pilot-window input through a released application and summarise the historical log separately.

`--release 1.1` reproduces operations/results (the workload measurement shown on the deck: 514 cases).
`--release 2.0` replays the same feed with the current rules into operations/results-2.0.
"""

import argparse
import csv
import gzip
import hashlib
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
import engine
import engine_v1
import store
from prepare import END, START, local_time

RELEASES = {"2.0": (engine, "engine.py"), "1.1": (engine_v1, "engine_v1.py")}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def pilot_rows(borrowers):
    source_counts = json.loads(
        (HERE / "source-counts.json").read_text(encoding="utf-8")
    )
    quality = Counter(
        {
            k: 0
            for k in (
                "identical_duplicate_rows",
                "day_first_dates",
                "missing_borrower",
                "unknown_borrower",
                "inactive_borrower",
                "empty_headline",
                "empty_snippet",
                "empty_text",
                "percent_sign_confidence",
                "bare_percent_scale_confidence",
                "assignable_with_text",
            )
        }
    )
    unique = {}
    with gzip.open(
        HERE / "august-raw.csv.gz", "rt", newline="", encoding="utf-8"
    ) as file:
        for row in csv.DictReader(file):
            mid = row["mention_id"]
            if not mid:
                raise ValueError("Missing source ID")
            if mid in unique:
                if row != unique[mid]:
                    raise ValueError(f"Conflicting duplicate {mid}")
                quality["identical_duplicate_rows"] += 1
                continue
            unique[mid] = row
    for row in unique.values():
        ts = row["timestamp"]
        when = local_time(ts)
        day = when.date().isoformat()
        if not START <= day <= END:
            raise ValueError(f"Unexpected publication date: {day}")
        row["timestamp"] = when.isoformat(sep=" ", timespec="seconds")
        quality["day_first_dates"] += int("/" in ts)
        borrower = borrowers.get(row["matched_borrower_id"])
        active = False
        if not row["matched_borrower_id"]:
            quality["missing_borrower"] += 1
        elif not borrower:
            quality["unknown_borrower"] += 1
        else:
            active = borrower["active_from"] <= day <= (borrower["active_to"] or "9999")
            quality["inactive_borrower"] += int(not active)
        empty = not (row["headline"] or row["snippet"])
        quality["empty_headline"] += int(not row["headline"])
        quality["empty_snippet"] += int(not row["snippet"])
        quality["empty_text"] += int(empty)
        quality["assignable_with_text"] += int(active and not empty)
        score = row["match_confidence"]
        quality["percent_sign_confidence"] += int("%" in score)
        quality["bare_percent_scale_confidence"] += int(
            "%" not in score and float(score or 0) > 1
        )
    if (
        len(unique) + quality["identical_duplicate_rows"]
        != source_counts["window_raw_rows"]
    ):
        raise ValueError("Raw snapshot count mismatch")
    return sorted(unique.values(), key=lambda x: (x["timestamp"], x["mention_id"])), {
        **source_counts,
        **quality,
        "all_unique_replayed": len(unique),
    }


def volume(out, release="2.0"):
    rules, engine_file = RELEASES[release]
    borrowers = store.registry()
    rows, quality = pilot_rows(borrowers)
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(store.SCHEMA)
    with db:
        for row in rows:
            store.ingest(db, row, borrowers.get(row["matched_borrower_id"], {}), rules=rules)
    final_routes = dict(db.execute("SELECT route,count(*) FROM cases GROUP BY route"))
    mention_routes = dict(
        db.execute("SELECT route,count(*) FROM mentions GROUP BY route")
    )
    # First action and first alert can occur on different days for a promoted card.
    daily = defaultdict(Counter)
    promotions = 0
    for card in db.execute("""SELECT c.id,c.borrower_id,
        min(CASE WHEN m.route IN ('alert','review') THEN m.source_at END) first_work,
        min(CASE WHEN m.route='review' THEN m.source_at END) first_review,
        min(CASE WHEN m.route='alert' THEN m.source_at END) first_alert
        FROM cases c JOIN mentions m ON c.id=m.case_id GROUP BY c.id"""):
        if not card["first_work"]:
            continue
        analyst = borrowers[card["borrower_id"]]["analyst_id"]
        work = card["first_work"][:10]
        daily[(work, analyst)]["new_actionable"] += 1
        if card["first_alert"]:
            daily[(card["first_alert"][:10], analyst)]["first_alert"] += 1
        if card["first_review"] and (
            not card["first_alert"] or card["first_review"] < card["first_alert"]
        ):
            daily[(card["first_review"][:10], analyst)]["new_review"] += 1
            promotions += int(bool(card["first_alert"]))
    analysts = sorted({r["analyst_id"] for r in borrowers.values()})
    start, end = date.fromisoformat(START), date.fromisoformat(END)
    table = []
    for i in range((end - start).days + 1):
        d = start + timedelta(days=i)
        for analyst in analysts:
            n = daily[(d.isoformat(), analyst)]
            table.append(
                dict(
                    day=d.isoformat(),
                    analyst_id=analyst,
                    working_day=int(d.weekday() < 5),
                    first_alert=n["first_alert"],
                    new_review=n["new_review"],
                    new_actionable=n["new_actionable"],
                    notifications=n["first_alert"] + n["new_review"],
                )
            )
    db.close()
    write_csv(out / "daily-load.csv", table)

    def metric(column):
        peak = max(r[column] for r in table)
        total = sum(r[column] for r in table)
        return {
            "total": total,
            "mean_calendar_analyst_day": total / len(table),
            "mean_weekday_analyst_day": sum(
                r[column] for r in table if r["working_day"]
            )
            / sum(r["working_day"] for r in table),
            "peak": peak,
            "peak_days": [
                [r["day"], r["analyst_id"]] for r in table if r[column] == peak
            ],
            "analyst_days_over_30": sum(r[column] > 30 for r in table),
            "analyst_days_over_6": sum(r[column] > 6 for r in table),
        }

    return {
        "window": [START, END],
        "analyst_days": len(table),
        "working_analyst_days": sum(r["working_day"] for r in table),
        "model": rules.MODEL_VERSION,
        "engine_sha256": digest(ROOT / engine_file),
        "input_quality": quality,
        "mention_routes": mention_routes,
        "final_unique_cards_by_route": final_routes,
        "review_cards_promoted_to_alert": promotions,
        "daily": {
            c: metric(c)
            for c in ("first_alert", "new_review", "new_actionable", "notifications")
        },
    }


def historic(out):
    pilot = ROOT / "evidence" / "pilot"
    gold = {r["mention_id"]: r for r in store.read_csv(pilot / "gold.csv")}
    mentions = {r["mention_id"]: r for r in store.read_csv(pilot / "mentions.csv")}
    log = {
        r["mention_id"]: r
        for r in store.read_csv(pilot / "provenance.csv")
        if r["case_assessment_id"]
    }
    actors = {r["entry_id"]: r for r in store.read_csv(HERE / "historical-actors.csv")}
    groups = defaultdict(list)
    for mid, label in gold.items():
        if label["material"] == "1":
            groups[label["event_id"]].append(mid)
    decisions = []
    for ev, mids in sorted(groups.items()):
        first = min(local_time(mentions[mid]["timestamp"]) for mid in mids)
        eligible = []
        issue = ""
        observations = []
        for mid in mids:
            if mid not in log:
                continue
            a = log[mid]
            entry = a["case_assessment_id"]
            actor = actors[entry]
            time = local_time(a["logged_at"])
            if (
                actor["mention_id"] != mid
                or not actor["analyst_id"]
                or a["logged_borrower_id"] != gold[mid]["borrower_id"]
                or not time
                or time < local_time(mentions[mid]["timestamp"])
            ):
                issue = "invalid linkage, actor, or timestamp"
                break
            observations.append(entry)
            if a["logged_material"].strip().lower() not in ("yes", "y", "1"):
                issue = "conflicting historical materiality"
                continue
            eligible.append((time, entry, actor["analyst_id"]))
        if not eligible and not issue:
            issue = "no dated affirmative entry"
        signed_at, entry, actor = min(eligible) if eligible else (None, "", "")
        delay = (signed_at - first).total_seconds() / 3600 if signed_at else None
        decisions.append(
            dict(
                event_id=ev,
                first_in_sample=first.isoformat(sep=" "),
                historical_entries=" ".join(sorted(observations)),
                first_affirmative_entry=entry,
                analyst_id=actor,
                first_affirmative_at=signed_at.isoformat(sep=" ") if signed_at else "",
                hours_to_affirmative=round(delay, 2) if delay is not None else "",
                excluded_reason=issue,
                timely_48h="" if issue else int(delay <= 48),
            )
        )
    write_csv(out / "historical-timing.csv", decisions)
    used = [r for r in decisions if not r["excluded_reason"]]
    return {
        "adjudicated_material_events": len(decisions),
        "unambiguous_historically_logged_events": len(used),
        "timely_48h": sum(r["timely_48h"] for r in used),
        "excluded": dict(
            Counter(r["excluded_reason"] for r in decisions if r["excluded_reason"])
        ),
    }


def run(out, release="2.0"):
    pins = json.loads((HERE / "hashes.json").read_text(encoding="utf-8"))
    for path, sha in {**pins["inputs"], **pins["releases"][release]}.items():
        if digest(ROOT / path) != sha:
            raise ValueError(f"Pinned file differs: {path}")
    out.mkdir(parents=True, exist_ok=True)
    summary = volume(out, release)
    summary["historical_assessment"] = historic(out)
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--release", choices=sorted(RELEASES), default="2.0")
    args = cli.parse_args()
    run(args.out, args.release)
