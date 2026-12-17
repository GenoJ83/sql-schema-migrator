# SQL Schema Migrator & DDL Safety Linter

[![CI](https://github.com/GenoJ83/sql-schema-migrator/actions/workflows/ci.yml/badge.svg)](https://github.com/GenoJ83/sql-schema-migrator/actions)
[![Release](https://img.shields.io/badge/release-v1.1.0-brightgreen)](https://github.com/GenoJ83/sql-schema-migrator/releases/tag/v1.1.0)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%20|%203.11%20|%203.12-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

A **zero-dependency Python CLI & library** for managing versioned SQLite/SQL schema migrations with **atomic transactions**, **SHA-256 checksum drift verification**, **multi-step rollbacks**, **dry-run previews**, and a **static DDL safety linter** built for CI pull-request gates.

---

## Table of Contents

- [Architecture & Migration Lifecycle](#architecture--migration-lifecycle)
- [Key Capabilities](#key-capabilities)
- [Installation](#installation)
- [Migration File Format](#migration-file-format)
- [CLI Reference & Quickstart](#cli-reference--quickstart)
- [DDL Safety Lint Rules](#ddl-safety-lint-rules)
- [Exit Codes](#exit-codes)
- [Project Structure](#project-structure)
- [Testing & CI Quality Gates](#testing--ci-quality-gates)
- [Contributing & Security](#contributing--security)

---

## Architecture & Migration Lifecycle

```mermaid
flowchart LR
    Files["Versioned SQL Files (001_init.sql, 002_orders.sql)"] --> Lint["DDL Safety Linter (DDL001–DDL004)"]
    Files --> Checksum["SHA-256 Checksum Verifier"]
    Checksum -->|"Match"| Exec["Transactional SqliteMigrator (BEGIN / COMMIT / ROLLBACK)"]
    Checksum -->|"Mismatch"| Halt["Exit 2: ChecksumDriftError"]
    Exec --> DB["SQLite DB + _schema_migrations Table"]
    Exec --> Down["Multi-Step Rollback (-- down)"]
```

---

## Key Capabilities

- **Zero Runtime Dependencies**: Runs on Python standard library (`sqlite3`, `hashlib`, `re`, `argparse`) with no external drivers required for SQLite workflows.
- **Atomic Execution & Rollbacks**: Each migration executes inside an explicit `BEGIN ... COMMIT` transaction; any SQL error rolls back cleanly so `_schema_migrations` never drifts out of sync with actual schema state.
- **Tamper / Checksum Drift Detection**: Stores a 16-char SHA-256 checksum of every applied `-- up` script in `_schema_migrations`. Modifying an already-applied migration raises `ChecksumDriftError` (exit code `2`) instead of silently diverging environments.
- **Static DDL Safety Linter**: Inspects the `-- up` section of every `.sql` file before deployment to catch unguarded `DROP TABLE`, `ALTER TABLE ... DROP COLUMN`, unqualified `DELETE`/`UPDATE`, and non-idempotent `CREATE TABLE`.
- **Dual-Stack Companion Helpers**: Includes a Node.js SQL validator suite (`js/`, tested via Jest in CI).

---

## Installation

```bash
git clone https://github.com/GenoJ83/sql-schema-migrator.git
cd sql-schema-migrator

pip install -e ".[dev]"
```

---

## Migration File Format

Name files with a zero-padded numeric prefix (`NNN_description.sql`) and optional `-- up` / `-- down` sections (see `examples/migrations/`):

```sql
-- up
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

-- down
DROP TABLE IF EXISTS users;
```

---

## CLI Reference & Quickstart

### 1. Lint Migrations in CI

```bash
# Human-readable lint check (fails CI on HIGH/CRITICAL findings)
python -m src.cli.main lint --dir examples/migrations --fail-on-high

# Machine-readable JSON output
python -m src.cli.main lint --dir examples/migrations --json
```

Captured output on `examples/migrations`:
```text
DDL Lint PASSED: 0 issues found.
```

### 2. Preview (`--dry-run`), Apply (`up`), Inspect (`status`), and Roll Back (`down`)

```bash
# Preview pending migrations without touching the database
python -m src.cli.main up --db ./demo.db --dir examples/migrations --dry-run

# Apply all pending migrations transactionally
python -m src.cli.main up --db ./demo.db --dir examples/migrations

# Check status and verify SHA-256 checksums
python -m src.cli.main status --db ./demo.db --dir examples/migrations

# Roll back the latest applied migration
python -m src.cli.main down --db ./demo.db --dir examples/migrations --steps 1
```

### Subcommands & Flags

| Command | Required Flags | Optional Flags | Description |
|---|---|---|---|
| `up` | `--db`, `--dir` | `--dry-run`, `--json` | Apply all pending migrations in version order |
| `down` | `--db`, `--dir` | `--steps N` (default `1`), `--json` | Roll back the latest `N` applied migrations |
| `status` | `--db`, `--dir` | `--json` | Display applied/pending versions, checksums, and drift warnings |
| `lint` | `--dir` | `--fail-on-high`, `--json` | Run static DDL safety linter across all `.sql` files |

---

## DDL Safety Lint Rules

| Rule ID | Severity | Pattern Detected | Recommended Remediation |
|---|---|---|---|
| `DDL001` | `HIGH` | `DROP TABLE` without `IF EXISTS` | Use `DROP TABLE IF EXISTS <table>;` |
| `DDL002` | `HIGH` | `ALTER TABLE ... DROP COLUMN` | Use two-phase expand-and-contract deploy |
| `DDL003` | `CRITICAL` | `DELETE FROM` or `UPDATE` without `WHERE` | Add an explicit `WHERE` filter predicate |
| `DDL004` | `LOW` | `CREATE TABLE` without `IF NOT EXISTS` | Prefer idempotent `CREATE TABLE IF NOT EXISTS` |

---

## Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success (migrations applied/rolled back, status clean, or lint passed) |
| `1` | Lint violations found (`--fail-on-high`) or checksum drift reported in `status` |
| `2` | `ChecksumDriftError` halted `up` execution to prevent environment divergence |

---

## Project Structure

```text
sql-schema-migrator/
├── .github/workflows/ci.yml            # Python 3.10–3.12 (Ruff, Mypy, Pytest + Cov) & Node 20 Jest
├── examples/migrations/
│   ├── 001_create_users.sql            # Example idempotent migration with rollback
│   └── 002_create_orders.sql           # Foreign-key table & index migration
├── src/
│   ├── cli/main.py                     # `sql-migrator` CLI (`up`, `down`, `status`, `lint`)
│   ├── engine/sqlite_executor.py       # Transactional SQLite migrator & SHA-256 drift check
│   └── engine/ddl_linter.py            # Static DDL safety rule engine
├── js/                                 # Companion JS SQL validator + Jest tests
├── tests/test_e2e_sqlite_migrator.py   # Real SQLite up/down/drift/lint & CLI subprocess tests
└── pyproject.toml
```

---

## Testing & CI Quality Gates

```bash
ruff check src/engine/sqlite_executor.py src/engine/ddl_linter.py src/cli/main.py tests/test_e2e_sqlite_migrator.py
mypy src/engine/sqlite_executor.py src/engine/ddl_linter.py src/cli/main.py
PYTHONPATH=. pytest --cov=src/engine --cov-report=term-missing tests/
npm install && npm test
```

---

## Contributing & Security

- Contribution guide: [CONTRIBUTING.md](CONTRIBUTING.md)
- Security policy: [SECURITY.md](SECURITY.md)
- License: [MIT License](LICENSE)
