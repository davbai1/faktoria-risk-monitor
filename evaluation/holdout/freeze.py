"""Freeze the holdout: write evidence/holdout/manifest.json with the SHA-256 of every holdout file.

Run once, after the labels are final and before the first score. The scorer pins the digest of
the manifest, so any later change to inputs, labels or provenance stops it.
"""
import hashlib
import json
from pathlib import Path

HOLDOUT = Path(__file__).resolve().parents[2] / "evidence" / "holdout"
FILES = ("mentions.csv", "gold.csv", "provenance.csv", "selection.json", "labelling-protocol.md",
         "labels-independent.csv", "sensitivity.json", "README.md")


def main():
    selection = json.loads((HOLDOUT / "selection.json").read_text(encoding="utf-8"))
    files = {}
    for name in FILES:
        data = (HOLDOUT / name).read_bytes()
        files[name] = {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    manifest = {"version": "faktoria-holdout-2026-05-v1", "algorithm": "SHA-256",
                "frozen_before_evaluation": True,
                "cohort": {"start": selection["window"][0], "end": selection["window"][1]},
                "files": files}
    path = HOLDOUT / "manifest.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(hashlib.sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
