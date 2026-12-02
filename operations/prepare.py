"""Rebuild the bundled four-week raw source snapshot from the original case pack."""

import argparse
import csv
import gzip
import hashlib
import io
import json
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parent / "evidence"
START = "2026-08-03"
END = "2026-08-30"


def local_time(value):
    if not value:
        return None
    if "/" in value:
        return datetime.strptime(value, "%d/%m/%Y %H:%M")
    return datetime.fromisoformat(value)


def write_gzip_csv(path, fields, records):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    with path.open("wb") as file:
        with gzip.GzipFile(filename="", mode="wb", fileobj=file, mtime=0) as archive:
            archive.write(out.getvalue().encode("utf-8"))


def run(casepack, out):
    manifest = json.loads((EVIDENCE / "manifest.json").read_text(encoding="utf-8"))
    for filename in ["mentions.csv.gz", "assessments.csv"]:
        checksum = hashlib.sha256((casepack / filename).read_bytes()).hexdigest()
        if (
            checksum
            != manifest["upstream"]["case-03-faktoria-data/" + filename]["sha256"]
        ):
            raise ValueError(f"Source hash mismatch: {filename}")
    out.mkdir(parents=True, exist_ok=True)
    count = {
        "all_source_rows": 0,
        "outside_window_rows": 0,
        "undated_unassignable_rows": 0,
        "window_raw_rows": 0,
    }
    chosen = []
    with gzip.open(
        casepack / "mentions.csv.gz", "rt", newline="", encoding="utf-8"
    ) as file:
        reader = csv.DictReader(file)
        fields = reader.fieldnames
        for row in reader:
            count["all_source_rows"] += 1
            when = local_time(row["timestamp"])
            if when is None:
                count["undated_unassignable_rows"] += 1
            elif START <= when.date().isoformat() <= END:
                count["window_raw_rows"] += 1
                chosen.append(row)
            else:
                count["outside_window_rows"] += 1
    write_gzip_csv(out / "august-raw.csv.gz", fields, chosen)
    # Keep assessor identity from the historical log for the separately adjudicated cohort.
    with (EVIDENCE / "pilot" / "provenance.csv").open(
        newline="", encoding="utf-8"
    ) as file:
        wanted = {
            r["case_assessment_id"]
            for r in csv.DictReader(file)
            if r["case_assessment_id"]
        }
    with (casepack / "assessments.csv").open(newline="", encoding="utf-8") as file:
        rows = [r for r in csv.DictReader(file) if r["entry_id"] in wanted]
    with (out / "historical-actors.csv").open(
        "w", newline="", encoding="utf-8"
    ) as file:
        writer = csv.writer(file, lineterminator="\n")
        writer.writerow(["entry_id", "mention_id", "analyst_id"])
        writer.writerows(
            [r["entry_id"], r["mention_id"], r["analyst_id"]]
            for r in sorted(rows, key=lambda x: x["entry_id"])
        )
    (out / "source-counts.json").write_text(
        json.dumps(count, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "casepack", type=Path, help="Original case-03-faktoria-data directory"
    )
    cli.add_argument("--out", type=Path, default=HERE)
    args = cli.parse_args()
    run(args.casepack, args.out)
