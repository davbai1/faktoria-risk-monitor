"""Select the May holdout from the original course pack by a fixed rule, before any labelling.

Rule, written down before labelling and before scoring:
- Window: mentions first visible from 11 to 31 May 2026, local time. No earlier split uses these dates
  (dev ends 10 May, frozen starts 1 June); only the demo's authored or unchanged records fall inside
  and are excluded by ID.
- Take every assessment-log entry whose mention is in the raw feed and inside the window, where the
  logged borrower equals the feed's matched borrower and that borrower is active on the publication day.
- No hand-picking and no sampling: every eligible entry enters the holdout once.
- Exclude mention IDs already used by the dev, demo, frozen or pilot splits.

This script reads only the course pack and the existing split inputs. It does not import the rules,
the store or the scorer. Labels are made afterwards, blind to the rules, and frozen before scoring.

    python3 evaluation/holdout/select.py /path/to/case-03-faktoria-data --out evidence/holdout
"""
import argparse
import csv
import gzip
import hashlib
import json
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "evidence"
START, END = "2026-05-11", "2026-05-31"
FIELDS = ["mention_id", "timestamp", "source_type", "source_name", "headline", "snippet",
          "matched_borrower_id", "match_confidence"]


def local_time(value):
    if not value:
        return None
    if "/" in value:
        return datetime.strptime(value, "%d/%m/%Y %H:%M")
    return datetime.fromisoformat(value)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(pack, out):
    manifest = json.loads((EVIDENCE / "manifest.json").read_text(encoding="utf-8"))
    for name in ("mentions.csv.gz", "assessments.csv", "borrowers.csv", "taxonomy.md", "README.md"):
        if sha(pack / name) != manifest["upstream"]["case-03-faktoria-data/" + name]["sha256"]:
            raise ValueError(f"Course pack file differs from the evidence manifest: {name}")
    with gzip.open(pack / "mentions.csv.gz", "rt", newline="", encoding="utf-8") as file:
        mentions = {r["mention_id"]: r for r in csv.DictReader(file)}
    with (pack / "assessments.csv").open(newline="", encoding="utf-8") as file:
        entries = list(csv.DictReader(file))
    with (EVIDENCE / "borrowers.csv").open(newline="", encoding="utf-8") as file:
        registry = {r["borrower_id"]: r for r in csv.DictReader(file)}
    used = set()
    for split in ("dev", "demo", "frozen", "pilot"):
        with (EVIDENCE / split / "mentions.csv").open(newline="", encoding="utf-8") as file:
            used |= {r["mention_id"] for r in csv.DictReader(file)}

    counts, chosen, provenance = Counter(), {}, []
    for entry in entries:
        mention = mentions.get(entry["mention_id"])
        if mention is None:
            continue
        when = local_time(mention["timestamp"])
        if when is None or not START <= when.date().isoformat() <= END:
            continue
        counts["log_entries_in_window"] += 1
        day = when.date().isoformat()
        borrower = registry.get(entry["borrower_id"])
        if entry["mention_id"] in used:
            counts["excluded_used_by_earlier_split"] += 1
        elif entry["borrower_id"] != mention["matched_borrower_id"]:
            counts["excluded_logged_borrower_differs"] += 1
        elif borrower is None or not borrower["active_from"] <= day <= (borrower["active_to"] or "9999-12-31"):
            counts["excluded_borrower_not_active"] += 1
        elif entry["mention_id"] in chosen:
            counts["excluded_second_log_entry"] += 1
        else:
            chosen[entry["mention_id"]] = {**{k: mention[k] for k in FIELDS},
                                           "timestamp": when.isoformat(sep=" ", timespec="seconds")}
            provenance.append({"mention_id": entry["mention_id"], "case_assessment_id": entry["entry_id"],
                               "logged_borrower_id": entry["borrower_id"], "logged_analyst_id": entry["analyst_id"],
                               "logged_at": entry["assessed_at"], "logged_material": entry["material"],
                               "logged_type": entry["event_type"], "logged_action": entry["action"],
                               "logged_note": entry["note"]})
    rows = sorted(chosen.values(), key=lambda r: (r["timestamp"], r["mention_id"]))
    provenance.sort(key=lambda r: r["mention_id"])
    out.mkdir(parents=True, exist_ok=True)
    for name, data, fields in (("mentions.csv", rows, FIELDS), ("provenance.csv", provenance, list(provenance[0]))):
        with (out / name).open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=fields, lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)
    selection = {"window": [START, END], "rule": __doc__.split("Rule, written down before labelling and before scoring:")[1]
                 .split("This script")[0].strip(), "selected_mentions": len(rows), "counts": dict(sorted(counts.items())),
                 "upstream": {name: sha(pack / name) for name in ("mentions.csv.gz", "assessments.csv")},
                 "hw4_manual_review_exclusion": "not applied: data-03-bairamkulov.csv is not in this checkout; "
                                                "none of its items were used to write release 2.0"}
    (out / "selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: selection[k] for k in ("selected_mentions", "counts")}, indent=2))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("casepack", type=Path)
    cli.add_argument("--out", type=Path, default=EVIDENCE / "holdout")
    args = cli.parse_args()
    run(args.casepack, args.out)
