import uuid
from datetime import datetime

from sqlalchemy import DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel


class Position(SQLModel, table=True):
    """A playing position, e.g. "Right Center Forward" (24 values in StatsBomb).

    Carries source columns like `team` and `player` rather than a bare name:
    position vocabularies are provider-specific, so a second source's id `1`
    is not this source's id `1`.
    """

    # Mirrors the migration's constraint so autogenerate does not emit a DROP
    # for a constraint the model metadata does not know about.
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_position_source_ext"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    source_id: uuid.UUID = Field(foreign_key="data_source.id", index=True)
    external_id: str = Field(max_length=64)
    name: str = Field(max_length=100, index=True)
    # fetched_at of the raw payload these attributes came from (#130): a
    # transform overwrites them only with a more recently fetched payload's.
    attrs_fetched_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore
    )
