"""CSV parsing and validation for Workflow 5 (Phase 4).

Pure functions — no database access, no I/O. The service layer passes
in the set of ``event_id`` values that already exist for the website so
a re-import is detected as duplicates (idempotency) without this
module knowing about SQLAlchemy.

Canonical event schema (master prompt, Workflow 5):
``event_id``, ``case_id``, ``activity``, ``timestamp`` (required),
``page_url``, ``resource``, ``attributes`` (optional). ``case_id`` is a
process case / session, not necessarily a real customer identity.
Source columns may use the aliases in ``FIELD_ALIASES`` — e.g. a
``session_id`` column maps to ``case_id`` and an ``event_type`` column
maps to ``activity``. Unmapped source columns are not discarded: their
values are collected into the event's ``attributes`` object.

Validation rules (each failure is one ImportError with a stable code):
- ``missing_required`` — a required canonical field is unmapped, or
  its value is empty in the row.
- ``invalid_timestamp`` — the timestamp cannot be parsed as ISO 8601.
  Naive timestamps are read as UTC; everything is normalized to UTC.
- ``invalid_url`` — ``page_url`` is present but not an http(s) URL.
- ``invalid_attributes`` — a mapped ``attributes`` column is present
  but is not a JSON object.
- ``duplicate_event_id`` — the ``event_id`` already appeared earlier
  in this file, or already exists for this website (re-import).
- ``value_too_long`` — a field value exceeds its maximum length.
- ``out_of_order`` — within one ``case_id``, a row's timestamp is
  earlier than a previous row's timestamp in file order (Workflow 5
  step 10, "checks event ordering"). Only rows that are otherwise
  valid take part in the ordering check, so one bad row cannot make
  the rows after it look out of order.

Blank lines are skipped and do not count towards ``total_rows``.
"""

from __future__ import annotations

import csv
import io
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import urlparse

# Canonical fields that must be mapped and non-empty in every row.
REQUIRED_FIELDS = ("event_id", "case_id", "activity", "timestamp")

# Every canonical field, in the order the mapping UI should offer them.
CANONICAL_FIELDS = (
    "event_id",
    "case_id",
    "activity",
    "timestamp",
    "page_url",
    "resource",
    "resource_role",
    "attributes",
)

# Normalized source header -> canonical field. Normalization is
# lowercase, stripped, spaces/dashes turned into underscores.
FIELD_ALIASES: dict[str, str] = {
    "event_id": "event_id",
    "eventid": "event_id",
    "id": "event_id",
    "case_id": "case_id",
    "caseid": "case_id",
    "case": "case_id",
    "session_id": "case_id",
    "sessionid": "case_id",
    "session": "case_id",
    "user_id": "case_id",
    "userid": "case_id",
    "activity": "activity",
    "event_type": "activity",
    "eventtype": "activity",
    "event": "activity",
    "action": "activity",
    "timestamp": "timestamp",
    "time": "timestamp",
    "event_time": "timestamp",
    "eventtime": "timestamp",
    "created_at": "timestamp",
    "occurred_at": "timestamp",
    "date": "timestamp",
    "page_url": "page_url",
    "pageurl": "page_url",
    "page": "page_url",
    "url": "page_url",
    "resource": "resource",
    "actor": "resource",
    "user": "resource",
    "agent": "resource",
    "order_id": "case_id",
    "order_code": "case_id",
    "order_number": "case_id",
    "ma_don": "case_id",
    "ma_don_hang": "case_id",
    "ma_case": "case_id",
    "hoat_dong": "activity",
    "buoc": "activity",
    "trang_thai": "activity",
    "status": "activity",
    "thoi_gian": "timestamp",
    "thoi_diem": "timestamp",
    "completed_at": "timestamp",
    "finished_at": "timestamp",
    "nguoi_thuc_hien": "resource",
    "nhan_vien": "resource",
    "employee": "resource",
    "staff": "resource",
    "assignee": "resource",
    "owner": "resource",
    "resource_role": "resource_role",
    "role": "resource_role",
    "vai_tro": "resource_role",
    "department": "resource_role",
    "phong_ban": "resource_role",
    "attributes": "attributes",
    "metadata": "attributes",
    "extra": "attributes",
    "properties": "attributes",
}

