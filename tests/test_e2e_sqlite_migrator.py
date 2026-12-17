"""End-to-end SQLite migration execution, drift detection, rollback, DDL linting, and CLI tests."""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys

import pytest

from src.engine.ddl_linter import lint_sql_text
from src.engine.sqlite_executor import ChecksumDriftError, SqliteMigrator


def test_full_sqlite_migration_lifecycle_up_drift_and_down(tmp_path):
    mig_dir = tmp_path / "migs"
    mig_dir.mkdir()
    m1 = mig_dir / "001_init.sql"
    m1.write_text("-- up\nCREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT);\n-- down\nDROP TABLE IF EXISTS items;\n")
    m2 = mig_dir / "002_seed.sql"
    m2.write_text("-- up\nINSERT INTO items (id, name) VALUES (1, 'alpha');\n-- down\nDELETE FROM items WHERE id = 1;\n")

    db = tmp_path / "app.db"
    runner = SqliteMigrator(db, mig_dir)
    assert runner.migrate_up(dry_run=True) == ["001", "002"]
    assert runner.migrate_up() == ["001", "002"]
    assert runner.migrate_up() == []  # idempotent

    # Verify table & row exist
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT name FROM items WHERE id = 1").fetchone()[0] == "alpha"

    # Rollback 1 step removes seeded row cleanly
    assert runner.migrate_down(steps=1) == ["002"]
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT COUNT(*) FROM items").fetchone()[0] == 0

    # Tamper applied 001 file -> ChecksumDriftError
    m1.write_text("-- up\nCREATE TABLE IF NOT EXISTS items (id INTEGER PRIMARY KEY, name TEXT, extra INT);\n-- down\nDROP TABLE IF EXISTS items;\n")
    with pytest.raises(ChecksumDriftError):
        runner.migrate_up()


def test_ddl_linter_catches_destructive_operations():
    sql = "DROP TABLE users;\nDELETE FROM sessions;\nALTER TABLE orders DROP COLUMN legacy_col;\n"
    findings = lint_sql_text(sql, "bad.sql")
    ids = {f.rule_id for f in findings}
    assert {"DDL001", "DDL002", "DDL003"}.issubset(ids)


def test_sql_migrator_cli_end_to_end(tmp_path):
    db = tmp_path / "cli.db"
    up = subprocess.run(
        [sys.executable, "-m", "src.cli.main", "up", "--db", str(db), "--dir", "examples/migrations", "--json"],
        capture_output=True, text=True, check=True,
    )
    assert json.loads(up.stdout)["applied"] == ["001", "002"]

    st = subprocess.run(
        [sys.executable, "-m", "src.cli.main", "status", "--db", str(db), "--dir", "examples/migrations", "--json"],
        capture_output=True, text=True, check=True,
    )
    assert json.loads(st.stdout)["applied_count"] == 2

    lint = subprocess.run(
        [sys.executable, "-m", "src.cli.main", "lint", "--dir", "examples/migrations", "--fail-on-high", "--json"],
        capture_output=True, text=True, check=True,
    )
    assert json.loads(lint.stdout)["count"] == 0
