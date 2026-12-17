"""Report-only migration validation for canonical JSONL stores."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError


class MigrationFinding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(min_length=1)
    message: str = Field(min_length=1)
    line: int | None = Field(default=None, ge=1)


class MigrationReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    source: str
    destination: str
    records: int = Field(ge=0)
    passed: bool
    findings: tuple[MigrationFinding, ...] = ()


def validate_jsonl_migration(
    source: Path,
    destination: Path,
    model: type[BaseModel],
    *,
    transform: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
) -> MigrationReport:
    """Validate a proposed JSONL migration without reading or writing destination data."""
    findings: list[MigrationFinding] = []
    records = 0
    identifiers: set[str] = set()
    if not source.is_file():
        findings.append(
            MigrationFinding(code="source_missing", message="migration source does not exist")
        )
        return MigrationReport(
            source=str(source),
            destination=str(destination),
            records=0,
            passed=False,
            findings=tuple(findings),
        )
    if source.resolve() == destination.resolve():
        findings.append(
            MigrationFinding(
                code="destination_aliases_source",
                message="migration destination must not alias the source",
            )
        )
    if destination.exists():
        findings.append(
            MigrationFinding(
                code="destination_exists",
                message="migration validator refuses to overwrite an existing destination",
            )
        )
    with source.open("r", encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, start=1):
            if not line.strip():
                continue
            try:
                raw = json.loads(line)
                candidate = transform(dict(raw)) if transform is not None else raw
                record = model.model_validate(candidate)
            except (json.JSONDecodeError, TypeError, ValueError, ValidationError) as exc:
                findings.append(
                    MigrationFinding(
                        code="invalid_record",
                        message=type(exc).__name__,
                        line=line_number,
                    )
                )
                continue
            record_id = getattr(record, "event_id", None) or getattr(record, "record_id", None)
            if record_id is not None:
                if record_id in identifiers:
                    findings.append(
                        MigrationFinding(
                            code="duplicate_record_id",
                            message=f"duplicate record ID: {record_id}",
                            line=line_number,
                        )
                    )
                identifiers.add(record_id)
            records += 1
    return MigrationReport(
        source=str(source),
        destination=str(destination),
        records=records,
        passed=not findings,
        findings=tuple(findings),
    )
