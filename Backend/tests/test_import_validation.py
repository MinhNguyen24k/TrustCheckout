"""Unit tests for the pure CSV validation module (Phase 4).

No database, no HTTP — these test parsing, mapping, timestamp
normalization, duplicate detection and the error codes directly.
"""

from __future__ import annotations

import pytest

from app.services import import_validation as validation

MAPPING = {
    "event_id": "event_id",
    "session_id": "case_id",
    "event_type": "activity",
    "timestamp": "timestamp",
}


def _csv(header: str, *rows: str) -> bytes:
    return ("\n".join([header, *rows]) + "\n").encode()


def test_detect_columns_and_suggested_mapping():
    content = _csv(
        "event_id,session_id,event_type,timestamp,page_url,extra_note",
        "e-1,s-1,View,2026-01-01T00:00:00Z,https://x.example.com,hi",
    )
    columns = validation.detect_columns(content)
    assert columns == [
        "event_id",
        "session_id",
        "event_type",
        "timestamp",
        "page_url",
        "extra_note",
    ]
    assert validation.suggest_mapping(columns) == {
        "event_id": "event_id",
        "session_id": "case_id",
        "event_type": "activity",
        "timestamp": "timestamp",
        "page_url": "page_url",
    }


def test_detect_columns_rejects_empty_duplicate_and_non_utf8():
    with pytest.raises(ValueError, match="empty"):
        validation.detect_columns(b"")
    with pytest.raises(ValueError, match="duplicate"):
        validation.detect_columns(b"a,a\n1,2\n")
    with pytest.raises(ValueError, match="empty column"):
        validation.detect_columns(b"a,,b\n1,2,3\n")
    with pytest.raises(ValueError, match="UTF-8"):
        validation.detect_columns(b"\xff\xfe not utf8")


def test_validate_mapping_requires_required_fields_and_known_columns():
    with pytest.raises(ValueError, match="required fields"):
        validation.validate_mapping(["event_id", "timestamp"], {"event_id": "event_id"})
    with pytest.raises(ValueError, match="unknown column"):
        validation.validate_mapping(["event_id"], {"event_id": "event_id", "nope": "case_id"})
    with pytest.raises(ValueError, match="unknown canonical field"):
        validation.validate_mapping(["event_id"], {"event_id": "banana"})
    with pytest.raises(ValueError, match="same canonical field"):
        validation.validate_mapping(
            ["a", "b"],
            {"a": "event_id", "b": "event_id"},
        )


def test_timestamp_parsing_normalizes_to_utc():
    assert validation.parse_timestamp("2026-11-01T10:00:00Z").isoformat() == (
        "2026-11-01T10:00:00+00:00"
    )
    # +02:00 becomes 08:00 UTC.
    assert validation.parse_timestamp("2026-11-01T10:00:00+02:00").isoformat() == (
        "2026-11-01T08:00:00+00:00"
    )
    # Naive timestamps are read as UTC.
    assert validation.parse_timestamp("2026-11-01 10:00:00").isoformat() == (
        "2026-11-01T10:00:00+00:00"
    )
    with pytest.raises(ValueError, match="not a valid ISO 8601"):
        validation.parse_timestamp("yesterday")


def test_valid_rows_and_unmapped_columns_become_attributes():
    content = _csv(
        "event_id,session_id,event_type,timestamp,note",
        "e-1,s-1,Product Viewed,2026-11-01T10:00:00Z,hello",
        "e-2,s-1,Added to Cart,2026-11-01T12:05:00+02:00,",
    )
    result = validation.validate_rows(content, MAPPING, set(), 1000)
    assert result.total_rows == 2
    assert result.valid_rows == 2
    assert result.invalid_rows == 0
    assert result.errors == []
    first, second = result.valid_events
    assert first["attributes"] == {"note": "hello"}
    assert first["timestamp"].isoformat() == "2026-11-01T10:00:00+00:00"
    assert second["attributes"] == {}
    assert second["timestamp"].isoformat() == "2026-11-01T10:05:00+00:00"


