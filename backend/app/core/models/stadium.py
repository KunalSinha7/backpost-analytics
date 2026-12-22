import uuid
from datetime import datetime

from sqlalchemy import DateTime, UniqueConstraint
from sqlmodel import Field, SQLModel


class Stadium(SQLModel, table=True):
    """A venue a match is played at, identified by the source's own id.

    Deferred out of the original normalization plan (issue #30): no analytics
    use case existed at the time, only the same identity argument every other
    entity here carries. Follows the same `(source_id, external_id)`
    convention as `team` / `position` rather than inventing a new one.
    """

    # Mirrors the migration's constraint so autogenerate does not emit a DROP
    # for a constraint the model metadata does not know about.
    __table_args__ = (
        UniqueConstraint("source_id", "external_id", name="uq_stadium_source_ext"),
    )
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    source_id: uuid.UUID = Field(foreign_key="data_source.id", index=True)
    external_id: str = Field(max_length=64)
    name: str = Field(max_length=255, index=True)
    # fetched_at of the raw payload these attributes came from (#130): a
    # transform overwrites them only with a more recently fetched payload's.
    attrs_fetched_at: datetime | None = Field(
        default=None,
        sa_type=DateTime(timezone=True),  # type: ignore
    )
