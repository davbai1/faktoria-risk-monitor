"""Build the blind labelling packet for a set of reports (used for the May holdout and the August audit).

The packet holds only what a labeller needs: the labelling protocol, the committee's draft taxonomy and,
for each report, its text, the candidate's registry card, active registry namesakes and the headlines of
earlier logged reports about the candidate (60 days, without the analysts' decisions). It holds no rule,
code, route, reason, group or analyst decision.

    python3 evaluation/labelling/packet.py evidence/holdout/mentions.csv /path/to/case-03-faktoria-data --out <dir>
"""
import argparse
import csv
import json
import re
import shutil
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SKIP = {"llc", "ltd", "jsc", "pjsc", "inc", "plc", "company", "co", "group", "the", "of", "trading", "house", "trade"}
CARD = ("borrower_id", "name", "tax_id", "industry", "region", "city", "exposure_usd", "active_from", "active_to", "status")


def key(name):
    words = [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in SKIP]
    return words[0] if words else ""


def parse(ts):
    return datetime.strptime(ts, "%d/%m/%Y %H:%M") if "/" in ts else datetime.fromisoformat(ts)


def build(mentions_csv, casepack, out):
    with (ROOT / "evidence" / "borrowers.csv").open(newline="", encoding="utf-8") as file:
        registry = list(csv.DictReader(file))
    by_id = {r["borrower_id"]: r for r in registry}
    with Path(mentions_csv).open(newline="", encoding="utf-8") as file:
        items = list(csv.DictReader(file))
    with (casepack / "assessments.csv").open(newline="", encoding="utf-8") as file:
        log = list(csv.DictReader(file))
    packet = []
    for m in items:
        b = by_id[m["matched_borrower_id"]]
        when = parse(m["timestamp"])
        day, k = when.date().isoformat(), key(b["name"])
        namesakes = [{f: x[f] for f in CARD} for x in registry if x["borrower_id"] != b["borrower_id"] and k
                     and key(x["name"]) == k and x["active_from"] <= day <= (x["active_to"] or "9999")][:12]
        history = sorted([{"time": e["mention_ts"], "source_type": e["source_type"], "headline": e["headline"]}
                          for e in log if e["borrower_id"] == b["borrower_id"] and e["mention_id"] != m["mention_id"]
                          and when - timedelta(days=60) <= parse(e["mention_ts"]) < when], key=lambda x: x["time"])
        packet.append({"mention_id": m["mention_id"], "timestamp": when.isoformat(sep=" "), "source_type": m["source_type"],
                       "source_name": m["source_name"], "headline": m["headline"], "snippet": m["snippet"],
                       "candidate_borrower": {f: b[f] for f in CARD}, "registry_namesakes_active_that_day": namesakes,
                       "earlier_reports_about_candidate_last_60_days": history})
    out.mkdir(parents=True, exist_ok=True)
    (out / "items.json").write_text(json.dumps(packet, indent=1, ensure_ascii=False), encoding="utf-8")
    shutil.copyfile(casepack / "taxonomy.md", out / "taxonomy.md")
    shutil.copyfile(ROOT / "evidence" / "holdout" / "labelling-protocol.md", out / "protocol.md")
    return len(packet)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("mentions_csv", type=Path)
    cli.add_argument("casepack", type=Path)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    print(build(args.mentions_csv, args.casepack, args.out), "items")
