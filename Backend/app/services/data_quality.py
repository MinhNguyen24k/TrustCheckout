"""CSV validation / normalisation (Phase 4).

Pure logic — no database, no HTTP — so it is unit-testable on its
own and shared by the mapping dry-run and the import worker (same
code path, same results).

Policy (decided, see docs/decisions/phase4-data-management.md):
- QUARANTINE, don't reject: valid rows are imported, bad rows are
  listed in the validation-error report. A file with zero valid
  rows fails the job.
- Parsing is Python stdlib ``csv`` (streaming, low memory); no
  pandas in Phase 4.
- ``event_id`` is optional in the mapping: when unmapped or empty,
  a deterministic ``row-{dataset_id}-{row_number}`` is generated.
- Timestamps are parsed as ISO 8601 plus ``%Y-%m-%d %H:%M:%S``,
  ``%d/%m/%Y %H:%M`` and epoch seconds, then normalised to UTC.
- Out-of-order timestamps per ``case_id`` are a WARNING counted in
  the report — those rows are still valid and imported.
- ``row_number`` is the 1-based data-row number (the header row is
  not counted).
"""

import csv
import json
import re
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TextIO

from app.models.data import CANONICAL_FIELDS, REQUIRED_CANONICAL_FIELDS

MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_ROWS = 100_000

# Canonical fields whose value must be non-empty for a row to be valid.
_TIMESTAMP_FORMATS: tuple[str, ...] = ("%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M")
_EPOCH_RE = re.compile(r"^-?\d+(\.\d+)?$")


@dataclass
class RowError:
    row_number: int
    field: str | None
    code: str
    message: str


@dataclass
class ValidationSummary:
    total_rows: int = 0
    valid_rows: int = 0
    invalid_rows: int = 0
    missing_by_field: dict[str, int] = field(default_factory=dict)
    duplicate_event_ids: int = 0
    out_of_order_events: int = 0
    errors: list[RowError] = field(default_factory=list)


@dataclass
class ValidRow:
    """One row that passed validation, normalised to canonical fields."""

    row_number: int
    event_id: str
    case_id: str
    activity: str
    timestamp: datetime
    page_url: str | None = None
    resource: str | None = None
    attributes: dict | None = None


def parse_timestamp(value: str) -> datetime | None:
    """Parse a timestamp string into an aware UTC datetime.

    Accepts ISO 8601 (with ``Z`` or an offset, date-only included),
    ``%Y-%m-%d %H:%M:%S``, ``%d/%m/%Y %H:%M`` and epoch seconds
    (integer or float). Naive values are read as UTC. Returns None
    when the value cannot be parsed.
    """
    text = value.strip()
    if not text:
        return None
    if _EPOCH_RE.match(text):
        try:
            return datetime.fromtimestamp(float(text), tz=UTC)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        parsed = datetime.fromisoformat(text)  # 3.11+ parses "Z" natively
    except ValueError:
        parsed = None
        for fmt in _TIMESTAMP_FORMATS:
            try:
                parsed = datetime.strptime(text, fmt)
                break
            except ValueError:
                continue
        if parsed is None:
            return None
    if parsed.tzinfo is None:
        # Naive values are read as UTC (contract) — astimezone()
        # would instead assume local time, which is wrong here.
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def validate_mapping(mapping: dict[str, str], columns: list[str]) -> list[str]:
    """Return a list of human-readable problems with a mapping
    (empty = valid). Checks: keys must be real CSV columns, values
    must be canonical fields, no canonical field mapped twice, and
    all REQUIRED canonical fields (case_id, activity, timestamp)
    must be present."""
    problems: list[str] = []
    if not isinstance(mapping, dict) or not mapping:
        return ["mapping must be a non-empty object"]
    columns_set = set(columns)
    seen_targets: dict[str, str] = {}
    for csv_col, canonical in mapping.items():
        if csv_col not in columns_set:
            problems.append(f"column '{csv_col}' is not present in the uploaded file")
        if canonical not in CANONICAL_FIELDS:
            problems.append(f"'{canonical}' is not a canonical field")
            continue
        if canonical in seen_targets:
            problems.append(
                f"canonical field '{canonical}' is mapped from both "
                f"'{seen_targets[canonical]}' and '{csv_col}'"
            )
        seen_targets[canonical] = csv_col
    for required in sorted(REQUIRED_CANONICAL_FIELDS):
        if required not in seen_targets:
            problems.append(f"required canonical field '{required}' is not mapped")
    return problems


