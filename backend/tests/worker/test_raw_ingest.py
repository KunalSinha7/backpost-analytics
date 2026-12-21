"""Raw layer (#129): change detection, refetch rule, and raw write + transform
enqueue in one transaction. StatsBomb is mocked in statsbombpy's dict format."""

import copy
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
import requests  # type: ignore[import-untyped]
from sqlalchemy import text
from sqlmodel import Session, col, func, select

from app.core.models.data_source import DataSource
from app.core.models.raw_payload import RawKind, RawPayload, RawStatus
from app.core.queue import SYNC_CATALOG_TASK, procrastinate_app
from app.core.services.job import JobService
from app.ingestion.exceptions.event import StatsBombFetchError
from app.ingestion.repositories.raw_payload import RawPayloadRepository, content_hash
from app.ingestion.services.raw import RawIngestService
from app.ingestion.tasks import ingest_events, sync_catalog


@pytest.fixture(scope="module", autouse=True)
def open_procrastinate() -> Iterator[None]:
    with procrastinate_app.open():
        yield


def _match(match_id: int, *, last_updated: str = "2099-01-01T00:00:00") -> dict:
    return {
        "match_id": match_id,
        "match_date": "2099-01-01",
        "last_updated": last_updated,
        "last_updated_360": "2099-01-01T01:00:00" if match_id % 2 else None,
        "match_status_360": "available" if match_id % 2 else "unscheduled",
        "home_team": {"home_team_id": 1, "home_team_name": "A"},
        "away_team": {"away_team_id": 2, "away_team_name": "B"},
    }


class FakeStatsBomb:
    """sb.matches / events / lineups and public.frames, in statsbombpy's dict
    format."""

    def __init__(self, *match_ids: int) -> None:
        self.matches = {m: _match(m) for m in match_ids}
        self.events = {m: {f"ev-{m}": {"id": f"ev-{m}", "index": 1}} for m in match_ids}
        self.events_mock = MagicMock(side_effect=lambda m, fmt: self.events[m])
        self.lineups_mock = MagicMock(
            side_effect=lambda m, fmt: {1: {"team_id": 1, "lineup": [m]}}
        )
        self.frames_mock = MagicMock(side_effect=lambda m: [{"event_uuid": f"ev-{m}"}])

    @contextmanager
    def patched(self) -> Iterator[None]:
        with (
            patch(
                "statsbombpy.sb.matches",
                side_effect=lambda _c, _s, fmt: copy.deepcopy(self.matches),
            ),
            patch("statsbombpy.sb.events", self.events_mock),
            patch("statsbombpy.sb.lineups", self.lineups_mock),
            patch("statsbombpy.public.frames", self.frames_mock),
        ):
            yield


def _not_found(*_args: Any, **_kwargs: Any) -> None:
    raise requests.HTTPError("404 Client Error: Not Found")


def _raw_rows(db: Session, external_ids: list[str]) -> dict[tuple[str, str], Any]:
    rows = db.exec(
        select(RawPayload).where(col(RawPayload.external_id).in_(external_ids))
    ).all()
    return {(r.kind, r.external_id): r.fetched_at for r in rows}


def _todo_transforms(db: Session) -> list[str]:
    return list(
        db.execute(
            text(
                "SELECT queueing_lock FROM procrastinate_jobs"
                " WHERE task_name = 'transform' AND status = 'todo'"
                " ORDER BY queueing_lock"
            )
        ).scalars()
    )


def _finish_jobs(db: Session) -> None:
    """Stand-in for the transforms running, so new jobs aren't deduped
    onto the ones already waiting."""
    db.execute(text("UPDATE procrastinate_jobs SET status = 'succeeded'"))
    db.commit()


def test_unchanged_ingest_writes_and_enqueues_nothing(db: Session) -> None:
    _finish_jobs(db)
    sb = FakeStatsBomb(9201, 9202)
    with sb.patched():
        assert RawIngestService(db).ingest_season(9200, 9200) == 2
    rows = _raw_rows(db, ["9201", "9202"])
    # Frames only for the match with 360 data.
    assert sorted(rows) == [
        ("events", "9201"),
        ("events", "9202"),
        ("frames", "9201"),
        ("lineups", "9201"),
        ("lineups", "9202"),
        ("matches", "9201"),
        ("matches", "9202"),
    ]
    assert _todo_transforms(db) == [
        "transform:match:statsbomb:9201",
        "transform:match:statsbomb:9202",
    ]

    _finish_jobs(db)
    with sb.patched():
        assert RawIngestService(db).ingest_season(9200, 9200) == 0
    assert _raw_rows(db, ["9201", "9202"]) == rows  # nothing rewritten
    assert _todo_transforms(db) == []
    # last_updated unchanged, so events weren't downloaded again.
    assert sb.events_mock.call_count == 2


