"""Production CLI entrypoint for sql-schema-migrator (`sql-migrator`)."""
from __future__ import annotations

import argparse
import json
import sys

from src.engine.ddl_linter import lint_migrations_dir
from src.engine.sqlite_executor import ChecksumDriftError, SqliteMigrator


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="sql-migrator", description="SQLite schema migration runner and DDL safety linter")
    sub = parser.add_subparsers(dest="command", required=True)

    for cmd_name, help_text in [("status", "Show applied/pending migrations"), ("up", "Apply pending migrations"), ("down", "Rollback applied migrations")]:
        sp = sub.add_parser(cmd_name, help=help_text)
        sp.add_argument("--db", required=True, help="SQLite database file path")
        sp.add_argument("--dir", required=True, help="Migrations directory")
        sp.add_argument("--json", action="store_true", help="Emit JSON output")
        if cmd_name == "up":
            sp.add_argument("--dry-run", action="store_true", help="List pending migrations without executing")
        if cmd_name == "down":
            sp.add_argument("--steps", type=int, default=1, help="Number of migrations to roll back")

    p_lint = sub.add_parser("lint", help="Lint SQL migrations for destructive DDL patterns")
    p_lint.add_argument("--dir", required=True, help="Migrations directory")
    p_lint.add_argument("--fail-on-high", action="store_true", help="Exit 1 if HIGH/CRITICAL findings exist")
    p_lint.add_argument("--json", action="store_true", help="Emit JSON output")

    args = parser.parse_args(argv)

    if args.command == "lint":
        findings = lint_migrations_dir(args.dir)
        if args.json:
            print(json.dumps({"count": len(findings), "findings": [f.to_dict() for f in findings]}, indent=2))
        else:
            if not findings:
                print("DDL Lint PASSED: 0 issues found.")
            else:
                for f in findings:
                    print(f"[{f.severity:8s}] {f.rule_id} {f.file}:{f.line} — {f.message}")
        has_high = any(f.severity in ("HIGH", "CRITICAL") for f in findings)
        return 1 if (args.fail_on_high and has_high) else 0

    mig = SqliteMigrator(args.db, args.dir)
    try:
        if args.command == "status":
            st = mig.status()
            if args.json:
                print(json.dumps(st, indent=2))
            else:
                print(f"Database: {st['database']} (applied={st['applied_count']}, pending={st['pending_count']})")
                for row in st["migrations"]:
                    print(f"  {row['version']} {row['name']:28s} {row['status']:8s} [{row['checksum']}]")
            return 1 if st["checksum_drifts"] else 0

        if args.command == "up":
            applied = mig.migrate_up(dry_run=args.dry_run)
            payload = {"dry_run": args.dry_run, "applied": applied}
            if args.json:
                print(json.dumps(payload, indent=2))
            else:
                prefix = "Would apply" if args.dry_run else "Applied"
                print(f"{prefix} {len(applied)} migration(s): {', '.join(applied) if applied else 'none'}")
            return 0

        if args.command == "down":
            rolled = mig.migrate_down(steps=args.steps)
            if args.json:
                print(json.dumps({"rolled_back": rolled}, indent=2))
            else:
                print(f"Rolled back {len(rolled)} migration(s): {', '.join(rolled) if rolled else 'none'}")
            return 0
    except ChecksumDriftError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
