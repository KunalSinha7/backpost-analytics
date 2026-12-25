"""Which page section each key stat is shown in (#166), as data rather than
code, so groups can change, and a new provider's stats can be placed, without
a deploy. The stats themselves are defined in api.services.event_counts;
membership is by stat name. A stat without a row is shown in an "Other"
section, never hidden.

Rows are keyed by the stat's name, so renaming or adding a key stat in code
needs a data migration that renames or inserts its stat_group_member row
(test_every_key_stat_is_placed_in_a_section fails until it does).
"""

import uuid

from sqlmodel import Field, SQLModel


class StatGroup(SQLModel, table=True):
    """A page section, such as Attacking."""

    __tablename__ = "stat_group"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str = Field(max_length=100, unique=True)
    # Sections are shown in ascending order.
    position: int


class StatGroupMember(SQLModel, table=True):
    """A key stat's place in one section, and its column order there. A
    stat can be in several sections, such as goals in Overview and Attacking."""

    __tablename__ = "stat_group_member"
    # A key stat's name, such as "Tackles won", or "xG" / "xGA".
    stat_name: str = Field(max_length=100, primary_key=True)
    group_id: uuid.UUID = Field(
        foreign_key="stat_group.id", primary_key=True, index=True, ondelete="CASCADE"
    )
    position: int
