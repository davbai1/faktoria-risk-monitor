"""Check the submitted release from a fresh checkout with a stock Python interpreter.

Regenerates every published table for release 2.0 and the release 1.1 baseline and compares them byte for byte.
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run(*arguments):
    result = subprocess.run(
        [sys.executable, *map(str, arguments)], cwd=ROOT, capture_output=True,
        text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )
    if result.returncode:
        raise SystemExit(result.stderr or result.stdout or f"Command failed: {arguments}")


def check_files(actual_dir, reference_dir, filenames):
    for name in filenames:
        actual = actual_dir / name
        expected = reference_dir / name
        if not actual.is_file():
            raise SystemExit(f"Expected output was not generated: {name}")
        data = actual.read_bytes()
        if os.linesep == "\r\n":
            # Windows text writers may use native newlines for generated JSON.
            data = data.replace(b"\r\n", b"\n")
        if data != expected.read_bytes():
            raise SystemExit(f"Reproduction mismatch: {expected.relative_to(ROOT)}")


def main():
    scored = ["scores.json", "frozen-mentions.csv", "frozen-events.csv", "pilot-mentions.csv", "pilot-events.csv"]
    workload = ["summary.json", "historical-timing.csv", "daily-load.csv"]
    traced = ["routing-breakdown.csv", "paired-historical.csv"]
    checks = [
        (["evaluation/score.py", "--release", "2.0"], "results", scored),
        (["evaluation/score.py", "--release", "1.1"], "results/release-1.1", scored),
        (["operations/replay.py", "--release", "1.1"], "operations/results", workload),
        (["operations/replay.py", "--release", "2.0"], "operations/results-2.0", workload),
        (["evaluation/trace_outcomes.py", "--results", "results", "--operations", "operations/results-2.0"],
         "results", traced),
        (["evaluation/trace_outcomes.py", "--results", "results/release-1.1", "--operations", "operations/results"],
         "results/release-1.1", traced),
        (["evaluation/score.py", "--release", "2.0", "--split", "holdout"], "results/holdout",
         ["scores.json", "holdout-mentions.csv", "holdout-events.csv"]),
        (["evaluation/score.py", "--release", "1.1", "--split", "holdout"], "results/holdout/release-1.1",
         ["scores.json", "holdout-mentions.csv", "holdout-events.csv"]),
        (["evaluation/trace_outcomes.py", "--results", "results/holdout", "--cohorts", "holdout"], "results/holdout",
         ["routing-breakdown.csv"]),
        (["evaluation/trace_outcomes.py", "--results", "results/holdout/release-1.1", "--cohorts", "holdout"],
         "results/holdout/release-1.1", ["routing-breakdown.csv"]),
        (["evaluation/holdout/sensitivity.py", "--results", "results/holdout"], "results/holdout", ["sensitivity.json"]),
        (["evaluation/audit/select.py"], "evidence/audit", ["mentions.csv", "strata.csv", "selection.json"]),
        (["evaluation/audit/score.py"], "results/audit", ["audit.json", "alerts.csv"]),
        (["evaluation/intervals.py"], "results", ["intervals.json"]),
        (["evaluation/holdout/sensitivity.py", "--results", "results/holdout/release-1.1"], "results/holdout/release-1.1",
         ["sensitivity.json"]),
    ]
    run("app.py", "--check")
    print("PASS  Three demo cases, duplicate sources and a signed recovery")
    run("-m", "unittest", "discover", "-s", "tests")
    print("PASS  Unit and regression suite")
    with tempfile.TemporaryDirectory() as working:
        base = Path(working)
        for index, (command, folder, filenames) in enumerate(checks):
            out = base / f"check-{index}"
            run(*command, "--out", out)
            check_files(out, ROOT / folder, filenames)
            print(f"PASS  {' '.join(command)} reproduced {len(filenames)} files in {folder}")
        run("business/calculate.py", "--out", base / "summary.json")
        check_files(base, ROOT / "evidence", ["summary.json"])
        print("PASS  Presentation figures, simulated survey and cost model (evidence/summary.json)")
        run("evaluation/claims.py", "--check", "--markdown", base / "claims.md")
        check_files(base, ROOT / "docs", ["claims.md"])
        print("PASS  Claims ledger: every Demo Day number matches the file that produces it (docs/claims.md)")


if __name__ == "__main__":
    main()
