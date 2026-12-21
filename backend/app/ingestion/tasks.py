"""Ingest tasks, registered on core's procrastinate app. Only the worker
imports this module; the API defers these tasks by name (see JobService).

Ingest skips rows it already has, so a retried or re-run job is safe. Each
ingest job uses its entity key as both `queueing_lock` (one waiting job per
key) and `lock` (one running job per key); see JobService.
"""

import psycopg
import requests  # type: ignore[import-untyped]
import sqlalchemy.exc
from procrastinate import RetryStrategy
from sqlmodel import Session

from app.core.db import engine
from app.core.queue import (
    INGEST_COMPETITIONS_TASK,
    INGEST_EVENTS_TASK,
    procrastinate_app,
)
from app.ingestion.exceptions.event import StatsBombFetchError
from app.ingestion.services.competition import CompetitionService
from app.ingestion.services.event import EventService
from app.ingestion.services.frame360 import Frame360Service
from app.ingestion.services.lineup import LineupService
from app.ingestion.services.match import MatchService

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


@procrastinate_app.task(name=INGEST_COMPETITIONS_TASK, retry=INGEST_RETRY)
def ingest_competitions() -> dict[str, int]:
    with Session(engine) as session:
        n_competitions, competitions = CompetitionService(session).ingest()
        n_matches = MatchService(session).ingest(competitions)
        session.commit()
    return {"imported_competitions": n_competitions, "imported_matches": n_matches}


@procrastinate_app.task(name=INGEST_EVENTS_TASK, retry=INGEST_RETRY)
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
