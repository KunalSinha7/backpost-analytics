from sqlalchemy import Boolean, Float, String
from sqlmodel.sql.sqltypes import AutoString

from app.core.event_fields import (
    EVENT_FLAGS,
    EVENT_NUMERIC_FIELDS,
    EVENT_QUALIFIERS,
    PROMOTED_EVENT_FIELDS,
)
from app.core.models.event import Event


def test_event_field_counts_and_uniqueness() -> None:
    assert len(EVENT_QUALIFIERS) == 21
    assert len(EVENT_FLAGS) == 33
    assert len(EVENT_NUMERIC_FIELDS) == 3
    assert len(PROMOTED_EVENT_FIELDS) == 56

    assert len(set(EVENT_QUALIFIERS)) == len(EVENT_QUALIFIERS)
    assert len(set(EVENT_FLAGS)) == len(EVENT_FLAGS)
    assert len(set(EVENT_NUMERIC_FIELDS)) == len(EVENT_NUMERIC_FIELDS)
    assert len(set(PROMOTED_EVENT_FIELDS)) == len(PROMOTED_EVENT_FIELDS)


def test_promoted_event_fields_composition() -> None:
    assert "under_pressure" in EVENT_FLAGS
    assert "under_pressure" not in PROMOTED_EVENT_FIELDS
    assert set(PROMOTED_EVENT_FIELDS) == (
        set(EVENT_QUALIFIERS)
        | (set(EVENT_FLAGS) - {"under_pressure"})
        | set(EVENT_NUMERIC_FIELDS)
    )


def test_event_columns_match_declared_types() -> None:
    columns = Event.__table__.columns

    for field in EVENT_QUALIFIERS:
        assert field in columns, f"missing column {field}"
        assert isinstance(columns[field].type, String | AutoString), (
            f"{field} expected String/AutoString, got {type(columns[field].type)}"
        )

    for field in EVENT_FLAGS:
        assert field in columns, f"missing column {field}"
        assert isinstance(columns[field].type, Boolean), (
            f"{field} expected Boolean, got {type(columns[field].type)}"
        )

    for field in EVENT_NUMERIC_FIELDS:
        assert field in columns, f"missing column {field}"
        assert isinstance(columns[field].type, Float), (
            f"{field} expected Float, got {type(columns[field].type)}"
        )
