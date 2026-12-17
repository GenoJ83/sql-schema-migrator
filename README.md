# SQL Schema Migrator

[![CI](https://github.com/GenoJ83/sql-schema-migrator/actions/workflows/ci.yml/badge.svg)](https://github.com/GenoJ83/sql-schema-migrator/actions)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%20|%203.11%20|%203.12-blue)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

Zero-dependency **SQLite/SQL migration engine** and **static DDL safety linter** with atomic rollbacks, SHA-256 checksum drift verification, dry-run previews, and CI exit-code gating.

## Key Capabilities

- **Transactional SQLite Executor (`src/engine/sqlite_executor.py`)**: Executes numbered `-- up` / `-- down` `.sql` files inside atomic transactions, records SHA-256 checksums in `_schema_migrations`, and halts immediately on checksum drift.
- **DDL Safety Linter (`src/engine/ddl_linter.py`)**: Flags destructive patterns (`DDL001` unguarded `DROP TABLE`, `DDL002` `DROP COLUMN`, `DDL003` unqualified `DELETE`/`UPDATE`, `DDL004` non-idempotent `CREATE TABLE`).
- **CLI (`sql-migrator`)**: Supports `up`, `up --dry-run`, `down --steps N`, `status`, and `lint --fail-on-high` with human-readable and `--json` formats.

## Quickstart

```bash
pip install -e .

# Lint example migrations
python -m src.cli.main lint --dir examples/migrations --fail-on-high

# Preview and apply migrations to a local SQLite database
python -m src.cli.main up --db ./demo.db --dir examples/migrations --dry-run
python -m src.cli.main up --db ./demo.db --dir examples/migrations
python -m src.cli.main status --db ./demo.db --dir examples/migrations

# Roll back the latest migration
python -m src.cli.main down --db ./demo.db --dir examples/migrations --steps 1
```

## Running Tests & Quality Gates

```bash
ruff check src/engine/sqlite_executor.py src/engine/ddl_linter.py src/cli/main.py tests/test_e2e_sqlite_migrator.py
mypy src/engine/sqlite_executor.py src/engine/ddl_linter.py src/cli/main.py
pytest --cov=src/engine --cov-report=term-missing tests/
```
