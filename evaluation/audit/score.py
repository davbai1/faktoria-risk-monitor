"""Score the August audit: precision of release 2.0 alerts and material reports hiding in the archive.

Reads the frozen audit (evidence/audit, digest pinned below) and writes results/audit/audit.json and
results/audit/alerts.csv. Intervals are Wilson 95% intervals.

    python3 evaluation/audit/score.py --out results/audit
"""
import argparse
import csv
import hashlib
import json
from collections import Counter
from math import sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
AUDIT = ROOT / "evidence" / "audit"
MANIFEST_DIGEST = "0ed219ad61af45833a360c7a0a909b7202ea073ca9ae79b5b7fc4d0a704c8b6c"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wilson(k, n, z=1.959964):
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return [round(centre - half, 4), round(centre + half, 4)]


def rows(name):
    with (AUDIT / name).open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    if digest(AUDIT / "manifest.json") != MANIFEST_DIGEST:
        raise SystemExit("Audit fingerprint mismatch: evidence/audit/manifest.json changed.")
    manifest = json.loads((AUDIT / "manifest.json").read_text(encoding="utf-8"))
    for name, spec in manifest["files"].items():
        if digest(AUDIT / name) != spec["sha256"]:
            raise SystemExit(f"Audit file changed: {name}")
    selection = json.loads((AUDIT / "selection.json").read_text(encoding="utf-8"))
    gold = {r["mention_id"]: r for r in rows("gold.csv")}
    strata = rows("strata.csv")
    mentions = {r["mention_id"]: r for r in rows("mentions.csv")}
    alerts = [s for s in strata if s["stratum"] == "alert"]
    archive = [s for s in strata if s["stratum"] == "archive"]
    true_alerts = [s for s in alerts if gold[s["mention_id"]]["material"] == "1"]
    hidden = [s for s in archive if gold[s["mention_id"]]["material"] == "1"]
    population = selection["archived_reports_with_text"]
    rate, interval = len(hidden) / len(archive), wilson(len(hidden), len(archive))
    false = [s["mention_id"] for s in alerts if gold[s["mention_id"]]["material"] != "1"]
    result = {
        "release": selection["release"], "window": selection["window"],
        "alert_precision": {"alert_cases": len(alerts), "material": len(true_alerts),
                            "precision": len(true_alerts) / len(alerts), "ci95": wilson(len(true_alerts), len(alerts)),
                            "not_material_by_identity": dict(Counter(gold[m]["about_candidate"] for m in false)),
                            "not_material_reports": sorted(false)},
        "archive_sample": {"archived_reports_with_text": population, "sampled": len(archive), "material": len(hidden),
                           "rate": rate, "ci95": interval,
                           "estimated_material_reports_in_archive": round(rate * population),
                           "estimated_range": [round(interval[0] * population), round(interval[1] * population)],
                           "material_reports": sorted(s["mention_id"] for s in hidden)},
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "audit.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    with (args.out / "alerts.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["mention_id", "stratum", "case_id", "borrower_id", "headline",
                                                  "about_candidate", "material", "event_type", "reason"], lineterminator="\n")
        writer.writeheader()
        for s in sorted(strata, key=lambda r: (r["stratum"], r["mention_id"])):
            g, m = gold[s["mention_id"]], mentions[s["mention_id"]]
            writer.writerow({"mention_id": s["mention_id"], "stratum": s["stratum"], "case_id": s["case_id"],
                             "borrower_id": g["borrower_id"], "headline": m["headline"], "about_candidate": g["about_candidate"],
                             "material": g["material"], "event_type": g["event_type"], "reason": g["reason"]})
    p = result["alert_precision"]
    print(f"alert precision: {p['material']}/{p['alert_cases']} = {p['precision']:.1%} (95% CI {p['ci95'][0]:.0%}-{p['ci95'][1]:.0%})")
    a = result["archive_sample"]
    print(f"archive: {a['material']}/{a['sampled']} material = {a['rate']:.1%}; about {a['estimated_material_reports_in_archive']} "
          f"of {population} archived reports (range {a['estimated_range'][0]}-{a['estimated_range'][1]})")


if __name__ == "__main__":
    main()
