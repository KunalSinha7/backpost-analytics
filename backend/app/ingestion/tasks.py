"""Ingest tasks, registered on core's procrastinate app. Only the worker
imports this module; the API defers these tasks by name (see JobService).

Ingest skips rows it already has, so a retried or re-run job is safe. Raw
payloads are written only when their hash changed (RawIngestService). Each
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
    SYNC_CATALOG_TASK,
    procrastinate_app,
)
from app.ingestion.exceptions.event import StatsBombFetchError
from app.ingestion.services.competition import CompetitionService
from app.ingestion.services.event import EventService
from app.ingestion.services.frame360 import Frame360Service
from app.ingestion.services.lineup import LineupService
from app.ingestion.services.match import MatchService
from app.ingestion.services.raw import RawIngestService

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


# Daily, once whenever a worker starts (the worker command in compose.yml
# defers it), and from the Ingest page's Refresh button, so the catalog is
# never empty for long.
@procrastinate_app.periodic(cron="0 4 * * *")
@procrastinate_app.task(
    name=SYNC_CATALOG_TASK,
    retry=INGEST_RETRY,
    lock=SYNC_CATALOG_TASK,
    queueing_lock=SYNC_CATALOG_TASK,
)
def sync_catalog(timestamp: int | None = None) -> dict[str, int]:  # noqa: ARG001
    with Session(engine) as session:
        return {"changed": RawIngestService(session).sync_catalog()}


@procrastinate_app.task(name=INGEST_COMPETITIONS_TASK, retry=INGEST_RETRY)
def ingest_competitions() -> dict[str, int]:
    with Session(engine) as session:
        n_competitions, competitions = CompetitionService(session).ingest()
        n_matches = MatchService(session).ingest(competitions)
        session.commit()
        raw = RawIngestService(session)
        n_changed = sum(raw.ingest_matches(cid, sid) for _, cid, sid in competitions)
    return {
        "imported_competitions": n_competitions,
        "imported_matches": n_matches,
        "changed_matches": n_changed,
    }


@procrastinate_app.task(name=INGEST_EVENTS_TASK, retry=INGEST_RETRY)
def ingest_events(competition_statsbomb_id: int, season_id: int) -> dict[str, int]:
    with Session(engine) as session:
        n_changed = RawIngestService(session).ingest_season(
            competition_statsbomb_id, season_id
        )
        n_events = EventService(session).ingest_for_competition(
            competition_statsbomb_id, season_id
        )
        n_lineups = LineupService(session).ingest_for_competition(
            competition_statsbomb_id, season_id
        )
        n_frames = Frame360Service(session).ingest_for_competition(
            competition_statsbomb_id, season_id
        )
    return {
        "changed_matches": n_changed,
        "events": n_events,
        "lineups": n_lineups,
        "frames": n_frames,
    }
