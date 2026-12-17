"""Transactional SQLite migration executor with up/down parsing and SHA-256 checksum drift verification."""
from __future__ import annotations

import datetime
import hashlib
import pathlib
import re
import sqlite3
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MigrationFile:
    version: str
    name: str
    path: pathlib.Path
    up_sql: str
    down_sql: str
    checksum: str


class ChecksumDriftError(RuntimeError):
    """Raised when an already-applied migration file was modified on disk."""


def _sha256_short(text: str) -> str:
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()[:16]


def load_migrations(migrations_dir: str | pathlib.Path) -> list[MigrationFile]:
    root = pathlib.Path(migrations_dir)
    if not root.exists():
        raise FileNotFoundError(f"Migrations directory not found: {root}")
    migrations: list[MigrationFile] = []
    for fp in sorted(root.glob("*.sql")):
        m = re.match(r"^(\d+)[_-](.+)\.sql$", fp.name)
        if not m:
            continue
        version, name = m.group(1), m.group(2)
        raw = fp.read_text(encoding="utf-8")
        parts = re.split(r"(?im)^\s*--\s*down\s*$", raw, maxsplit=1)
        up_raw = re.sub(r"(?im)^\s*--\s*up\s*$", "", parts[0]).strip()
        down_raw = parts[1].strip() if len(parts) > 1 else ""
        migrations.append(MigrationFile(
            version=version,
            name=name,
            path=fp,
            up_sql=up_raw,
            down_sql=down_raw,
            checksum=_sha256_short(up_raw),
        ))
    return migrations


class SqliteMigrator:
    """Executes versioned SQL migrations against SQLite with atomic rollback and drift checks."""

    def __init__(self, db_path: str | pathlib.Path, migrations_dir: str | pathlib.Path) -> None:
        self.db_path = pathlib.Path(db_path)
        self.migrations_dir = pathlib.Path(migrations_dir)
        self._ensure_tracking_table()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_tracking_table(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS _schema_migrations (
                    version TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    checksum TEXT NOT NULL,
                    applied_at TEXT NOT NULL
                )
                """
            )

    def _applied_map(self, conn: sqlite3.Connection) -> dict[str, dict[str, str]]:
        rows = conn.execute("SELECT version, name, checksum, applied_at FROM _schema_migrations ORDER BY version").fetchall()
        return {r["version"]: dict(r) for r in rows}

    def verify_checksums(self) -> list[str]:
        migs = {m.version: m for m in load_migrations(self.migrations_dir)}
        drifts: list[str] = []
        with self._connect() as conn:
            for ver, rec in self._applied_map(conn).items():
                if ver not in migs:
                    drifts.append(f"Applied migration {ver} ({rec['name']}) is missing from disk")
                elif migs[ver].checksum != rec["checksum"]:
                    drifts.append(f"Checksum drift on migration {ver}: db={rec['checksum']} disk={migs[ver].checksum}")
        return drifts

    def status(self) -> dict[str, Any]:
        migs = load_migrations(self.migrations_dir)
        drifts = self.verify_checksums()
        with self._connect() as conn:
            applied = self._applied_map(conn)
        items = []
        for m in migs:
            is_applied = m.version in applied
            items.append({
                "version": m.version,
                "name": m.name,
                "status": "APPLIED" if is_applied else "PENDING",
                "checksum": m.checksum,
                "applied_at": applied[m.version]["applied_at"] if is_applied else None,
            })
        return {
            "database": str(self.db_path),
            "applied_count": sum(1 for x in items if x["status"] == "APPLIED"),
            "pending_count": sum(1 for x in items if x["status"] == "PENDING"),
            "checksum_drifts": drifts,
            "migrations": items,
        }

    def migrate_up(self, dry_run: bool = False) -> list[str]:
        drifts = self.verify_checksums()
        if drifts:
            raise ChecksumDriftError("; ".join(drifts))
        migs = load_migrations(self.migrations_dir)
        applied_now: list[str] = []
        with self._connect() as conn:
            already = self._applied_map(conn)
            pending = [m for m in migs if m.version not in already]
            if dry_run:
                return [m.version for m in pending]
            for m in pending:
                try:
                    conn.execute("BEGIN")
                    for stmt in [s.strip() for s in m.up_sql.split(";") if s.strip()]:
                        conn.execute(stmt)
                    conn.execute(
                        "INSERT INTO _schema_migrations (version, name, checksum, applied_at) VALUES (?, ?, ?, ?)",
                        (m.version, m.name, m.checksum, datetime.datetime.now(datetime.timezone.utc).isoformat()),
                    )
                    conn.commit()
                    applied_now.append(m.version)
                except Exception:
                    conn.rollback()
                    raise
        return applied_now

    def migrate_down(self, steps: int = 1) -> list[str]:
        if steps < 1:
            raise ValueError("steps must be >= 1")
        migs = {m.version: m for m in load_migrations(self.migrations_dir)}
        rolled_back: list[str] = []
        with self._connect() as conn:
            rows = conn.execute("SELECT version FROM _schema_migrations ORDER BY version DESC LIMIT ?", (steps,)).fetchall()
            for r in rows:
                ver = r["version"]
                m = migs.get(ver)
                if not m or not m.down_sql:
                    raise RuntimeError(f"Migration {ver} has no -- down SQL rollback section")
                try:
                    conn.execute("BEGIN")
                    for stmt in [s.strip() for s in m.down_sql.split(";") if s.strip()]:
                        conn.execute(stmt)
                    conn.execute("DELETE FROM _schema_migrations WHERE version = ?", (ver,))
                    conn.commit()
                    rolled_back.append(ver)
                except Exception:
                    conn.rollback()
                    raise
        return rolled_back
