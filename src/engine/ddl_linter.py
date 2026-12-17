"""Static DDL safety linter flagging destructive or risky SQL migration statements."""
from __future__ import annotations

import pathlib
import re
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DdlFinding:
    rule_id: str
    severity: str
    file: str
    line: int
    message: str
    remediation: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def lint_sql_text(sql: str, filename: str = "<memory>") -> list[DdlFinding]:
    """Scans SQL text for common destructive migration hazards."""
    findings: list[DdlFinding] = []
    lines = sql.splitlines()
    for idx, raw in enumerate(lines, start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("--"):
            continue
        upper = stripped.upper()
        if re.search(r"\bDROP\s+TABLE\b", upper) and "IF EXISTS" not in upper:
            findings.append(DdlFinding(
                "DDL001", "HIGH", filename, idx,
                "DROP TABLE without IF EXISTS can abort rollouts on partially provisioned environments.",
                "Use DROP TABLE IF EXISTS <table_name>;",
            ))
        if re.search(r"\bALTER\s+TABLE\b.*\bDROP\s+COLUMN\b", upper):
            findings.append(DdlFinding(
                "DDL002", "HIGH", filename, idx,
                "DROP COLUMN is irreversible and breaks older running application instances during rolling deploys.",
                "Use an expand-and-contract migration across two releases.",
            ))
        if re.search(r"^\s*(DELETE\s+FROM|UPDATE\s+\w+)\b", upper) and "WHERE" not in upper:
            findings.append(DdlFinding(
                "DDL003", "CRITICAL", filename, idx,
                "Unqualified DELETE/UPDATE statement without a WHERE clause affects every row.",
                "Add an explicit WHERE predicate or use TRUNCATE intentionally in a separate maintenance script.",
            ))
        if re.search(r"\bCREATE\s+TABLE\b", upper) and "IF NOT EXISTS" not in upper:
            findings.append(DdlFinding(
                "DDL004", "LOW", filename, idx,
                "CREATE TABLE without IF NOT EXISTS is not idempotent if replayed.",
                "Prefer CREATE TABLE IF NOT EXISTS <table_name> (...);",
            ))
    return findings


def lint_migrations_dir(migrations_dir: str | pathlib.Path) -> list[DdlFinding]:
    root = pathlib.Path(migrations_dir)
    out: list[DdlFinding] = []
    for sql_file in sorted(root.glob("*.sql")):
        text = sql_file.read_text(encoding="utf-8")
        # Only lint the -- up section so intentional DROP TABLE in -- down does not false-positive
        up_sql = text.split("-- down")[0]
        out.extend(lint_sql_text(up_sql, filename=sql_file.name))
    return out
