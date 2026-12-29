import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.core.models.event import Event
from app.core.models.match import SoccerMatch
from tests.utils.statsbomb_raw import (
    AWAY,
    HOME,
    event_payload,
    events_payload,
    match_payload,
    store_and_transform,
)

SOCCER = f"{settings.API_V1_STR}/soccer"


@pytest.fixture(scope="module", autouse=True)
def _authenticated(client: TestClient, superuser_token_headers: dict[str, str]) -> None:
    client.headers.update(superuser_token_headers)


def _seed_clip_match(
    db: Session, match_num: int
) -> tuple[SoccerMatch, dict[str, Event]]:
    prefix = f"{match_num}"
    events_list: list[dict[str, Any]] = []
    frames_list: list[dict[str, Any]] = []

    def add_event(
        index: int,
        key: str,
        *,
        type_name: str = "Pass",
        team: tuple[int, str] = HOME,
        possession: int = 1,
        location: list[float] | None = None,
        with_frame: bool = False,
        **fields: Any,
    ) -> str:
        eid = f"{prefix}-{key}"
        events_list.append(
            event_payload(
                index,
                event_id=eid,
                type_name=type_name,
                team=team,
                possession=possession,
                location=location or [50.0, 40.0],
                minute=index // 60,
                second=index % 60,
                **fields,
            )
        )
        if with_frame:
            frames_list.append(
                {
                    "event_uuid": eid,
                    "visible_area": [20.0, 0.0, 100.0, 0.0, 100.0, 80.0, 20.0, 80.0],
                    "freeze_frame": [
                        {
                            "actor": True,
                            "keeper": False,
                            "location": location or [50.0, 40.0],
                            "teammate": True,
                        }
                    ],
                }
            )
        return eid

    # Possession 1: long build-up ending in a Shot -> Goal Keeper save -> Goal Kick (Possession 2).
    for i in range(1, 16):
        add_event(
            i,
            f"p1-pass-{i}",
            type_name="Pass",
            team=HOME,
            possession=1,
            location=[20.0 + i * 4, 40.0],
            **{"pass": {"end_location": [24.0 + i * 4, 40.0]}},
        )
    add_event(
        16,
        "shot-1",
        type_name="Shot",
        team=HOME,
        possession=1,
        location=[105.0, 40.0],
        with_frame=True,
        shot={"end_location": [120.0, 40.0]},
    )
    add_event(
        17,
        "gk-save-1",
        type_name="Goal Keeper",
        team=AWAY,
        possession=1,
        location=[2.0, 40.0],
        with_frame=True,
        goalkeeper={"type": {"id": 31, "name": "Shot Saved"}},
    )
    add_event(
        18,
        "gk-restart",
        type_name="Pass",
        team=AWAY,
        possession=2,
        location=[6.0, 40.0],
        **{"pass": {"type": {"id": 63, "name": "Goal Kick"}}},
    )

    # Possession 3 -> 4: opponent build-up broken up by a Duel (tackle), then passing sequence.
    add_event(30, "p3-pass-1", type_name="Pass", team=AWAY, possession=3)
    add_event(31, "p3-carry-1", type_name="Carry", team=AWAY, possession=3)
    add_event(32, "p3-pass-2", type_name="Pass", team=AWAY, possession=3)
    add_event(
        33,
        "tackle-duel",
        type_name="Duel",
        team=HOME,
        possession=4,
        location=[40.0, 35.0],
        with_frame=True,
    )
    for step in range(1, 15):
        add_event(
            33 + step,
            f"p4-pass-{step}",
            type_name="Pass",
            team=HOME,
            possession=4,
            location=[40.0 + step * 3, 35.0],
        )

    # Possession 5: link passes with collapsible completed Ball Receipt* and kept Incomplete receipt.
    add_event(60, "p5-pass-1", type_name="Pass", team=HOME, possession=5)
    add_event(61, "p5-rcpt-ok", type_name="Ball Receipt*", team=HOME, possession=5)
    add_event(62, "p5-carry-1", type_name="Carry", team=HOME, possession=5)
    add_event(63, "p5-pass-anchor", type_name="Pass", team=HOME, possession=5)
    add_event(
        64,
        "p5-rcpt-inc",
        type_name="Ball Receipt*",
        team=HOME,
        possession=5,
        ball_receipt={"outcome": {"id": 9, "name": "Incomplete"}},
    )
    add_event(65, "p5-carry-2", type_name="Carry", team=HOME, possession=5)
    add_event(66, "p5-pass-3", type_name="Pass", team=HOME, possession=5)

    store_and_transform(
        db,
        str(match_num),
        matches=match_payload(match_num),
        events=events_payload(*events_list),
        frames=frames_list,
    )
    match = db.exec(
        select(SoccerMatch).where(SoccerMatch.statsbomb_id == match_num)
    ).one()
    by_sid = {
        e.statsbomb_id: e
        for e in db.exec(select(Event).where(Event.match_id == match.id)).all()
    }
    return match, by_sid


