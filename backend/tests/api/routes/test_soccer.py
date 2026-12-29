import uuid
from datetime import datetime, timezone
from unittest.mock import patch

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, col, delete, select

from app.core.config import settings
from app.core.models.data_source import DataSource
from app.core.models.raw_payload import RawKind, RawPayload, RawStatus
from app.core.models.shot_freeze_frame import ShotFreezeFrame
from app.core.queue import procrastinate_app
from app.ingestion.repositories.raw_payload import RawPayloadRepository
from tests.utils.soccer import (
    create_competition,
    create_event,
    create_frame,
    create_lineup,
    create_match,
)

BASE = f"{settings.API_V1_STR}/soccer"


# ── Competitions ──────────────────────────────────────────────────────────


def test_read_competitions_empty(
    client: TestClient, superuser_token_headers: dict
) -> None:
    response = client.get(f"{BASE}/competitions/", headers=superuser_token_headers)
    assert response.status_code == 200
    body = response.json()
    assert "data" in body
    assert "count" in body


def test_read_competitions_with_data(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    create_competition(
        db, statsbomb_id=8001, season_id=8001, competition_name="Route Test League"
    )
    response = client.get(f"{BASE}/competitions/", headers=superuser_token_headers)
    assert response.status_code == 200
    names = [c["competition_name"] for c in response.json()["data"]]
    assert "Route Test League" in names


def test_read_competitions_filter_by_has_events(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp_with_events = create_competition(
        db, statsbomb_id=8002, season_id=8002, competition_name="Has Events League"
    )
    comp_matches_only = create_competition(
        db, statsbomb_id=8003, season_id=8003, competition_name="Matches Only League"
    )
    match = create_match(db, comp_with_events.id, statsbomb_id=80025)
    create_match(db, comp_matches_only.id, statsbomb_id=80035)
    create_event(db, match.id)

    response = client.get(
        f"{BASE}/competitions/",
        params={"has_events": True},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    names = [c["competition_name"] for c in response.json()["data"]]
    assert "Has Events League" in names
    assert "Matches Only League" not in names


def test_ingest_soccer_data(client: TestClient, superuser_token_headers: dict) -> None:
    comps_df = pd.DataFrame(
        [
            {
                "competition_id": 8002,
                "season_id": 8002,
                "country_name": "Testland",
                "competition_name": "Ingest Test Cup",
                "competition_gender": "male",
                "competition_youth": False,
                "competition_international": False,
                "season_name": "2099",
                "match_updated": None,
                "match_available": None,
                "match_updated_360": None,
                "match_available_360": None,
            }
        ]
    )
    matches_df = pd.DataFrame([], columns=["match_id"])

    with (
        patch("statsbombpy.sb.competitions", return_value=comps_df) as competitions,
        patch("statsbombpy.sb.matches", return_value=matches_df),
    ):
        response = client.post(
            f"{BASE}/competitions/ingest", headers=superuser_token_headers
        )
        # The request only queues the work; the worker fetches from StatsBomb.
        competitions.assert_not_called()

    assert response.status_code == 202
    body = response.json()
    assert body["task_name"] == "ingest_competitions"
    assert body["status"] == "todo"
    assert body["queueing_lock"] == "ingest_competitions:statsbomb"
    assert procrastinate_app.job_manager.list_jobs(id=body["id"])
    # A second request while the first is still queued returns the same job.
    again = client.post(f"{BASE}/competitions/ingest", headers=superuser_token_headers)
    assert again.json()["id"] == body["id"]


def test_get_available_competitions_reads_the_synced_catalog(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    source = db.exec(select(DataSource).where(DataSource.key == "statsbomb")).one()
    raw = RawPayloadRepository(db, source.id)
    for competition_id, season_name, available_360 in [
        (43, "2022", "2023-01-01T00:00:00"),
        (43, "2018", None),
    ]:
        raw.upsert(
            RawKind.COMPETITIONS,
            f"{competition_id}:{season_name}",
            {
                "competition_id": competition_id,
                "season_id": int(season_name),
                "country_name": "International",
                "competition_name": "FIFA World Cup",
                "season_name": season_name,
                "match_available_360": available_360,
            },
        )
    db.commit()

    with patch("statsbombpy.sb.competitions") as competitions:
        response = client.get(
            f"{BASE}/competitions/available", headers=superuser_token_headers
        )
        competitions.assert_not_called()

    assert response.status_code == 200
    # Sorted by competition, then season.
    assert [c for c in response.json() if c["competition_id"] == 43] == [
        {
            "competition_id": 43,
            "competition_name": "FIFA World Cup",
            "country_name": "International",
            "season_id": 2018,
            "season_name": "2018",
            "has_360": False,
            "last_ingested_at": None,
            "ingested_match_count": 0,
            "match_count": 0,
        },
        {
            "competition_id": 43,
            "competition_name": "FIFA World Cup",
            "country_name": "International",
            "season_id": 2022,
            "season_name": "2022",
            "has_360": True,
            "last_ingested_at": None,
            "ingested_match_count": 0,
            "match_count": 0,
        },
    ]


def test_get_available_competitions_reports_ingest_status_and_last_ingested_at(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    statsbomb = db.exec(select(DataSource).where(DataSource.key == "statsbomb")).one()
    other_source = db.exec(
        select(DataSource).where(DataSource.key == "other_source_test")
    ).first()
    created_other_source = other_source is None
    if other_source is None:
        other_source = DataSource(key="other_source_test", name="Other")
        db.add(other_source)
        db.flush()
    other_source_id = other_source.id

    try:
        raw = RawPayloadRepository(db, statsbomb.id)
        for season_id, season_name in [(1, "2020"), (2, "2021"), (3, "2022")]:
            raw.upsert(
                RawKind.COMPETITIONS,
                f"901:{season_id}",
                {
                    "competition_id": 901,
                    "season_id": season_id,
                    "country_name": "Testland",
                    "competition_name": "Ingest Status League",
                    "season_name": season_name,
                    "match_available_360": None,
                },
            )

        for match_id, season_id in [
            (901201, 2),
            (901202, 2),
            (901301, 3),
            (901302, 3),
        ]:
            raw.upsert(
                RawKind.MATCHES,
                str(match_id),
                {
                    "match_id": match_id,
                    "competition": {"competition_id": 901},
                    "season": {"season_id": season_id},
                },
            )

        raw.upsert(RawKind.MATCHES, "901999", {"match_id": 901999})
        raw.upsert(
            RawKind.MATCHES,
            "901998",
            {
                "match_id": 901998,
                "competition": {"competition_id": "not-an-int"},
                "season": {"season_id": 1},
            },
        )

        t1 = datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
        t2 = datetime(2026, 12, 21, 11, 30, 0, tzinfo=timezone.utc)
        t3 = datetime(2026, 12, 27, 14, 45, 0, tzinfo=timezone.utc)
        for kind, fetched_at in [
            (RawKind.EVENTS, t1),
            (RawKind.LINEUPS, t2),
            (RawKind.FRAMES, t3),
        ]:
            db.add(
                RawPayload(
                    source_id=statsbomb.id,
                    kind=kind,
                    external_id="901301",
                    payload={"ok": True},
                    content_hash=f"hash-{kind.value}-901301",
                    fetched_at=fetched_at,
                    status=RawStatus.FINAL,
                )
            )

        db.add(
            RawPayload(
                source_id=other_source.id,
                kind=RawKind.MATCHES,
                external_id="901101",
                payload={
                    "match_id": 901101,
                    "competition": {"competition_id": 901},
                    "season": {"season_id": 1},
                },
                content_hash="hash-other-match-901101",
                fetched_at=t3,
                status=RawStatus.FINAL,
            )
        )
        db.add(
            RawPayload(
                source_id=other_source.id,
                kind=RawKind.EVENTS,
                external_id="901101",
                payload={"ok": True},
                content_hash="hash-other-events-901101",
                fetched_at=t3,
                status=RawStatus.FINAL,
            )
        )
        db.commit()

        response = client.get(
            f"{BASE}/competitions/available", headers=superuser_token_headers
        )
        assert response.status_code == 200
        by_season = {
            c["season_id"]: c for c in response.json() if c["competition_id"] == 901
        }
        assert set(by_season.keys()) == {1, 2, 3}

        assert by_season[1]["match_count"] == 0
        assert by_season[1]["ingested_match_count"] == 0
        assert by_season[1]["last_ingested_at"] is None

        assert by_season[2]["match_count"] == 2
        assert by_season[2]["ingested_match_count"] == 0
        assert by_season[2]["last_ingested_at"] is None

        assert by_season[3]["match_count"] == 2
        assert by_season[3]["ingested_match_count"] == 1
        assert datetime.fromisoformat(by_season[3]["last_ingested_at"]) == t3
    finally:
        db.rollback()
        db.exec(delete(RawPayload).where(col(RawPayload.source_id) == other_source_id))
        if created_other_source:
            db.exec(delete(DataSource).where(col(DataSource.id) == other_source_id))
        db.commit()


def test_refresh_available_competitions(
    client: TestClient, superuser_token_headers: dict
) -> None:
    url = f"{BASE}/competitions/available/refresh"
    with patch("statsbombpy.sb.competitions") as competitions:
        response = client.post(url, headers=superuser_token_headers)
        # The request only queues the sync; the worker fetches the catalog.
        competitions.assert_not_called()

    assert response.status_code == 202
    body = response.json()
    assert body["task_name"] == "sync_catalog"
    assert body["queueing_lock"] == "sync_catalog"
    assert client.post(url, headers=superuser_token_headers).json()["id"] == body["id"]


# ── Matches ───────────────────────────────────────────────────────────────


def test_read_matches(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(db, statsbomb_id=8010, season_id=8010)
    create_match(db, comp.id, statsbomb_id=80010, home_team="Alpha", away_team="Beta")
    response = client.get(
        f"{BASE}/matches/",
        params={"competition_season_id": str(comp.id)},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] >= 1
    teams = [(m["home_team"], m["away_team"]) for m in body["data"]]
    assert ("Alpha", "Beta") in teams


def test_read_matches_filter_by_competition(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(db, statsbomb_id=8011, season_id=8011)
    create_match(db, comp.id, statsbomb_id=80011)
    response = client.get(
        f"{BASE}/matches/",
        params={"competition_season_id": str(comp.id)},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] >= 1
    assert all(m["competition_season_id"] == str(comp.id) for m in body["data"])


def test_read_match(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(
        db,
        statsbomb_id=8015,
        season_id=8015,
        competition_name="Detail League",
        season_name="2098/2099",
    )
    match = create_match(
        db, comp.id, statsbomb_id=80015, home_team="Detail A", away_team="Detail B"
    )
    without_events = create_match(db, comp.id, statsbomb_id=80016)
    create_event(db, match.id)

    response = client.get(f"{BASE}/matches/{match.id}", headers=superuser_token_headers)
    assert response.status_code == 200
    body = response.json()
    assert body["id"] == str(match.id)
    assert body["competition_season_id"] == str(comp.id)
    assert (body["home_team"], body["away_team"]) == ("Detail A", "Detail B")
    assert (body["home_score"], body["away_score"]) == (1, 0)
    assert (body["competition_name"], body["season_name"]) == (
        "Detail League",
        "2098/2099",
    )
    assert body["has_events"] is True

    response = client.get(
        f"{BASE}/matches/{without_events.id}", headers=superuser_token_headers
    )
    assert response.status_code == 200
    assert response.json()["has_events"] is False


def test_read_match_not_found(
    client: TestClient, superuser_token_headers: dict
) -> None:
    response = client.get(
        f"{BASE}/matches/{uuid.uuid4()}", headers=superuser_token_headers
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "Match not found"


def test_read_match_requires_authentication(client: TestClient) -> None:
    response = client.get(f"{BASE}/matches/{uuid.uuid4()}")
    assert response.status_code == 401


# ── Events ────────────────────────────────────────────────────────────────


def test_read_events(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(db, statsbomb_id=8020, season_id=8020)
    match = create_match(db, comp.id, statsbomb_id=80020)
    create_event(db, match.id, type_name="Pass")
    response = client.get(
        f"{BASE}/events/",
        params={"match_id": str(match.id)},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["data"][0]["type_name"] == "Pass"


def test_read_events_filter_by_player_and_possession(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(db, statsbomb_id=8021, season_id=8021)
    match = create_match(db, comp.id, statsbomb_id=80021)
    create_event(db, match.id, player="Alice", possession=1, index=1)
    create_event(db, match.id, player="Bob", possession=2, index=2)

    response = client.get(
        f"{BASE}/events/",
        params={"match_id": str(match.id), "player": "Alice"},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["data"][0]["player"] == "Alice"

    response = client.get(
        f"{BASE}/events/",
        params={"match_id": str(match.id), "possession": 2},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["data"][0]["possession"] == 2


def test_read_events_empty_match(
    client: TestClient, superuser_token_headers: dict
) -> None:
    response = client.get(
        f"{BASE}/events/",
        params={"match_id": str(uuid.uuid4())},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert response.json()["count"] == 0


@pytest.mark.parametrize("params", [{"skip": -1}, {"limit": 0}, {"limit": 10001}])
def test_read_events_rejects_out_of_range_paging(
    client: TestClient, superuser_token_headers: dict, params: dict
) -> None:
    response = client.get(
        f"{BASE}/events/",
        params={"match_id": str(uuid.uuid4()), **params},
        headers=superuser_token_headers,
    )
    assert response.status_code == 422


def test_ingest_events_accepted(
    client: TestClient, superuser_token_headers: dict
) -> None:
    response = client.post(
        f"{BASE}/events/ingest",
        params={"competition_statsbomb_id": 43, "season_id": 3},
        headers=superuser_token_headers,
    )
    assert response.status_code == 202
    body = response.json()
    assert body["task_name"] == "ingest_events"
    assert body["status"] == "todo"
    assert body["queueing_lock"] == "ingest_events:statsbomb:43:3"
    assert body["task_kwargs"] == {"competition_statsbomb_id": 43, "season_id": 3}
    [job] = procrastinate_app.job_manager.list_jobs(id=body["id"])
    assert job.lock == "ingest_events:statsbomb:43:3"


# ── Jobs ──────────────────────────────────────────────────────────────────


def test_read_jobs(client: TestClient, superuser_token_headers: dict) -> None:
    created = client.post(
        f"{BASE}/events/ingest",
        params={"competition_statsbomb_id": 1, "season_id": 2},
        headers=superuser_token_headers,
    ).json()

    response = client.get(
        f"{BASE}/jobs/", params={"status": "todo"}, headers=superuser_token_headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] >= 1
    assert created["id"] in [j["id"] for j in body["data"]]

    one = client.get(f"{BASE}/jobs/{created['id']}", headers=superuser_token_headers)
    assert one.status_code == 200
    assert one.json()["task_kwargs"] == {"competition_statsbomb_id": 1, "season_id": 2}


def test_read_jobs_pages_newest_first(
    client: TestClient, superuser_token_headers: dict
) -> None:
    ids = [
        client.post(
            f"{BASE}/events/ingest",
            params={"competition_statsbomb_id": 7, "season_id": season},
            headers=superuser_token_headers,
        ).json()["id"]
        for season in (101, 102, 103)
    ]
    params = {"status": "todo", "task_name": "ingest_events"}
    every = client.get(
        f"{BASE}/jobs/", params=params, headers=superuser_token_headers
    ).json()
    expected = sorted(
        (
            job.id
            for job in procrastinate_app.job_manager.list_jobs(
                status="todo", task="ingest_events"
            )
        ),
        reverse=True,
    )
    assert [j["id"] for j in every["data"]] == expected
    assert every["count"] == len(expected)
    assert expected[:3] == ids[::-1]

    page = client.get(
        f"{BASE}/jobs/",
        params={**params, "skip": 1, "limit": 1},
        headers=superuser_token_headers,
    ).json()
    assert [j["id"] for j in page["data"]] == [ids[1]]
    assert page["count"] == every["count"]
    assert page["data"][0] == next(j for j in every["data"] if j["id"] == ids[1])


def test_read_job_not_found(client: TestClient, superuser_token_headers: dict) -> None:
    response = client.get(f"{BASE}/jobs/{2**62}", headers=superuser_token_headers)
    assert response.status_code == 404


def test_read_job_stats(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    db.execute(text("DELETE FROM procrastinate_periodic_defers"))
    db.execute(text("DELETE FROM procrastinate_jobs"))
    db.commit()
    empty = client.get(f"{BASE}/jobs/stats", headers=superuser_token_headers)
    assert empty.json()["oldest_todo_age_seconds"] is None
    client.post(
        f"{BASE}/events/ingest",
        params={"competition_statsbomb_id": 5, "season_id": 6},
        headers=superuser_token_headers,
    )
    response = client.get(f"{BASE}/jobs/stats", headers=superuser_token_headers)
    assert response.status_code == 200
    body = response.json()
    assert (body["todo"], body["doing"], body["failed"]) == (1, 0, 0)
    assert body["oldest_todo_age_seconds"] >= 0


@pytest.mark.parametrize(
    ("path", "params"),
    [
        (f"{BASE}/jobs/{2**63}", {}),
        (f"{BASE}/jobs/0", {}),
        (f"{BASE}/jobs/", {"limit": 201}),
        (f"{BASE}/jobs/", {"skip": -1}),
    ],
)
def test_job_routes_reject_out_of_range_values(
    client: TestClient, superuser_token_headers: dict, path: str, params: dict
) -> None:
    response = client.get(path, params=params, headers=superuser_token_headers)
    assert response.status_code == 422


# ── Lineups ───────────────────────────────────────────────────────────────


def test_read_lineups(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(db, statsbomb_id=8030, season_id=8030)
    match = create_match(db, comp.id, statsbomb_id=80030)
    create_lineup(
        db, match.id, player_name="Messi", jersey_number=10, statsbomb_player_id=5503
    )
    response = client.get(
        f"{BASE}/lineups/",
        params={"match_id": str(match.id)},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["data"][0]["player_name"] == "Messi"


def test_read_lineups_empty(client: TestClient, superuser_token_headers: dict) -> None:
    response = client.get(
        f"{BASE}/lineups/",
        params={"match_id": str(uuid.uuid4())},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert response.json()["count"] == 0


# ── Frames 360 ────────────────────────────────────────────────────────────


def test_read_frames(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(db, statsbomb_id=8040, season_id=8040)
    match = create_match(db, comp.id, statsbomb_id=80040)
    create_frame(db, match.id, "evt-route-frame-001")
    response = client.get(
        f"{BASE}/frames/",
        params={"match_id": str(match.id)},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 1
    assert body["data"][0]["event_statsbomb_id"] == "evt-route-frame-001"


def test_read_frames_empty(client: TestClient, superuser_token_headers: dict) -> None:
    response = client.get(
        f"{BASE}/frames/",
        params={"match_id": str(uuid.uuid4())},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert response.json()["count"] == 0


def test_read_frames_filters_by_possession_and_event_ids(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(db, statsbomb_id=8041, season_id=8041)
    match = create_match(db, comp.id, statsbomb_id=80041)
    event_a = create_event(
        db,
        match.id,
        statsbomb_id="evt-frame-filter-a",
        index=1,
        possession=4,
        type_name="Pass",
    )
    event_b = create_event(
        db,
        match.id,
        statsbomb_id="evt-frame-filter-b",
        index=2,
        possession=4,
        type_name="Carry",
    )
    event_c = create_event(
        db,
        match.id,
        statsbomb_id="evt-frame-filter-c",
        index=3,
        possession=5,
        type_name="Shot",
    )
    create_frame(db, match.id, event_a.statsbomb_id)
    create_frame(db, match.id, event_b.statsbomb_id)
    create_frame(db, match.id, event_c.statsbomb_id)

    by_possession = client.get(
        f"{BASE}/frames/",
        params={"match_id": str(match.id), "possession": 4, "limit": 5000},
        headers=superuser_token_headers,
    )
    assert by_possession.status_code == 200
    body = by_possession.json()
    assert body["count"] == 2
    assert [row["event_statsbomb_id"] for row in body["data"]] == [
        "evt-frame-filter-a",
        "evt-frame-filter-b",
    ]

    by_event_ids = client.get(
        f"{BASE}/frames/",
        params=[
            ("match_id", str(match.id)),
            ("event_ids", str(event_a.id)),
            ("event_ids", str(event_c.id)),
        ],
        headers=superuser_token_headers,
    )
    assert by_event_ids.status_code == 200
    ids_body = by_event_ids.json()
    assert ids_body["count"] == 2
    assert [row["event_statsbomb_id"] for row in ids_body["data"]] == [
        "evt-frame-filter-a",
        "evt-frame-filter-c",
    ]

    over_limit = client.get(
        f"{BASE}/frames/",
        params={"match_id": str(match.id), "limit": 5001},
        headers=superuser_token_headers,
    )
    assert over_limit.status_code == 422


def test_read_shot_freeze_frames(
    client: TestClient, superuser_token_headers: dict, db: Session
) -> None:
    comp = create_competition(db, statsbomb_id=8042, season_id=8042)
    match = create_match(db, comp.id, statsbomb_id=80042)
    mate_lineup = create_lineup(
        db,
        match.id,
        team_name="Home FC",
        statsbomb_player_id=9101,
        player_name="Freeze Mate",
        jersey_number=10,
    )
    keeper_lineup = create_lineup(
        db,
        match.id,
        team_name="Away FC",
        statsbomb_player_id=9102,
        player_name="Freeze Keeper",
        jersey_number=1,
    )
    shot_a = create_event(
        db,
        match.id,
        statsbomb_id="evt-shot-ff-a",
        index=10,
        possession=7,
        type_name="Shot",
        team="Home FC",
    )
    shot_b = create_event(
        db,
        match.id,
        statsbomb_id="evt-shot-ff-b",
        index=20,
        possession=9,
        type_name="Shot",
        team="Home FC",
    )
    db.add_all(
        [
            ShotFreezeFrame(
                event_id=shot_a.id,
                player_id=mate_lineup.player_id,
                location_x=103.5,
                location_y=36.0,
                is_teammate=True,
                is_keeper=False,
            ),
            ShotFreezeFrame(
                event_id=shot_a.id,
                player_id=keeper_lineup.player_id,
                location_x=118.2,
                location_y=40.1,
                is_teammate=False,
                is_keeper=True,
            ),
            ShotFreezeFrame(
                event_id=shot_a.id,
                player_id=None,
                location_x=110.0,
                location_y=45.0,
                is_teammate=False,
                is_keeper=False,
            ),
            ShotFreezeFrame(
                event_id=shot_a.id,
                player_id=None,
                location_x=None,
                location_y=40.0,
                is_teammate=False,
                is_keeper=False,
            ),
            ShotFreezeFrame(
                event_id=shot_b.id,
                player_id=keeper_lineup.player_id,
                location_x=117.5,
                location_y=39.5,
                is_teammate=False,
                is_keeper=True,
            ),
        ]
    )
    db.commit()

    all_shots = client.get(
        f"{BASE}/frames/shots",
        params={"match_id": str(match.id)},
        headers=superuser_token_headers,
    )
    assert all_shots.status_code == 200
    body = all_shots.json()
    assert body["count"] == 2
    assert [entry["event_statsbomb_id"] for entry in body["data"]] == [
        "evt-shot-ff-a",
        "evt-shot-ff-b",
    ]
    players_a = body["data"][0]["players"]
    assert len(players_a) == 3
    by_name = {player["player_name"]: player for player in players_a}
    assert by_name["Freeze Mate"]["jersey_number"] == 10
    assert by_name["Freeze Mate"]["is_teammate"] is True
    assert by_name["Freeze Keeper"]["jersey_number"] == 1
    assert by_name["Freeze Keeper"]["is_keeper"] is True
    assert by_name[None]["jersey_number"] is None

    by_possession = client.get(
        f"{BASE}/frames/shots",
        params={"match_id": str(match.id), "possession": 9},
        headers=superuser_token_headers,
    )
    assert by_possession.status_code == 200
    assert [entry["event_id"] for entry in by_possession.json()["data"]] == [
        str(shot_b.id)
    ]

    by_event_ids = client.get(
        f"{BASE}/frames/shots",
        params=[("match_id", str(match.id)), ("event_ids", str(shot_a.id))],
        headers=superuser_token_headers,
    )
    assert by_event_ids.status_code == 200
    assert [entry["event_id"] for entry in by_event_ids.json()["data"]] == [
        str(shot_a.id)
    ]

    empty = client.get(
        f"{BASE}/frames/shots",
        params={"match_id": str(uuid.uuid4())},
        headers=superuser_token_headers,
    )
    assert empty.status_code == 200
    assert empty.json() == {"data": [], "count": 0}


# ── Authentication (#51) ──────────────────────────────────────────────────
# Enumerated from the app rather than hard-coded, so an endpoint added later
# is covered without anyone remembering to extend this list.


def _soccer_routes() -> list[tuple[str, str]]:
    # The OpenAPI schema is the stable public view of the route table; newer
    # FastAPI nests included routers, so app.routes is no longer flat.
    from app.main import app

    return sorted(
        # The auth dependency rejects before path params are validated, so the
        # placeholder only keeps the request URL well-formed.
        (
            method.upper(),
            path.replace("{player_id}", str(uuid.UUID(int=0)))
            .replace("{match_id}", str(uuid.UUID(int=0)))
            .replace("{job_id}", "1"),
        )
        for path, operations in app.openapi()["paths"].items()
        if path.startswith(BASE)
        for method in operations
    )


@pytest.mark.parametrize(("method", "path"), _soccer_routes())
def test_soccer_endpoints_require_authentication(
    client: TestClient, method: str, path: str
) -> None:
    response = client.request(method, path)
    assert response.status_code == 401, response.text


def test_soccer_routes_are_enumerated() -> None:
    # Guards the parametrized test above from passing vacuously.
    assert len(_soccer_routes()) >= 10


@pytest.mark.parametrize(("method", "path"), _soccer_routes())
def test_soccer_endpoints_allow_normal_users_except_ingest(
    client: TestClient, normal_user_token_headers: dict, method: str, path: str
) -> None:
    # Pins the split: any logged-in user may read; only superusers may ingest
    # or see jobs. Neither is actually invoked here: a normal user is refused
    # first.
    response = client.request(method, path, headers=normal_user_token_headers)
    if path.endswith(("/ingest", "/refresh")) or path.startswith(f"{BASE}/jobs"):
        assert response.status_code == 403, response.text
    else:
        assert response.status_code not in (401, 403), response.text