def test_changed_match_enqueues_exactly_that_match(db: Session) -> None:
    sb = FakeStatsBomb(9211, 9212)
    with sb.patched():
        RawIngestService(db).ingest_season(9210, 9210)
    _finish_jobs(db)

    sb.matches[9212]["last_updated"] = "2099-02-01T00:00:00"
    sb.events[9212] = {"ev-9212": {"id": "ev-9212", "index": 1, "fixed": True}}
    sb.events_mock.reset_mock()
    with sb.patched():
        assert RawIngestService(db).ingest_season(9210, 9210) == 1

    assert _todo_transforms(db) == ["transform:match:statsbomb:9212"]
    sb.events_mock.assert_called_once_with(9212, fmt="dict")
    stored = db.exec(
        select(RawPayload).where(
            RawPayload.kind == RawKind.EVENTS, RawPayload.external_id == "9212"
        )
    ).one()
    db.refresh(stored)
    assert stored.payload["ev-9212"]["fixed"] is True
    assert stored.content_hash == content_hash(sb.events[9212])


def test_events_rows_record_the_match_version(db: Session) -> None:
    with FakeStatsBomb(9261).patched():
        RawIngestService(db).ingest_season(9260, 9260)
    versions = dict(
        db.execute(
            text(
                "SELECT kind, source_version FROM raw_payload"
                " WHERE external_id = '9261'"
            )
        ).all()
    )
    assert versions == {
        "matches": None,
        "events": "2099-01-01T00:00:00",
        "lineups": "2099-01-01T00:00:00",
        "frames": "2099-01-01T01:00:00",
    }


def test_matches_rows_written_elsewhere_dont_hide_a_correction(db: Session) -> None:
    # "Ingest All" stores the new last_updated before the events ingest runs;
    # the events must still be refetched.
    sb = FakeStatsBomb(9271)
    with sb.patched():
        RawIngestService(db).ingest_season(9270, 9270)
    _finish_jobs(db)

    sb.matches[9271]["last_updated"] = "2099-02-01T00:00:00"
    with sb.patched():
        assert RawIngestService(db).ingest_matches(9270, 9270) == 1
        assert _todo_transforms(db) == ["transform:match:statsbomb:9271"]
        sb.events_mock.reset_mock()
        sb.frames_mock.reset_mock()
        RawIngestService(db).ingest_season(9270, 9270)
    sb.events_mock.assert_called_once_with(9271, fmt="dict")
    # last_updated_360 didn't change, so frames weren't fetched again.
    sb.frames_mock.assert_not_called()


def test_ingest_matches_writes_only_changed_matches(db: Session) -> None:
    _finish_jobs(db)
    sb = FakeStatsBomb(9281, 9282)
    with sb.patched():
        assert RawIngestService(db).ingest_matches(9280, 9280) == 2
        _finish_jobs(db)
        assert RawIngestService(db).ingest_matches(9280, 9280) == 0
    assert _todo_transforms(db) == []
    assert sorted(_raw_rows(db, ["9281", "9282"])) == [
        ("matches", "9281"),
        ("matches", "9282"),
    ]
    sb.events_mock.assert_not_called()


def test_a_season_without_a_matches_file_is_skipped(db: Session) -> None:
    _finish_jobs(db)
    with patch("statsbombpy.sb.matches", side_effect=_not_found):
        assert RawIngestService(db).ingest_matches(9296, 9296) == 0
    assert _todo_transforms(db) == []


def test_missing_lineups_or_frames_skip_only_that_kind(db: Session) -> None:
    _finish_jobs(db)
    sb = FakeStatsBomb(9291, 9293)  # both have 360 data
    sb.lineups_mock.side_effect = lambda m, fmt: (
        _not_found() if m == 9291 else {1: {"team_id": 1, "lineup": [m]}}
    )
    sb.frames_mock.side_effect = _not_found
    with sb.patched():
        assert RawIngestService(db).ingest_season(9290, 9290) == 2
    assert sorted(_raw_rows(db, ["9291", "9293"])) == [
        ("events", "9291"),
        ("events", "9293"),
        ("lineups", "9293"),
        ("matches", "9291"),
        ("matches", "9293"),
    ]

    # With no row stored, the next run tries again.
    sb.lineups_mock.side_effect = lambda m, fmt: {1: {"team_id": 1, "lineup": [m]}}
    sb.frames_mock.side_effect = lambda m: [{"event_uuid": f"ev-{m}"}]
    sb.events_mock.reset_mock()
    with sb.patched():
        assert RawIngestService(db).ingest_season(9290, 9290) == 2
    assert ("lineups", "9291") in _raw_rows(db, ["9291"])
    assert ("frames", "9293") in _raw_rows(db, ["9293"])
    sb.events_mock.assert_not_called()