MAX_FIELD_LENGTH = {
    "event_id": 200,
    "case_id": 200,
    "activity": 200,
    "resource": 500,
    "resource_role": 200,
    "page_url": 2000,
}


# Known purchase + post-purchase activity spellings (EN/VI, snake_case
# or free text) normalized to one canonical lifecycle vocabulary.
# Unknown activities are kept verbatim — importing a shop's own step
# names must never silently rewrite them.
ACTIVITY_ALIASES: dict[str, str] = {
    "product_viewed": "Product Viewed",
    "page_view": "Product Viewed",
    "view_product": "Product Viewed",
    "xem_san_pham": "Product Viewed",
    "added_to_cart": "Added to Cart",
    "add_to_cart": "Added to Cart",
    "them_vao_gio_hang": "Added to Cart",
    "them_vao_gio": "Added to Cart",
    "checkout_started": "Checkout Started",
    "begin_checkout": "Checkout Started",
    "bat_dau_thanh_toan": "Checkout Started",
    "payment_initiated": "Payment Initiated",
    "add_payment_info": "Payment Initiated",
    "khoi_tao_thanh_toan": "Payment Initiated",
    "payment_failed": "Payment Failed",
    "thanh_toan_that_bai": "Payment Failed",
    "order_completed": "Order Completed",
    "purchase": "Order Completed",
    "hoan_tat_don_hang": "Order Completed",
    "dat_hang_thanh_cong": "Order Completed",
    "order_confirmed": "Order Confirmed",
    "confirm_order": "Order Confirmed",
    "xac_nhan_don": "Order Confirmed",
    "xac_nhan_don_hang": "Order Confirmed",
    "order_packed": "Order Packed",
    "packing": "Order Packed",
    "packed": "Order Packed",
    "dong_goi": "Order Packed",
    "dong_goi_don_hang": "Order Packed",
    "order_shipped": "Order Shipped",
    "shipped": "Order Shipped",
    "shipping": "Order Shipped",
    "dang_giao_hang": "Order Shipped",
    "giao_hang": "Order Shipped",
    "ban_giao_van_chuyen": "Order Shipped",
    "order_delivered": "Order Delivered",
    "delivered": "Order Delivered",
    "giao_thanh_cong": "Order Delivered",
    "da_giao_hang": "Order Delivered",
    "delivery_failed": "Delivery Failed",
    "giao_that_bai": "Delivery Failed",
    "giao_hang_that_bai": "Delivery Failed",
    "refund_completed": "Refund Completed",
    "refunded": "Refund Completed",
    "refund": "Refund Completed",
    "hoan_tien": "Refund Completed",
    "da_hoan_tien": "Refund Completed",
    "support_requested": "Support Requested",
    "support_request": "Support Requested",
    "yeu_cau_ho_tro": "Support Requested",
    "lien_he_ho_tro": "Support Requested",
}


def _fold(value: str) -> str:
    """Lowercase, strip accents, and collapse separators to '_'."""
    decomposed = unicodedata.normalize("NFKD", value.strip().lower().replace("đ", "d"))
    ascii_only = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "_", ascii_only).strip("_")


def normalize_activity(activity: str) -> str:
    return ACTIVITY_ALIASES.get(_fold(activity), activity.strip())


def normalize_header(header: str) -> str:
    return _fold(header)


