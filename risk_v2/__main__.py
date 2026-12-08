"""Offline raw article intake, without modifying the V1 application or interface."""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .contracts import Article, MAX_JSON_BYTES
from .resolver import Registry
from .storage import IntakeStore, process_article
from .migrations import SCHEMA_VERSION

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="Separate V2 SQLite database path")
    parser.add_argument("--registry", type=Path, default=ROOT / "evidence" / "borrowers.csv")
    commands = parser.add_subparsers(dest="command", required=True)
    intake = commands.add_parser("ingest", help="Process one raw article JSON file")
    intake.add_argument("article", type=Path)
    intake.add_argument("--request-key", help="Optional retry-safe submission identifier")
    retry = commands.add_parser("reprocess", help="Append a new attempt using an existing immutable source revision")
    retry.add_argument("revision_id")
    show = commands.add_parser("show", help="Read persisted evidence for one processing run")
    show.add_argument("run_id")
    commands.add_parser("runs", help="List completed, failed and interrupted processing runs")
    commands.add_parser("migrate", help="Back up and upgrade a first-increment V2 database")
    compare = commands.add_parser("compare", help="Compare an event observation with other source evidence")
    compare.add_argument("run_id")
    compare.add_argument("observation_id")
    compare.add_argument("--limit", type=int, default=100)
    args = parser.parse_args(argv)
    try:
        article = None
        if args.command == "ingest":
            with args.article.open("rb") as source:
                data = source.read(MAX_JSON_BYTES + 1)
            if len(data) > MAX_JSON_BYTES:
                raise ValueError(f"Article JSON must be at most {MAX_JSON_BYTES} bytes.")
            article = Article.from_mapping(json.loads(data.decode("utf-8-sig")))
        registry = Registry.from_csv(args.registry) if args.command in {"ingest", "reprocess"} else None
        if args.command == "migrate" and not args.db.is_file():
            raise ValueError("Migration requires an existing V2 database.")
        store = IntakeStore(args.db, migrate=args.command == "migrate")
        if args.command == "ingest":
            result = process_article(store, registry, article, args.request_key)
        elif args.command == "reprocess":
            result = process_article(store, registry, store.article_for_revision(args.revision_id), reprocess=True)
        elif args.command == "show":
            result = store.result(args.run_id)
        elif args.command == "compare":
            result = store.compare(args.run_id, args.observation_id, args.limit)
        elif args.command == "migrate":
            result = {"schema_version": SCHEMA_VERSION, "backup_path": store.migration_backup,
                      "migrated": store.migration_backup is not None}
        else:
            result = store.runs()
        print(json.dumps(result, indent=2, ensure_ascii=False))
        if isinstance(result, dict) and result.get("status") in {"failed", "running"}:
            return 1
        return 0
    except (ValueError, OSError, sqlite3.Error) as error:
        print(f"Intake error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
