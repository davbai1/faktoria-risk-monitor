"""Check the submitted release from an extracted ZIP with a stock Python interpreter."""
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
    checks = [
        ("evaluation/score.py", "results", ["scores.json", "frozen-mentions.csv", "frozen-events.csv",
                                          "pilot-mentions.csv", "pilot-events.csv"]),
        ("operations/replay.py", "operations/results", ["summary.json", "historical-timing.csv", "daily-load.csv"]),
        ("evaluation/trace_outcomes.py", "results", ["routing-breakdown.csv", "paired-historical.csv"]),
    ]
    run("app.py", "--check")
    print("PASS  Three demo packets, duplicate sources and a signed correction")
    run("-m", "unittest", "discover", "-s", "tests")
    print("PASS  Follow-up evidence and repeat assessment regression suite")
    with tempfile.TemporaryDirectory() as working:
        base = Path(working)
        for script, folder, filenames in checks:
            out = base / Path(script).stem
            run(script, "--out", out)
            check_files(out, ROOT / folder, filenames)
            print(f"PASS  {script} reproduced {len(filenames)} published files")
        run("business/calculate.py", "--out", base / "summary.json")
        check_files(base, ROOT / "evidence", ["summary.json"])
        print("PASS  Presentation figures, simulated survey and both cost scenarios")


if __name__ == "__main__":
    main()