def test_missing_events_fail_the_job(db: Session) -> None:
    sb = FakeStatsBomb(9295)
    sb.events_mock.side_effect = _not_found
    with sb.patched(), pytest.raises(StatsBombFetchError):
        RawIngestService(db).ingest_season(9294, 9294)
    db.rollback()
    assert _raw_rows(db, ["9295"]) == {}


def test_crash_between_raw_write_and_enqueue_leaves_neither(db: Session) -> None:
    _finish_jobs(db)
    sb = FakeStatsBomb(9221)
    with (
        sb.patched(),
        patch.object(JobService, "enqueue_transform", side_effect=RuntimeError),
        pytest.raises(RuntimeError),
    ):
        RawIngestService(db).ingest_season(9220, 9220)
    db.rollback()
    assert _raw_rows(db, ["9221"]) == {}
    assert _todo_transforms(db) == []

    # The retry sees the match as new and does both.
    with sb.patched():
        assert RawIngestService(db).ingest_season(9220, 9220) == 1
    assert ("events", "9221") in _raw_rows(db, ["9221"])
    assert _todo_transforms(db) == ["transform:match:statsbomb:9221"]


def _competition(season_id: int, **extra: Any) -> dict:
    return {
        "competition_id": 9230,
        "season_id": season_id,
        "country_name": "Testland",
        "competition_name": "Raw Cup",
        "season_name": str(season_id),
        "match_available_360": None,
        **extra,
    }


def test_changed_competition_enqueues_transform_competition_season(
    db: Session,
) -> None:
    _finish_jobs(db)
    catalog = {("T", "Raw Cup", str(s), "male"): _competition(s) for s in (1, 2)}
    with patch("statsbombpy.sb.competitions", return_value=catalog):
        assert sync_catalog() == {"changed": 2}
    _finish_jobs(db)
    with patch("statsbombpy.sb.competitions", return_value=catalog):
        assert sync_catalog() == {"changed": 0}
    assert _todo_transforms(db) == []

    catalog[("T", "Raw Cup", "2", "male")] = _competition(
        2, match_updated="2099-03-01T00:00:00"
    )
    with patch("statsbombpy.sb.competitions", return_value=catalog):
        assert sync_catalog() == {"changed": 1}
    assert _todo_transforms(db) == ["transform:competition_season:statsbomb:9230:2"]


def test_final_replaces_provisional_but_not_the_reverse(db: Session) -> None:
    source = db.exec(select(DataSource).where(DataSource.key == "statsbomb")).one()
    raw = RawPayloadRepository(db, source.id)
    args = (RawKind.MATCHES, "9241")
    assert raw.upsert(*args, {"v": 1}, status=RawStatus.PROVISIONAL)
    assert not raw.upsert(*args, {"v": 1}, status=RawStatus.PROVISIONAL)
    assert raw.upsert(
        *args, {"v": 1}, status=RawStatus.FINAL
    )  # same payload, now final
    assert not raw.upsert(*args, {"v": 2}, status=RawStatus.PROVISIONAL)
    assert raw.upsert(*args, {"v": 2}, status=RawStatus.FINAL)
    db.commit()
    count = db.exec(select(func.count()).where(RawPayload.external_id == "9241")).one()
    assert count == 1
    # The enum values are stored, not the member names.
    stored = db.execute(
        text("SELECT kind, status FROM raw_payload WHERE external_id = '9241'")
    ).one()
    assert tuple(stored) == ("matches", "final")


def test_content_hash_is_canonical() -> None:
    assert content_hash({"b": 1, "a": [1, 2]}) == content_hash({"a": [1, 2], "b": 1})
    assert content_hash({"a": 1}) != content_hash({"a": 2})


def test_ingest_events_task_writes_raw_rows(db: Session) -> None:
    _finish_jobs(db)
    with FakeStatsBomb(9251).patched():
        result = ingest_events(competition_statsbomb_id=9250, season_id=9250)
    assert result == {"changed_matches": 1}
    assert _todo_transforms(db) == ["transform:match:statsbomb:9251"]


def test_sync_catalog_is_scheduled() -> None:
    assert any(
        p.task is sync_catalog
        for p in procrastinate_app.periodic_registry.periodic_tasks.values()
    )
    assert sync_catalog.queueing_lock == SYNC_CATALOG_TASK
