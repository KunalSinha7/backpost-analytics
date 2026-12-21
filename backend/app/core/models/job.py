"""Job schemas. The jobs themselves live in procrastinate's own tables
(`procrastinate_jobs`); `JobError` adds the error of each failed attempt,
which procrastinate only logs."""

from datetime import datetime
from typing import Any

from procrastinate.jobs import Status
from sqlalchemy import BigInteger, Column, DateTime, ForeignKey, Table, Text
from sqlmodel import Field, SQLModel

from app.core.models import get_datetime_utc

# Owned by procrastinate (its own Alembic branch). Declared only so JobError's
# foreign key resolves; alembic/env.py keeps it out of autogenerate.
Table(
    "procrastinate_jobs",
    SQLModel.metadata,
    Column("id", BigInteger, primary_key=True),
)


class JobError(SQLModel, table=True):
    """One row per failed attempt, written by `record_job_error`."""

    __tablename__ = "job_error"

    id: int | None = Field(default=None, primary_key=True)
    job_id: int = Field(
        sa_column=Column(
            BigInteger,
            ForeignKey("procrastinate_jobs.id", ondelete="CASCADE"),
            nullable=False,
            index=True,
        )
    )
    attempt: int
    task_name: str = Field(max_length=128)
    # "<ExceptionType>: <message>", what the API shows.
    summary: str = Field(max_length=500)
    traceback: str = Field(sa_type=Text)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_type=DateTime(timezone=True),  # type: ignore
    )


class JobPublic(SQLModel):
    id: int
    task_name: str
    status: Status
    attempts: int
    queueing_lock: str | None
    task_kwargs: dict[str, Any]
    # "<ExceptionType>: <message>" of the latest failed attempt.
    last_error: str | None = None


class JobsPublic(SQLModel):
    data: list[JobPublic]
    count: int


class JobStats(SQLModel):
    """Job counts per status, summed over all queues."""

    todo: int
    doing: int
    succeeded: int
    failed: int
    cancelled: int
    aborted: int
    # Age of the oldest job waiting to run; None when nothing is waiting.
    oldest_todo_age_seconds: float | None
