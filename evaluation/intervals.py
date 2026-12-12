"""Uncertainty for every headline number: Wilson 95% intervals, labeller agreement and a paired test.

Reads the published score files and the independent labels; writes results/intervals.json.
Nothing here is typed by hand.

    python3 evaluation/intervals.py --out results
"""
import argparse
import csv
import json
from math import comb, sqrt
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(rel):
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def rows(rel):
    with (ROOT / rel).open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def wilson(k, n, z=1.959964):
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return {"k": k, "n": n, "rate": round(p, 4), "ci95": [round(centre - half, 4), round(centre + half, 4)]}


def kappa(labels, a="a_material", b="b_material"):
    pairs = [(r[a], r[b]) for r in labels if r[a] != "" and r[b] != ""]
    n = len(pairs)
    agree = sum(x == y for x, y in pairs)
    pa, pb = sum(x == "1" for x, _ in pairs) / n, sum(y == "1" for _, y in pairs) / n
    expected = pa * pb + (1 - pa) * (1 - pb)
    return {"pairs": n, "agree": agree, "kappa": round((agree / n - expected) / (1 - expected), 3)}


def mcnemar(only_first, only_second):
    """Exact two-sided McNemar test on the discordant events."""
    n, k = only_first + only_second, min(only_first, only_second)
    p = sum(comb(n, i) for i in range(k + 1)) / 2 ** n * 2 if n else 1.0
    return {"only_release_2_0": only_first, "only_release_1_1": only_second, "p_value": round(min(1.0, p), 4)}


def caught(path):
    return {r["event_id"]: r["within_48h"] == "1" for r in rows(path)}


def main():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    recall = {}
    for name, path, split in (("frozen_2_0", "results/scores.json", "frozen"), ("pilot_2_0", "results/scores.json", "pilot"),
                              ("frozen_1_1", "results/release-1.1/scores.json", "frozen"),
                              ("pilot_1_1", "results/release-1.1/scores.json", "pilot"),
                              ("holdout_2_0", "results/holdout/scores.json", "holdout"),
                              ("holdout_1_1", "results/holdout/release-1.1/scores.json", "holdout")):
        block = load(path)[split]
        recall[name] = wilson(block["detected"], block["material_events"])
    audit = load("results/audit/audit.json")
    new, old = caught("results/holdout/holdout-events.csv"), caught("results/holdout/release-1.1/holdout-events.csv")
    result = {
        "recall": recall,
        "alert_precision_august": wilson(audit["alert_precision"]["material"], audit["alert_precision"]["alert_cases"]),
        "archive_material_august": wilson(audit["archive_sample"]["material"], audit["archive_sample"]["sampled"]),
        "labeller_agreement_on_materiality": {"holdout": kappa(rows("evidence/holdout/labels-independent.csv")),
                                              "audit": kappa(rows("evidence/audit/labels-independent.csv"))},
        "holdout_release_2_0_vs_1_1": mcnemar(sum(new[e] and not old[e] for e in new), sum(old[e] and not new[e] for e in new)),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "intervals.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    m = result["holdout_release_2_0_vs_1_1"]
    print(f"holdout 2.0 vs 1.1: +{m['only_release_2_0']} / -{m['only_release_1_1']} events, exact McNemar p = {m['p_value']}")


if __name__ == "__main__":
    main()
