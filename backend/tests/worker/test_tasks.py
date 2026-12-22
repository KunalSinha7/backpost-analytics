from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest
import requests  # type: ignore[import-untyped]
import sqlalchemy.exc
from procrastinate.exceptions import AlreadyEnqueued
from procrastinate.jobs import Job
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.models.competition import Competition
from app.core.queue import procrastinate_app, remove_old_jobs, retry_stalled_jobs
from app.core.services.job import JobService
from app.ingestion.exceptions.event import StatsBombFetchError
from app.ingestion.tasks import (
    INGEST_RETRY,
    ingest_competitions,
    ingest_events,
)
from tests.utils.statsbomb_raw import match_payload


@pytest.fixture(scope="module", autouse=True)
def open_procrastinate() -> Iterator[None]:
    # The API opens the app in its lifespan; these tests don't start the API.
    with procrastinate_app.open():
        yield


def test_ingest_competitions_task_only_writes_raw_rows(db: Session) -> None:
    catalog = {
        "x": {
            "competition_id": 9103,
            "season_id": 9103,
            "country_name": "Testland",
            "competition_name": "Worker Test Cup",
            "season_name": "2099",
        }
    }
    with (
        patch("statsbombpy.sb.competitions", return_value=catalog),
        patch(
            "statsbombpy.sb.matches",
            side_effect=lambda cid, _sid, fmt: (  # noqa: ARG005
                {91031: match_payload(91031)} if cid == 9103 else {}
            ),
        ),
    ):
        # Calling a task runs its function in-process, without a worker.
        result = ingest_competitions()

    assert result == {"changed_competitions": 1, "changed_matches": 1}
    # The clean tables are the transform's to write.
    assert not db.exec(
        select(Competition).where(Competition.name == "Worker Test Cup")
    ).first()
    locks = db.execute(
        text("SELECT queueing_lock FROM procrastinate_jobs WHERE status = 'todo'")
    ).scalars()
    assert {
        "transform:competition_season:statsbomb:9103:9103",
        "transform:match:statsbomb:91031",
    } <= set(locks)


def test_ingest_events_task_without_matches() -> None:
    with patch("statsbombpy.sb.matches", return_value={}):
        result = ingest_events(competition_statsbomb_id=9104, season_id=9104)
    assert result == {"changed_matches": 0}


def test_defer_joins_the_callers_transaction(db: Session) -> None:
    job = JobService(db).enqueue_ingest_events(9105, 9105)
    db.rollback()
    assert not procrastinate_app.job_manager.list_jobs(id=job.id)

    job = JobService(db).enqueue_ingest_events(9105, 9105)
    db.commit()
    assert procrastinate_app.job_manager.list_jobs(id=job.id)


def test_duplicate_defer_keeps_the_callers_transaction_usable(db: Session) -> None:
    first = JobService(db).enqueue_ingest_events(9106, 9106)
    db.commit()
    again = JobService(db).enqueue_ingest_events(9106, 9106)
    assert again.id == first.id
    # The failed insert was rolled back to a savepoint, not the transaction.
    db.exec(select(Competition)).first()
    db.commit()


def test_task_configuration() -> None:
    assert ingest_events.retry_strategy == INGEST_RETRY
    assert INGEST_RETRY.max_attempts == 5
    assert retry_stalled_jobs.queueing_lock == "retry_stalled_jobs"
    assert any(
        p.task is retry_stalled_jobs
        for p in procrastinate_app.periodic_registry.periodic_tasks.values()
    )


def test_task_retries_only_transient_errors() -> None:
    assert INGEST_RETRY.retry_exceptions
    retried = tuple(INGEST_RETRY.retry_exceptions)
    assert issubclass(StatsBombFetchError, retried)
    assert issubclass(requests.ConnectionError, retried)
    assert issubclass(sqlalchemy.exc.OperationalError, retried)
    assert not issubclass(ValueError, retried)


def test_retention_and_recovery_are_scheduled() -> None:
    periodic = {
        p.task.name for p in procrastinate_app.periodic_registry.periodic_tasks.values()
    }
    assert {retry_stalled_jobs.name, remove_old_jobs.name} <= periodic
    assert retry_stalled_jobs.priority == 100


def test_duplicate_defer_returns_the_job_that_just_started(db: Session) -> None:
    started = JobService(db).enqueue_ingest_events(9107, 9107)
    db.commit()
    db.execute(
        text("UPDATE procrastinate_jobs SET status = 'doing' WHERE id = :id"),
        {"id": started.id},
    )
    db.commit()
    manager = procrastinate_app.job_manager
    # The waiting job blocked the insert but had started by the lookup.
    with patch.object(manager, "defer_job", side_effect=AlreadyEnqueued("dup")):
        again = JobService(db).enqueue_ingest_events(9107, 9107)
    assert again.id == started.id
    db.rollback()


def test_duplicate_defer_retries_once_when_the_job_is_gone(db: Session) -> None:
    manager = procrastinate_app.job_manager
    real_defer = manager.defer_job
    calls: list[Job] = []

    def blocked_once(job: Job, connection: Any) -> Job:
        # The blocking job finished between the insert and the lookup.
        calls.append(job)
        if len(calls) == 1:
            raise AlreadyEnqueued("dup")
        return real_defer(job, connection=connection)

    with patch.object(manager, "defer_job", side_effect=blocked_once):
        job = JobService(db).enqueue_ingest_events(9108, 9108)
    db.commit()
    assert len(calls) == 2
    assert procrastinate_app.job_manager.list_jobs(id=job.id)
