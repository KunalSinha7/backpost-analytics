from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from procrastinate import RetryStrategy
from procrastinate.jobs import Status
from sqlalchemy import text
from sqlmodel import Session, col, select

from app.core.config import settings
from app.core.db import engine
from app.core.models.job import JobError
from app.core.queue import procrastinate_app
from app.ingestion.exceptions.competition import CompetitionNotFoundError
from app.ingestion.tasks import INGEST_RETRY

QUEUE = "test_job_errors"


@procrastinate_app.task(
    name="test_always_fails",
    queue=QUEUE,
    retry=RetryStrategy(max_attempts=2),  # three attempts
)
def always_fails() -> None:
    raise RuntimeError("boom")


@procrastinate_app.task(name="test_permanent_error", queue=QUEUE, retry=INGEST_RETRY)
def permanent_error() -> None:
    raise CompetitionNotFoundError(1, 2)


@pytest.fixture(scope="module")
def failed_jobs() -> Iterator[dict[str, int]]:
    """Runs a real worker once, so the middleware and retry strategy run as in
    production. Request it before `client`: run_worker closes the sync pool
    that the client's lifespan opens."""
    with procrastinate_app.open():
        ids = {
            "always_fails": always_fails.defer(),
            "permanent": permanent_error.defer(),
        }
    # A retry's scheduled_at is stamped with the app's clock, which can run
    # ahead of the database's (Docker VM drift), leaving the retry not yet due
    # when wait=False looks. Make retries due, then run until both jobs finish.
    for _ in range(10):
        procrastinate_app.run_worker(
            queues=[QUEUE], wait=False, install_signal_handlers=False
        )
        with Session(engine) as session:
            session.execute(
                text(
                    "UPDATE procrastinate_jobs SET scheduled_at = NULL"
                    " WHERE id = ANY(:ids) AND status = 'todo'"
                ),
                {"ids": list(ids.values())},
            )
            session.commit()
        with procrastinate_app.open():
            statuses = {
                procrastinate_app.job_manager.get_job_status(job_id)
                for job_id in ids.values()
            }
        if statuses == {Status.FAILED}:
            break
    yield ids


def _errors(db: Session, job_id: int) -> list[JobError]:
    return list(
        db.exec(
            select(JobError)
            .where(JobError.job_id == job_id)
            .order_by(col(JobError.attempt))
        ).all()
    )


def test_failed_attempts_are_recorded(failed_jobs: dict[str, int], db: Session) -> None:
    errors = _errors(db, failed_jobs["always_fails"])
    assert [(e.attempt, e.task_name) for e in errors] == [
        (1, "test_always_fails"),
        (2, "test_always_fails"),
        (3, "test_always_fails"),
    ]
    assert errors[-1].summary == "RuntimeError: boom"
    assert "Traceback" in errors[-1].traceback


def test_permanent_error_is_not_retried(
    failed_jobs: dict[str, int], db: Session
) -> None:
    [error] = _errors(db, failed_jobs["permanent"])
    assert error.attempt == 1
    assert error.summary.startswith("CompetitionNotFoundError")


def test_job_endpoint_returns_error_summary(
    failed_jobs: dict[str, int], client: TestClient, superuser_token_headers: dict
) -> None:
    response = client.get(
        f"{settings.API_V1_STR}/soccer/jobs/{failed_jobs['always_fails']}",
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["status"], body["attempts"]) == ("failed", 3)
    assert body["last_error"] == "RuntimeError: boom"
    assert "Traceback" not in response.text
