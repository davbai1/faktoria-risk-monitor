"""Score a release on the frozen test and the August pilot through the product's intake path.

Release 2.0 (risk-rules/2.0.0, engine.py) is the current release. Release 1.1 (risk-rules/1.0.0,
engine_v1.py, byte-identical to the original locked engine) reproduces the first published score.
Both releases read the same frozen inputs and labels; the manifest digests prove they are unchanged.
"""
import argparse
import csv
import hashlib
import json
import sqlite3
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import engine
import engine_v1
import store

TARGET = 1.0
SPLITS = ("dev", "frozen", "pilot", "holdout")
# The May holdout was selected and labelled after release 2.0 was committed, blind to the rules,
# and frozen by this digest before it was scored for the first time.
HOLDOUT_DIGEST = "8dcf0621d461aff0343acd51028b144c15a895f0d18af9cbf99b9a44bbd236ee"
DATA_DIGEST = "cdbfe10ce12bb80eda43da668694a78643c21ea76b6f5da55a1ee89ff8c5ed0f"
# Code fingerprints per release. A changed file means a different release, not a rerun.
RELEASES = {
    "2.0": {"rules": engine, "files": {"engine.py": "52113bff7a3070debb1664c851c2a321912116de9c721f92cd074c44bda7031e", "store.py": "8182b2244f89d09c82175e9b1f006ebbc03f6b26dd138fb5b72727f725dc4197"}},
    "1.1": {"rules": engine_v1, "files": {"engine_v1.py": "7a6a9d1ad5ad6079359da254fd308fd41a67b82219c3c1dea696b8b090d099fb",
                                          "store.py": "8182b2244f89d09c82175e9b1f006ebbc03f6b26dd138fb5b72727f725dc4197"}},
}


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verified_manifest(release):
    path = ROOT / "evidence" / "manifest.json"
    if digest(path) != DATA_DIGEST:
        raise ValueError("Frozen evidence fingerprint mismatch.")
    for name, sha in RELEASES[release]["files"].items():
        if digest(ROOT / name) != sha:
            raise ValueError(f"Release {release} fingerprint mismatch: {name}")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for name, spec in manifest["files"].items():
        if digest(path.parent / name) != spec["sha256"]:
            raise ValueError(f"Evidence file changed: {name}")
    return manifest


def verified_holdout():
    path = ROOT / "evidence" / "holdout" / "manifest.json"
    if digest(path) != HOLDOUT_DIGEST:
        raise ValueError("Holdout fingerprint mismatch: evidence/holdout/manifest.json changed.")
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for name, spec in manifest["files"].items():
        if digest(path.parent / name) != spec["sha256"]:
            raise ValueError(f"Holdout file changed: {name}")
    return manifest


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def unique_credits(eligible):
    """Match at most one gold event to each alert card, preserving distinct detections."""
    owners = {}

    def place(event, seen):
        for case in sorted(eligible[event]):
            if case in seen:
                continue
            seen.add(case)
            if case not in owners or place(owners[case], seen):
                owners[case] = event
                return True
        return False

    for event in sorted(eligible):
        place(event, set())
    return {event: case for case, event in owners.items()}


