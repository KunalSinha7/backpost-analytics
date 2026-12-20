"""Tasks the worker runs.

Ingest skips rows it already has, so a retried or re-run job is safe. Each
ingest job uses its entity key as both `queueing_lock` (one waiting job per
key) and `lock` (one running job per key); see JobService.
"""

import psycopg
import requests  # type: ignore[import-untyped]
import sqlalchemy.exc
from procrastinate import JobContext, RetryStrategy, builtin_tasks
from sqlmodel import Session

from app.core.db import engine
from app.exceptions.event import StatsBombFetchError
from app.services.competition import CompetitionService
from app.services.event import EventService
from app.services.frame360 import Frame360Service
from app.services.lineup import LineupService
from app.services.match import MatchService
from app.worker.app import procrastinate_app

# Only transient errors are retried; anything else (e.g. CompetitionNotFoundError)
# fails on its first attempt. The wait before retry n is 4 ** n seconds: 4, 16,
# 64, 256 and 1024 s (~23 min). max_attempts counts retries, so 6 runs in all.
INGEST_RETRY = RetryStrategy(
    max_attempts=5,
    exponential_wait=4,
    retry_exceptions={
        StatsBombFetchError,
        requests.RequestException,
        sqlalchemy.exc.OperationalError,
        psycopg.OperationalError,
    },
)


@procrastinate_app.task(name="ingest_competitions", retry=INGEST_RETRY)
def ingest_competitions() -> dict[str, int]:
    with Session(engine) as session:
        n_competitions, competitions = CompetitionService(session).ingest()
        n_matches = MatchService(session).ingest(competitions)
        session.commit()
    return {"imported_competitions": n_competitions, "imported_matches": n_matches}


@procrastinate_app.task(name="ingest_events", retry=INGEST_RETRY)
def ingest_events(competition_statsbomb_id: int, season_id: int) -> dict[str, int]:
    with Session(engine) as session:
        n_events = EventService(session).ingest_for_competition(
            competition_statsbomb_id, season_id
        )
        n_lineups = LineupService(session).ingest_for_competition(
            competition_statsbomb_id, season_id
        )
        n_frames = Frame360Service(session).ingest_for_competition(
            competition_statsbomb_id, season_id
        )
    return {"events": n_events, "lineups": n_lineups, "frames": n_frames}


# Procrastinate's documented recipe for jobs left in `doing` by a worker that
# died: put them back in the queue once the worker's heartbeat is stale.
# priority=100 so it runs before queued ingest jobs.
@procrastinate_app.periodic(cron="*/10 * * * *")
@procrastinate_app.task(
    queueing_lock="retry_stalled_jobs", pass_context=True, priority=100
)
async def retry_stalled_jobs(context: JobContext, timestamp: int) -> None:  # noqa: ARG001
    stalled_jobs = await procrastinate_app.job_manager.get_stalled_jobs()
    for job in stalled_jobs:
        await procrastinate_app.job_manager.retry_job(job)


# Procrastinate's documented retention recipe: drop succeeded jobs after 30
# days (their job_error rows cascade). Failed jobs are kept for inspection.
@procrastinate_app.periodic(cron="0 3 * * *")
@procrastinate_app.task(queueing_lock="remove_old_jobs", pass_context=True)
async def remove_old_jobs(context: JobContext, timestamp: int) -> None:  # noqa: ARG001
    await builtin_tasks.remove_old_jobs(context, max_hours=720, remove_failed=False)
