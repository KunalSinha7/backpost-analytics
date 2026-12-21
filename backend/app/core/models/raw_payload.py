"""The raw layer (#129): each payload as the provider sent it, so the clean
tables can be rebuilt without fetching again. See "Raw format and grain" in
docs/data-architecture.md."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import Column, DateTime, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.core.models import get_datetime_utc


class RawKind(StrEnum):
    COMPETITIONS = "competitions"
    MATCHES = "matches"
    EVENTS = "events"
    LINEUPS = "lineups"
    FRAMES = "frames"


class RawStatus(StrEnum):
    PROVISIONAL = "provisional"
    FINAL = "final"


class RawPayload(SQLModel, table=True):
    """The latest payload per `(source_id, kind, external_id)`, not a history.

    One row per match for matches, events, lineups and frames (a season's
    matches file is split per match), and one per competition season for the
    competitions list. `content_hash` is the sha256 of the payload's canonical
    JSON, so an unchanged payload is never rewritten.
    """

    __tablename__ = "raw_payload"
    __table_args__ = (UniqueConstraint("source_id", "kind", "external_id"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    source_id: uuid.UUID = Field(foreign_key="data_source.id")
    # Plain strings holding the enum values; SQLModel's default Enum type
    # would store the member names.
    kind: RawKind = Field(sa_column=Column(String(20), nullable=False))
    external_id: str = Field(max_length=64)
    payload: Any = Field(sa_column=Column(JSONB, nullable=False))
    content_hash: str = Field(max_length=64)
    # The provider's version for payloads that carry none themselves: the
    # match's `last_updated` on events and lineups rows, `last_updated_360` on
    # frames rows. Their refetch rule compares it with the match's current one.
    source_version: str | None = Field(default=None, max_length=64)
    fetched_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),  # type: ignore
    )
    status: RawStatus = Field(sa_column=Column(String(20), nullable=False))