def detect_columns(text_stream: TextIO) -> list[str]:
    """Read the header row of a CSV stream. Raises ValueError with
    a clear message for an empty file, a missing header or duplicate
    column names."""
    reader = csv.reader(text_stream)
    try:
        header = next(reader)
    except StopIteration:
        raise ValueError("CSV file is empty") from None
    header = [col.strip() for col in header]
    if not header or all(not col for col in header):
        raise ValueError("CSV file has no header row")
    seen: set[str] = set()
    for col in header:
        if not col:
            raise ValueError("CSV header contains an empty column name")
        if col in seen:
            raise ValueError(f"CSV header contains duplicate column '{col}'")
        seen.add(col)
    return header


def _parse_attributes(raw: str | None) -> tuple[dict | None, bool]:
    """Normalise the attributes column. Empty -> None (valid).
    JSON object -> that object. Other JSON values / plain text ->
    ``{"raw": <value>}`` is NOT used for JSON non-objects: a JSON
    value that is not an object is an ``invalid_type`` error.
    Plain (non-JSON) text is stored as ``{"raw": value}``."""
    if raw is None:
        return None, False
    text = raw.strip()
    if not text:
        return None, False
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return {"raw": text}, False
    if isinstance(parsed, dict):
        return parsed, False
    return None, True


def validate_rows(
    text_stream: TextIO,
    *,
    mapping: dict[str, str],
    dataset_id: uuid.UUID,
) -> tuple[ValidationSummary, list[ValidRow]]:
    """Stream-validate a CSV against a mapping.

    Returns (summary, valid_rows). ``valid_rows`` holds the
    normalised rows the worker inserts; ``summary.errors`` holds
    every quarantined row. Enforces the MAX_ROWS cap: when the file
    has more than 100,000 data rows, validation stops with a
    ``ValueError`` (the caller turns it into a 400 / failed job).
    """
    summary = ValidationSummary()
    valid: list[ValidRow] = []
    seen_event_ids: set[str] = set()
    last_ts_by_case: dict[str, datetime] = {}
    # Invert the mapping: canonical field -> csv column.
    inverse = {canonical: csv_col for csv_col, canonical in mapping.items()}
    reader = csv.DictReader(text_stream)
    for row_number, raw_row in enumerate(reader, start=1):
        if row_number > MAX_ROWS:
            raise ValueError(
                f"CSV has more than {MAX_ROWS} rows (limit is {MAX_ROWS})"
            )
        summary.total_rows += 1
        row_errors: list[RowError] = []
        values: dict[str, str | None] = {}
        for canonical in CANONICAL_FIELDS:
            csv_col = inverse.get(canonical)
            raw = raw_row.get(csv_col) if csv_col else None
            values[canonical] = raw.strip() if isinstance(raw, str) else raw
        for required in sorted(REQUIRED_CANONICAL_FIELDS):
            value = values.get(required)
            if value is None or value == "":
                row_errors.append(
                    RowError(row_number, required, "missing_required",
                             f"Required field '{required}' is missing or empty")
                )
                summary.missing_by_field[required] = (
                    summary.missing_by_field.get(required, 0) + 1
                )
        timestamp: datetime | None = None
        if not any(e.field == "timestamp" for e in row_errors):
            timestamp = parse_timestamp(values["timestamp"] or "")
            if timestamp is None:
                row_errors.append(
                    RowError(row_number, "timestamp", "invalid_timestamp",
                             f"Timestamp '{values['timestamp']}' could not be parsed")
                )
        event_id = values.get("event_id") or ""
        if event_id:
            if event_id in seen_event_ids:
                row_errors.append(
                    RowError(row_number, "event_id", "duplicate_event_id",
                             f"Duplicate event_id '{event_id}' (first occurrence wins)")
                )
                summary.duplicate_event_ids += 1
            else:
                seen_event_ids.add(event_id)
        else:
            event_id = f"row-{dataset_id}-{row_number}"
            seen_event_ids.add(event_id)
        attributes, attributes_invalid = _parse_attributes(values.get("attributes"))
        if attributes_invalid:
            row_errors.append(
                RowError(row_number, "attributes", "invalid_type",
                         "Attributes must be a JSON object when it holds JSON")
            )
        if row_errors:
            summary.invalid_rows += 1
            summary.errors.extend(row_errors)
            continue
        assert timestamp is not None  # guarded by the error check above
        case_id = values["case_id"] or ""
        last_ts = last_ts_by_case.get(case_id)
        if last_ts is not None and timestamp < last_ts:
            summary.out_of_order_events += 1
        last_ts_by_case[case_id] = max(timestamp, last_ts) if last_ts else timestamp
        valid.append(
            ValidRow(
                row_number=row_number,
                event_id=event_id,
                case_id=case_id,
                activity=values["activity"] or "",
                timestamp=timestamp,
                page_url=values.get("page_url") or None,
                resource=values.get("resource") or None,
                attributes=attributes,
            )
        )
    summary.valid_rows = len(valid)
    return summary, valid
