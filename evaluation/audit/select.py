"""Select the August audit sample by a fixed rule, before labelling.

Two questions the recall tables cannot answer:
1. Precision of the alert lane: of the cases release 2.0 alerts on, how many are material events
   about the right borrower? Every one of its 82 August alert cases is audited (first alerting report).
2. What hides in the archive: of the reports release 2.0 archives, how many are material? A fixed
   pseudo-random sample of 60 archived reports with text is audited: the 60 lowest
   sha256("archive-audit-v1|" + mention_id) values. This previews the March audit's archive sample.

Both groups go to the labellers mixed in one list ordered by a hash, with no route, reason or group
shown, so a label cannot lean on what the system did. strata.csv, which says which group each
report came from, stays out of the labelling packet.

    python3 evaluation/audit/select.py --out evidence/audit
"""
import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "operations"))
import engine  # noqa: E402
import store  # noqa: E402
from replay import pilot_rows  # noqa: E402

SEED = "archive-audit-v1"
ARCHIVE_SAMPLE = 60
FIELDS = ["mention_id", "timestamp", "source_type", "source_name", "headline", "snippet",
          "matched_borrower_id", "match_confidence"]


def order(mention_id):
    return hashlib.sha256(f"{SEED}|{mention_id}".encode()).hexdigest()


def check_release():
    """The sample is defined by release 2.0's routing, so refuse to run on any other code."""
    pins = json.loads((ROOT / "operations" / "hashes.json").read_text(encoding="utf-8"))
    for name, sha in {**pins["inputs"], **pins["releases"]["2.0"]}.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != sha:
            raise SystemExit(f"{name} differs from release 2.0; the audit sample is defined by that release.")


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--out", type=Path, default=ROOT / "evidence" / "audit")
    args = cli.parse_args()
    check_release()
    borrowers = store.registry()
    rows, _ = pilot_rows(borrowers)
    source = {r["mention_id"]: r for r in rows}
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(store.SCHEMA)
    for row in rows:
        store.ingest(db, row, borrowers.get(row["matched_borrower_id"], {}), rules=engine)
    alerts = db.execute("""SELECT m.case_id, m.mention_id FROM mentions m JOIN cases c ON c.id=m.case_id
                           WHERE c.route='alert' AND m.route='alert' ORDER BY m.case_id, m.source_at, m.mention_id""")
    first = {}
    for r in alerts:
        first.setdefault(r["case_id"], r["mention_id"])
    archived = [r["mention_id"] for r in db.execute("""SELECT m.mention_id FROM mentions m JOIN cases c
                ON c.id=m.case_id WHERE c.route='dismiss'""")
                if (source[r["mention_id"]]["headline"] or source[r["mention_id"]]["snippet"])
                and source[r["mention_id"]]["matched_borrower_id"] in borrowers]
    sample = sorted(archived, key=order)[:ARCHIVE_SAMPLE]
    strata = [{"mention_id": m, "stratum": "alert", "case_id": c} for c, m in first.items()]
    strata += [{"mention_id": m, "stratum": "archive", "case_id": ""} for m in sample]
    strata.sort(key=lambda r: order(r["mention_id"]))
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "mentions.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows({k: source[r["mention_id"]][k] for k in FIELDS} for r in strata)
    with (args.out / "strata.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["mention_id", "stratum", "case_id"], lineterminator="\n")
        writer.writeheader()
        writer.writerows(strata)
    selection = {"release": engine.MODEL_VERSION, "window": ["2026-08-03", "2026-08-30"], "seed": SEED,
                 "alert_cases": len(first), "archived_reports_with_text": len(archived),
                 "archive_sample": len(sample), "total": len(strata)}
    (args.out / "selection.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(selection))


if __name__ == "__main__":
    main()
