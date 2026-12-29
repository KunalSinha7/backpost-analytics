from enum import StrEnum

from sqlalchemy import CheckConstraint, Column, ForeignKey, Index, String, text
from sqlmodel import Field, SQLModel


class StatKind(StrEnum):
    EVENT_COUNT = "event_count"
    CALCULATED = "calculated"
    COLUMN = "column"
    FORMULA = "formula"
    COMPONENT = "component"


class StatScope(StrEnum):
    BOTH = "both"
    PLAYER = "player"
    TEAM = "team"


class StatDefinition(SQLModel, table=True):
    __tablename__ = "stat_definition"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('event_count', 'calculated', 'column', 'formula', 'component')",
            name="ck_stat_definition_kind",
        ),
        CheckConstraint(
            "scope IN ('both', 'player', 'team')",
            name="ck_stat_definition_scope",
        ),
        Index(
            "uq_stat_definition_visible_display_name",
            "display_name",
            unique=True,
            postgresql_where=text("NOT is_hidden"),
        ),
    )

    key: str = Field(max_length=100, primary_key=True)
    display_name: str = Field(max_length=100)
    kind: str = Field(max_length=20)
    scope: str = Field(max_length=10)
    decimal: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})
    ratio: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})
    keeper_only: bool = Field(
        default=False, sa_column_kwargs={"server_default": "false"}
    )
    rated_of_key: str | None = Field(
        default=None,
        sa_column=Column(
            String(100),
            ForeignKey(
                "stat_definition.key",
                ondelete="RESTRICT",
                onupdate="CASCADE",
            ),
            nullable=True,
        ),
    )
    is_hidden: bool = Field(default=False, sa_column_kwargs={"server_default": "false"})
    is_active: bool = Field(default=True, sa_column_kwargs={"server_default": "true"})
    sort_order: int
