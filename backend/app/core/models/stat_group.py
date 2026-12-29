"""Which page section each stat is shown in (#166), as data rather than
code, so groups can change, and a new provider's stats can be placed, without
a deploy. The stats themselves live in `stat_definition`; membership is by
`stat_key`. A stat without a row is shown in an "Other" section, never hidden.
"""

import uuid

from sqlalchemy import Column, ForeignKey, String
from sqlmodel import Field, SQLModel


class StatGroup(SQLModel, table=True):
    """A page section, such as Attacking."""

    __tablename__ = "stat_group"
    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    name: str = Field(max_length=100, unique=True)
    position: int


class StatGroupMember(SQLModel, table=True):
    """A stat's place in one section, and its column order there. A stat can
    be in several sections, such as goals in Overview and Attacking."""

    __tablename__ = "stat_group_member"
    stat_key: str = Field(
        sa_column=Column(
            String(100),
            ForeignKey(
                "stat_definition.key",
                ondelete="CASCADE",
                onupdate="CASCADE",
            ),
            primary_key=True,
        )
    )
    group_id: uuid.UUID = Field(
        foreign_key="stat_group.id", primary_key=True, index=True, ondelete="CASCADE"
    )
    position: int
