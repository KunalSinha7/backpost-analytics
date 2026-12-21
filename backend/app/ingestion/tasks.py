"""Ingest tasks, registered on core's procrastinate app. Only the worker
imports this module; the API defers these tasks by name (see JobService).

Ingest only fetches: it writes raw payloads when their hash changed, and
enqueues a transform for each changed match or competition season in the same
transaction (RawIngestService). Transform jobs build the clean tables. A
retried or re-run ingest is safe because unchanged payloads aren't rewritten.
Each ingest job uses its entity key as both `queueing_lock` (one waiting job
per key) and `lock` (one running job per key); see JobService.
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
from app.ingestion.services.raw import RawIngestService

# Only transient errors are retried; anything else fails on its first attempt. The wait before retry n is 4 ** n seconds: 4, 16,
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
    """ "Ingest All": the competitions catalog plus every competition season's
    matches, without events (the events ingest fetches those per season)."""
    with Session(engine) as session:
        raw = RawIngestService(session)
        n_competitions = raw.sync_catalog()
        n_matches = sum(raw.ingest_matches(cid, sid) for cid, sid in raw.catalog())
    return {"changed_competitions": n_competitions, "changed_matches": n_matches}


@procrastinate_app.task(name=INGEST_EVENTS_TASK, retry=INGEST_RETRY)
def ingest_events(competition_statsbomb_id: int, season_id: int) -> dict[str, int]:
    """One competition season's matches, with the events, lineups and frames
    of those that are new or changed."""
    with Session(engine) as session:
        n_changed = RawIngestService(session).ingest_season(
            competition_statsbomb_id, season_id
        )
    return {"changed_matches": n_changed}