def test_duplicate_within_file_and_against_existing_events():
    content = _csv(
        "event_id,session_id,event_type,timestamp",
        "e-1,s-1,View,2026-11-01T10:00:00Z",
        "e-1,s-1,View,2026-11-01T10:01:00Z",
        "e-9,s-1,View,2026-11-01T10:02:00Z",
    )
    result = validation.validate_rows(content, MAPPING, {"e-9"}, 1000)
    assert result.total_rows == 3
    assert result.valid_rows == 1
    assert result.invalid_rows == 2
    assert result.duplicate_rows == 2
    assert result.error_breakdown == {"duplicate_event_id": 2}
    assert {e.row_number for e in result.errors} == {3, 4}


def test_missing_fields_bad_timestamp_bad_url_and_attributes_json():
    content = _csv(
        "event_id,session_id,event_type,timestamp,page_url,attributes",
        "e-1,s-1,,2026-11-01T10:00:00Z,https://x.example.com,",
        "e-2,s-1,View,not-a-time,https://x.example.com,",
        "e-3,s-1,View,2026-11-01T10:00:00Z,notaurl,",
        'e-4,s-1,View,2026-11-01T10:00:00Z,https://x.example.com,"{bad json"',
        'e-5,s-1,View,2026-11-01T10:00:00Z,https://x.example.com,"[1, 2]"',
    )
    mapping = {**MAPPING, "page_url": "page_url", "attributes": "attributes"}
    result = validation.validate_rows(content, mapping, set(), 1000)
    assert result.total_rows == 5
    assert result.valid_rows == 0
    assert result.error_breakdown == {
        "missing_required": 1,
        "invalid_timestamp": 1,
        "invalid_url": 1,
        "invalid_attributes": 2,
    }


def test_out_of_order_is_an_error_but_bad_rows_do_not_poison_ordering():
    content = _csv(
        "event_id,session_id,event_type,timestamp",
        "e-1,s-1,View,2026-11-01T10:00:00Z",
        "e-2,s-1,View,not-a-time",  # bad row: must not affect ordering
        "e-3,s-1,View,2026-11-01T09:00:00Z",  # earlier than 10:00 -> error
        "e-4,s-1,View,2026-11-01T10:30:00Z",  # after the max valid ts -> ok
    )
    result = validation.validate_rows(content, MAPPING, set(), 1000)
    assert result.total_rows == 4
    assert result.valid_rows == 2
    assert result.error_breakdown == {"invalid_timestamp": 1, "out_of_order": 1}
    assert [e["event_id"] for e in result.valid_events] == ["e-1", "e-4"]


def test_blank_lines_are_skipped_and_row_limit_is_enforced():
    content = _csv(
        "event_id,session_id,event_type,timestamp",
        "e-1,s-1,View,2026-11-01T10:00:00Z",
        "",
        "e-2,s-1,View,2026-11-01T10:01:00Z",
    )
    result = validation.validate_rows(content, MAPPING, set(), 1000)
    assert result.total_rows == 2
    assert result.valid_rows == 2
    with pytest.raises(ValueError, match="more than 1 data rows"):
        validation.validate_rows(content, MAPPING, set(), 1)


def test_order_lifecycle_columns_and_activity_normalization():
    content = (
        "event_id,mã đơn hàng,hoạt động,thời gian,người thực hiện,vai trò\n"
        "e1,DH1,xác nhận đơn,2026-11-02T10:00:00Z,An,Kho\n"
        "e2,DH1,đóng gói,2026-11-02T11:00:00Z,An,Kho\n"
        "e3,DH1,giao thành công,2026-11-03T11:00:00Z,Bình,Giao hàng\n"
    ).encode()
    columns = validation.detect_columns(content)
    mapping = validation.suggest_mapping(columns)
    assert mapping["mã đơn hàng"] == "case_id"
    assert mapping["người thực hiện"] == "resource"
    assert mapping["vai trò"] == "resource_role"
    result = validation.validate_rows(content, mapping, set(), 100)
    assert result.valid_rows == 3
    assert [e["activity"] for e in result.valid_events] == [
        "Order Confirmed",
        "Order Packed",
        "Order Delivered",
    ]
    assert result.valid_events[0]["attributes"]["resource_role"] == "Kho"
