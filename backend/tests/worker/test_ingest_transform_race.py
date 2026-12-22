"""An ingest's enqueue can collapse into a transform that is already waiting.
If that transform starts before the ingest commits, it must not read the old
raw row: the stored hash then matches, so nothing would enqueue it again.

Match ids 97101-97199 are reserved for this file.
"""

import threading
import time
from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import patch

import pytest
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.db import engine
from app.core.models.competition import Competition
from app.core.models.match import SoccerMatch
from app.core.queue import procrastinate_app
from app.core.services.job import JobService
from app.ingestion.services.raw import RawIngestService
from app.transform.tasks import transform
from tests.utils.statsbomb_raw import match_payload, store_and_transform, store_raw


@pytest.fixture(scope="module", autouse=True)
def open_procrastinate() -> Iterator[None]:
    with procrastinate_app.open():
        yield


def _ingest_while_a_waiting_transform_starts(
    db: Session,
    entity: str,
    external_id: str,
    ingest: Callable[[RawIngestService], Any],
) -> None:
    """Queue a transform, then run `ingest` and start that transform between
    the ingest's enqueue and its commit."""
    db.execute(text("UPDATE procrastinate_jobs SET status = 'succeeded'"))
    waiting = JobService(db).enqueue_transform("statsbomb", entity, external_id)
    db.commit()

    enqueued = threading.Event()
    errors: list[BaseException] = []
    enqueue = JobService.enqueue_transform

    def enqueue_then_hold(self: JobService, *args: str) -> Any:
        job = enqueue(self, *args)
        assert job.id == waiting.id  # collapsed into the waiting transform
        enqueued.set()
        time.sleep(0.5)  # the transform starts now, before the commit
        return job

    def run_ingest() -> None:
        try:
            with Session(engine) as session:
                ingest(RawIngestService(session))
        except BaseException as exc:
            errors.append(exc)
            enqueued.set()

    with patch.object(JobService, "enqueue_transform", enqueue_then_hold):
        thread = threading.Thread(target=run_ingest)
        thread.start()
        assert enqueued.wait(timeout=10)
        transform("statsbomb", entity, external_id)
        thread.join(timeout=10)
    assert errors == []
    db.expire_all()


def test_a_waiting_match_transform_sees_the_ingested_payload(db: Session) -> None:
    store_and_transform(db, 97101, matches=match_payload(97101, home_score=0))
    corrected = match_payload(97101, home_score=5)
    with patch("statsbombpy.sb.matches", return_value={97101: corrected}):
        _ingest_while_a_waiting_transform_starts(
            db, "match", "97101", lambda raw: raw.ingest_matches(9900, 9900)
        )
    match = db.exec(select(SoccerMatch).where(SoccerMatch.external_id == "97101")).one()
    assert match.home_score == 5


def test_a_waiting_season_transform_sees_the_ingested_payload(db: Session) -> None:
    row = {
        "competition_id": 9905,
        "season_id": 9905,
        "country_name": "Testland",
        "competition_name": "Old Name",
        "competition_gender": "male",
        "season_name": "2099",
    }
    store_raw(db, "9905:9905", competitions=row)
    store_and_transform(
        db, 97102, matches=match_payload(97102, competition_id=9905, season_id=9905)
    )
    renamed = row | {"competition_name": "New Name"}
    with patch("statsbombpy.sb.competitions", return_value={"x": renamed}):
        _ingest_while_a_waiting_transform_starts(
            db, "competition_season", "9905:9905", lambda raw: raw.sync_catalog()
        )
    competition = db.exec(
        select(Competition).where(Competition.external_id == "9905")
    ).one()
    assert competition.name == "New Name"
