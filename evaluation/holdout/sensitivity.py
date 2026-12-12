"""Pre-registered sensitivity result for the May holdout.

Drops the reports listed in evidence/holdout/sensitivity.json (fixed before the first score) from
a scored holdout run and recomputes recall with the same rules as evaluation/score.py: an event
counts if one of its remaining reports raised an alert for the right borrower within 48 hours of
its first remaining report. Routes come from the primary run; nothing is re-routed.

    python3 evaluation/holdout/sensitivity.py --results results/holdout --out results/holdout
"""
import argparse
import csv
import json
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "evaluation"))
from score import unique_credits  # noqa: E402


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--results", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    dropped = set(json.loads((ROOT / "evidence" / "holdout" / "sensitivity.json").read_text())["excluded_mentions"])
    with (args.results / "holdout-mentions.csv").open(newline="", encoding="utf-8") as file:
        rows = [r for r in csv.DictReader(file) if r["mention_id"] not in dropped]
    groups = defaultdict(list)
    for row in rows:
        if row["gold_material"] == "1":
            groups[row["event_id"]].append(row)
    eligible = defaultdict(dict)
    for event, items in groups.items():
        first = min(datetime.fromisoformat(r["timestamp"]) for r in items)
        for r in items:
            hours = (datetime.fromisoformat(r["timestamp"]) - first).total_seconds() / 3600
            if r["predicted_route"] == "alert" and r["predicted_borrower"] == r["gold_borrower"] and hours <= 48:
                eligible[event].setdefault(r["case_id"], round(hours, 2))
    matched = unique_credits(eligible)
    result = {"dropped_reports": sorted(dropped), "reports": len(rows), "material_events": len(groups),
              "detected": len(matched), "recall": len(matched) / len(groups),
              "missed_events": sorted(set(groups) - set(matched)),
              "nonmaterial_reports": sum(r["gold_material"] == "0" for r in rows),
              "alerts_on_nonmaterial_reports": sum(r["gold_material"] == "0" and r["predicted_route"] == "alert" for r in rows)}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "sensitivity.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"sensitivity: {result['detected']}/{result['material_events']} = {result['recall']:.1%}")


if __name__ == "__main__":
    main()