def detect_columns(content: bytes) -> list[str]:
    """Return the CSV header columns, in file order.

    Raises ValueError on anything that is not a usable CSV file: empty
    content, undecodable text, a missing header, empty or duplicate
    header names.
    """
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("File is not valid UTF-8 text") from exc
    if not text.strip():
        raise ValueError("File is empty")
    reader = csv.reader(io.StringIO(text))
    try:
        header = next(reader)
    except StopIteration as exc:
        raise ValueError("File has no header row") from exc
    columns = [name.strip() for name in header]
    if not columns or all(not name for name in columns):
        raise ValueError("File has no header row")
    if any(not name for name in columns):
        raise ValueError("Header contains an empty column name")
    if len(set(columns)) != len(columns):
        raise ValueError("Header contains duplicate column names")
    return columns


def suggest_mapping(columns: list[str]) -> dict[str, str]:
    """Auto-suggest a mapping from source columns to canonical fields
    using the alias table. A canonical field is suggested at most once
    (first matching column wins); unmatched columns are left unmapped
    and become ``attributes`` at import time."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for column in columns:
        canonical = FIELD_ALIASES.get(normalize_header(column))
        if canonical is not None and canonical not in used:
            mapping[column] = canonical
            used.add(canonical)
    return mapping


def parse_timestamp(raw: str) -> datetime:
    """Parse an ISO 8601 timestamp and normalize it to aware UTC.
    Raises ValueError on unparseable input."""
    value = raw.strip()
    if not value:
        raise ValueError("timestamp is empty")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"timestamp {value!r} is not a valid ISO 8601 timestamp") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


@dataclass
class RowError:
    row_number: int  # 1-based data-row number in the file (header is row 1)
    event_id: str | None
    code: str
    field: str | None
    message: str


@dataclass
class ValidationResult:
    total_rows: int = 0
    valid_rows: int = 0
    invalid_rows: int = 0
    duplicate_rows: int = 0
    error_breakdown: dict[str, int] = field(default_factory=dict)
    errors: list[RowError] = field(default_factory=list)
    valid_events: list[dict] = field(default_factory=list)


def validate_mapping(columns: list[str], mapping: dict[str, str]) -> None:
    """Validate a caller-supplied mapping before any row is read.
    Raises ValueError with a human-readable reason."""
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError("mapping must be a non-empty object")
    for source, canonical in mapping.items():
        if source not in columns:
            raise ValueError(f"mapping refers to unknown column {source!r}")
        if canonical not in CANONICAL_FIELDS:
            raise ValueError(f"mapping refers to unknown canonical field {canonical!r}")
    targets = list(mapping.values())
    if len(set(targets)) != len(targets):
        raise ValueError("two source columns cannot map to the same canonical field")
    missing = [f for f in REQUIRED_FIELDS if f not in targets]
    if missing:
        raise ValueError("mapping must include the required fields: " + ", ".join(missing))


def validate_rows(
    content: bytes,
    mapping: dict[str, str],
    existing_event_ids: set[str],
    max_rows: int,
) -> ValidationResult:
    """Validate every data row against the mapping. Returns the
    validation result; valid rows are returned as normalized event
    dicts ready to insert (timestamps are aware UTC datetimes)."""
    columns = detect_columns(content)
    validate_mapping(columns, mapping)
    text = content.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))

    result = ValidationResult()
    seen_event_ids: set[str] = set()
    last_timestamp_by_case: dict[str, datetime] = {}
    # Reverse mapping: canonical field -> source column.
    source_for = {canonical: source for source, canonical in mapping.items()}
    unmapped = [c for c in columns if c not in mapping]

    for offset, raw_row in enumerate(reader):
        row_number = offset + 2  # header is row 1
        if raw_row is None or all(
            value is None or str(value).strip() == "" for value in raw_row.values()
        ):
            continue  # blank line: skipped, not counted
        result.total_rows += 1
        if result.total_rows > max_rows:
            raise ValueError(
                f"File has more than {max_rows} data rows; split it into smaller imports"
            )
        row_errors: list[RowError] = []

        def add_error(code: str, field_name: str | None, message: str) -> None:
            row_errors.append(
                RowError(
                    row_number=row_number,
                    event_id=_cell(raw_row, source_for.get("event_id")),
                    code=code,
                    field=field_name,
                    message=message,
                )
            )

        def _cell(row: dict, column: str | None) -> str | None:
            if column is None:
                return None
            value = row.get(column)
            if value is None:
                return None
            value = str(value).strip()
            return value if value else None

        values: dict[str, str | None] = {
            f: _cell(raw_row, source_for.get(f)) for f in CANONICAL_FIELDS if f != "attributes"
        }
        for required in REQUIRED_FIELDS:
            if not values.get(required):
                add_error(
                    "missing_required",
                    required,
                    f"Required field {required!r} is empty in this row",
                )
        for fname, limit in MAX_FIELD_LENGTH.items():
            if values.get(fname) and len(values[fname]) > limit:  # type: ignore[arg-type]
                add_error(
                    "value_too_long",
                    fname,
                    f"Field {fname!r} exceeds {limit} characters",
                )
        event_id = values.get("event_id")
        if event_id:
            if event_id in seen_event_ids or event_id in existing_event_ids:
                add_error(
                    "duplicate_event_id",
                    "event_id",
                    f"event_id {event_id!r} already exists for this website",
                )
            else:
                seen_event_ids.add(event_id)

        timestamp: datetime | None = None
        if values.get("timestamp"):
            try:
                timestamp = parse_timestamp(values["timestamp"])  # type: ignore[arg-type]
            except ValueError as exc:
                add_error("invalid_timestamp", "timestamp", str(exc))
        page_url = values.get("page_url")
        if page_url:
            parsed = urlparse(page_url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                add_error(
                    "invalid_url",
                    "page_url",
                    f"page_url {page_url!r} is not an http(s) URL",
                )

        attributes: dict = {}
        attributes_raw = _cell(raw_row, source_for.get("attributes"))
        if attributes_raw:
            try:
                decoded = json.loads(attributes_raw)
            except json.JSONDecodeError as exc:
                add_error(
                    "invalid_attributes",
                    "attributes",
                    f"attributes is not valid JSON: {exc.msg}",
                )
                decoded = None
            if decoded is not None:
                if not isinstance(decoded, dict):
                    add_error(
                        "invalid_attributes",
                        "attributes",
                        "attributes must be a JSON object",
                    )
                else:
                    attributes.update(decoded)
        if values.get("resource_role"):
            attributes["resource_role"] = values["resource_role"]
        for column in unmapped:
            value = _cell(raw_row, column)
            if value is not None:
                attributes[column] = value

        # Ordering is checked against previously valid rows only, so a
        # row that already failed another check cannot make later rows
        # look out of order.
        if timestamp is not None and values.get("case_id") and not row_errors:
            previous = last_timestamp_by_case.get(values["case_id"])  # type: ignore[arg-type]
            if previous is not None and timestamp < previous:
                add_error(
                    "out_of_order",
                    "timestamp",
                    "timestamp is earlier than a previous event in the same case",
                )
            else:
                last_timestamp_by_case[values["case_id"]] = timestamp  # type: ignore[arg-type]

        if row_errors:
            result.invalid_rows += 1
            if any(e.code == "duplicate_event_id" for e in row_errors):
                result.duplicate_rows += 1
            for error in row_errors:
                result.error_breakdown[error.code] = result.error_breakdown.get(error.code, 0) + 1
            result.errors.extend(row_errors)
        else:
            result.valid_rows += 1
            result.valid_events.append(
                {
                    "event_id": event_id,
                    "case_id": values["case_id"],
                    "activity": normalize_activity(values["activity"]),  # type: ignore[arg-type]
                    "timestamp": timestamp,
                    "page_url": page_url,
                    "resource": values.get("resource"),
                    "attributes": attributes,
                }
            )
    return result