def evaluate(split, destination, window, rules=engine, model=None):
    folder = ROOT / "evidence" / split
    mentions = sorted(store.read_csv(folder / "mentions.csv"), key=lambda row: (row["timestamp"], row["mention_id"]))
    gold = {r["mention_id"]: r for r in store.read_csv(folder / "gold.csv")}
    borrowers = store.registry()
    ids = [row["mention_id"] for row in mentions]
    if set(ids) != set(gold) or len(ids) != len(set(ids)):
        raise ValueError(f"{split} input and gold identifiers must agree and be unique")
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.executescript(store.SCHEMA)
    inputs, groups, alert_cases, daily = [], defaultdict(list), set(), Counter()
    for row in mentions:
        case_id = store.ingest(db, row, borrowers[row["matched_borrower_id"]], rules=rules, model=model)
        record = db.execute("""SELECT m.route,m.reason,c.borrower_id FROM mentions m JOIN cases c
                               ON c.id=m.case_id WHERE mention_id=?""", (row["mention_id"],)).fetchone()
        verdict = gold[row["mention_id"]]
        inp = {"mention_id": row["mention_id"], "timestamp": row["timestamp"], "case_id": case_id,
               "predicted_route": record["route"], "predicted_borrower": record["borrower_id"],
               "routing_reason": record["reason"], "event_id": verdict["event_id"], "gold_material": verdict["material"],
               "gold_borrower": verdict["borrower_id"], "gold_reason": verdict["reason"], "source": row["source_name"]}
        if inp["predicted_route"] == "alert" and case_id not in alert_cases:
            daily[(row["timestamp"][:10], borrowers[record["borrower_id"]]["analyst_id"])] += 1
            alert_cases.add(case_id)
        inputs.append(inp)
        if verdict["material"] == "1":
            if not verdict["event_id"]:
                raise ValueError("Material record missing event ID")
            groups[verdict["event_id"]].append(inp)
    db.close()
    eligible, first_at = defaultdict(dict), {}
    for event, rows in groups.items():
        first_at[event] = datetime.fromisoformat(rows[0]["timestamp"])
        for row in rows:
            hours = (datetime.fromisoformat(row["timestamp"]) - first_at[event]).total_seconds() / 3600
            if row["predicted_route"] == "alert" and row["predicted_borrower"] == row["gold_borrower"] and hours <= 48:
                eligible[event].setdefault(row["case_id"], round(hours, 2))

    matched = unique_credits(eligible)
    events = []
    for event, rows in sorted(groups.items()):
        case = matched.get(event)
        events.append({"event_id": event, "borrower_id": rows[0]["gold_borrower"], "first_public_in_sample": rows[0]["timestamp"],
                       "source_mentions": " ".join(r["mention_id"] for r in rows),
                       "observed_routes": " ".join(r["predicted_route"] for r in rows),
                       "credited_alert_case": case if case is not None else "", "within_48h": int(case is not None),
                       "hours_to_credited_alert": eligible[event][case] if case is not None else "",
                       "gold_reason": rows[0]["gold_reason"]})
    write_csv(destination / (split + "-mentions.csv"), inputs)
    write_csv(destination / (split + "-events.csv"), events)
    return {"period_start": window["start"], "period_end": window["end"], "mentions": len(inputs),
            "material_events": len(events), "detected": len(matched), "missed": len(events) - len(matched),
            "recall": len(matched) / len(events), "threshold": TARGET, "target_met": len(matched) == len(events),
            "alert_cases": len(alert_cases), "first_alerts_per_analyst_day_max_in_sample": max(daily.values(), default=0),
            "mentions_by_route": dict(Counter(r["predicted_route"] for r in inputs)),
            "nonmaterial_mentions": sum(r["gold_material"] == "0" for r in inputs),
            "alerts_on_nonmaterial_mentions": sum(r["gold_material"] == "0" and r["predicted_route"] == "alert" for r in inputs)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=[*SPLITS, "both"], default="both")
    parser.add_argument("--release", choices=sorted(RELEASES), default="2.0",
                        help="2.0 is the current release; 1.1 reproduces the first published score")
    parser.add_argument("--model", choices=("off", "cache", "ollama"), default="off",
                        help="Release 2.0 only: add the local model's checked proposals "
                             "(cache replays results/model-proposals.jsonl; ollama calls a local Ollama)")
    parser.add_argument("--out", type=Path, required=True, help="Output directory for reproduced results")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    manifest = verified_manifest(args.release)
    spec = RELEASES[args.release]
    model = None
    if args.model != "off":
        if args.release != "2.0":
            raise SystemExit("The model layer applies to release 2.0 only.")
        import model_layer
        try:
            model = model_layer.load(args.model)
        except (FileNotFoundError, ValueError) as error:
            raise SystemExit(str(error)) from None
    engine_file = next(iter(spec["files"]))
    stats = {"model_version": spec["rules"].MODEL_VERSION, "data_version": manifest["version"],
             "engine_sha256": hashlib.sha256((ROOT / engine_file).read_bytes()).hexdigest()}
    for split in (["frozen", "pilot"] if args.split == "both" else [args.split]):
        window = verified_holdout()["cohort"] if split == "holdout" else manifest["cohorts"][split]
        stats[split] = evaluate(split, args.out, window, spec["rules"], model)
        result = stats[split]
        print(f"{split}: {result['detected']}/{result['material_events']} = {result['recall']:.1%} (target {TARGET:.0%})")
    if model is not None:
        stats["model_layer"] = {**model.describe(), "model_layer_sha256": digest(ROOT / "model_layer.py")}
        if model.mode == "ollama" and model.counts["errors"]:
            raise SystemExit(f"Ollama did not answer {model.counts['errors']} request(s); no model result was recorded.")
        model.save(args.out / "model-proposals.jsonl")
        stats["model_layer"]["proposals_sha256"] = digest(args.out / "model-proposals.jsonl")
    (args.out / "scores.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