def test_shot_clip_ends_on_outcome_and_excludes_next_restart(
    client: TestClient, db: Session
) -> None:
    match, events = _seed_clip_match(db, 96101)
    shot = events["96101-shot-1"]

    resp = client.get(
        f"{SOCCER}/matches/{match.id}/clip",
        params={"event_id": str(shot.id), "mode": "clip", "max_events": 12},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    assert body["mode"] == "clip"
    assert body["trigger_event_id"] == str(shot.id)
    assert len(body["events"]) == 12
    assert body["events"][-2]["statsbomb_id"] == "96101-shot-1"
    assert body["events"][-1]["statsbomb_id"] == "96101-gk-save-1"
    assert all(e["statsbomb_id"] != "96101-gk-restart" for e in body["events"])
    assert len(body["frames"]) == 2
    assert body["possession_event_count"] == 17


def test_tackle_clip_includes_pre_turnover_and_caps_transition(
    client: TestClient, db: Session
) -> None:
    match, events = _seed_clip_match(db, 96102)
    duel = events["96102-tackle-duel"]

    resp = client.get(
        f"{SOCCER}/matches/{match.id}/clip",
        params={"event_id": str(duel.id), "mode": "clip", "max_events": 12},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    ids = [e["statsbomb_id"] for e in body["events"]]
    assert len(ids) == 12
    assert "96102-p3-pass-1" in ids
    assert "96102-p3-pass-2" in ids
    assert "96102-tackle-duel" in ids
    assert ids.index("96102-tackle-duel") == 3
    assert "96102-p4-pass-8" in ids


def test_link_clip_collapses_completed_receipt_and_keeps_incomplete_and_anchor(
    client: TestClient, db: Session
) -> None:
    match, events = _seed_clip_match(db, 96103)
    anchor_pass = events["96103-p5-pass-anchor"]

    resp = client.get(
        f"{SOCCER}/matches/{match.id}/clip",
        params={"event_id": str(anchor_pass.id), "mode": "clip", "max_events": 12},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()

    ids = [e["statsbomb_id"] for e in body["events"]]
    assert "96103-p5-rcpt-ok" not in ids
    assert body["collapsed_receipt_count"] == 1
    assert "96103-p5-rcpt-inc" in ids
    assert "96103-p5-pass-anchor" in ids

    anchor_rcpt = events["96103-p5-rcpt-ok"]
    resp_rcpt = client.get(
        f"{SOCCER}/matches/{match.id}/clip",
        params={"event_id": str(anchor_rcpt.id), "mode": "clip", "max_events": 12},
    )
    assert resp_rcpt.status_code == 200
    assert any(
        e["statsbomb_id"] == "96103-p5-rcpt-ok" for e in resp_rcpt.json()["events"]
    )


def test_clip_event_and_possession_modes_and_errors(
    client: TestClient, db: Session
) -> None:
    match, events = _seed_clip_match(db, 96104)
    shot = events["96104-shot-1"]

    ev_resp = client.get(
        f"{SOCCER}/matches/{match.id}/clip",
        params={"event_id": str(shot.id), "mode": "event"},
    )
    assert ev_resp.status_code == 200
    ev_body = ev_resp.json()
    assert len(ev_body["events"]) == 1
    assert len(ev_body["frames"]) == 1

    poss_resp = client.get(
        f"{SOCCER}/matches/{match.id}/clip",
        params={"event_id": str(shot.id), "mode": "possession"},
    )
    assert poss_resp.status_code == 200
    assert len(poss_resp.json()["events"]) == 17

    assert client.get(f"{SOCCER}/matches/{match.id}/clip").status_code == 400
    assert (
        client.get(
            f"{SOCCER}/matches/{match.id}/clip",
            params={"possession": 1, "mode": "event"},
        ).status_code
        == 400
    )
    assert (
        client.get(
            f"{SOCCER}/matches/{uuid.uuid4()}/clip",
            params={"event_id": str(shot.id)},
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"{SOCCER}/matches/{match.id}/clip",
            params={"event_id": str(uuid.uuid4())},
        ).status_code
        == 404
    )
