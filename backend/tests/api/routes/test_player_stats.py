"""Player endpoints on the calculated layer: one match (#125), the match index,
and season and career stats (#126).

Match, player, team and competition ids 92001-92999 are reserved for this file.
"""

import uuid
from collections import Counter
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import settings
from app.core.models.match import SoccerMatch
from app.core.models.player import Player
from app.core.queue import procrastinate_app
from tests.utils.stats import run_stats_jobs
from tests.utils.statsbomb_raw import (
    event_payload,
    events_payload,
    lineup_player,
    lineups_payload,
    match_payload,
    stint,
    store_and_transform,
)

BASE = f"{settings.API_V1_STR}/soccer/players"

HOME = (92900, "Endpoint FC")
AWAY = (92901, "Away FC")
STARTER = (92001, "Full Match")
SUB = (92002, "Substitute")
UNUSED = (92003, "Bench")
OVERLAP = (92004, "Overlap")
AWAY_PLAYER = (92005, "Away Starter")
NOT_PLAYING = (92006, "Elsewhere")


@pytest.fixture(scope="module")
def seeded(db: Session) -> dict[str, Any]:
    """Two matches of one competition season and one of another, stats jobs
    run. The first match has every kind of participation."""
    events = [
        event_payload(
            1,
            type_name="Pass",
            team=HOME,
            player=STARTER,
            minute=1,
            **{"pass": {"outcome": {"id": 9, "name": "Incomplete"}}},
        ),
        event_payload(2, type_name="Pass", team=HOME, player=SUB, minute=61),
        event_payload(
            3,
            type_name="Shot",
            team=HOME,
            player=STARTER,
            minute=70,
            shot={"statsbomb_xg": 0.124, "outcome": {"id": 97, "name": "Goal"}},
        ),
        event_payload(4, type_name="Pass", team=AWAY, player=AWAY_PLAYER, minute=71),
        event_payload(
            5, type_name="Bad Behaviour", team=HOME, player=UNUSED, minute=80
        ),
        event_payload(6, type_name="Pass", team=HOME, player=STARTER, minute=85),
        event_payload(7, type_name="Half End", team=HOME, minute=92, second=30),
    ]
    lineups = lineups_payload(
        (
            HOME,
            [
                lineup_player(*STARTER, jersey_number=9),
                lineup_player(
                    *SUB,
                    jersey_number=14,
                    positions=[stint(start="60:00", start_reason="Substitution - On")],
                ),
                lineup_player(*UNUSED, jersey_number=30, positions=[]),
                lineup_player(
                    *OVERLAP,
                    jersey_number=5,
                    positions=[
                        stint(),
                        # Inside the stint above: no extra minutes.
                        stint(start="10:00", end="70:00"),
                    ],
                ),
            ],
        ),
        (AWAY, [lineup_player(*AWAY_PLAYER, jersey_number=7)]),
    )
    with procrastinate_app.open():
        db.execute(text("UPDATE procrastinate_jobs SET status = 'succeeded'"))
        db.commit()
        first = store_and_transform(
            db,
            92001,
            matches=match_payload(
                92001,
                competition_id=92001,
                season_id=92001,
                home=HOME,
                away=AWAY,
                match_date="2099-05-01",
                home_score=3,
                away_score=1,
            ),
            events=events_payload(*events),
            lineups=lineups,
        )
        second = store_and_transform(
            db,
            92002,
            matches=match_payload(
                92002,
                competition_id=92001,
                season_id=92001,
                home=AWAY,
                away=HOME,
                match_date="2099-05-08",
            ),
            events=events_payload(
                event_payload(1, team=HOME, player=STARTER, minute=5),
                event_payload(
                    2,
                    type_name="Shot",
                    team=HOME,
                    player=STARTER,
                    minute=6,
                    shot={"statsbomb_xg": 0.456},
                ),
                event_payload(3, type_name="Half End", team=HOME, minute=90),
            ),
            lineups=lineups_payload((HOME, [lineup_player(*STARTER)])),
        )
        # Another competition, same season label.
        cup = store_and_transform(
            db,
            92003,
            matches=match_payload(
                92003,
                competition_id=92002,
                season_id=92001,
                home=HOME,
                away=AWAY,
                match_date="2099-04-01",
            ),
            events=events_payload(
                event_payload(1, team=HOME, player=STARTER, minute=5),
                event_payload(2, type_name="Half End", team=HOME, minute=90),
            ),
            lineups=lineups_payload((HOME, [lineup_player(*STARTER)])),
        )
        run_stats_jobs(db)
    players = {
        ref: db.exec(select(Player.id).where(Player.statsbomb_id == ref[0])).one()
        for ref in (STARTER, SUB, UNUSED, OVERLAP, AWAY_PLAYER)
    }
    return {"first": first, "second": second, "cup": cup, "players": players}


@pytest.fixture(scope="module")
def headers(normal_user_token_headers: dict[str, str]) -> dict[str, str]:
    return normal_user_token_headers


def _get(client: TestClient, headers: dict[str, str], path: str, **params: Any) -> Any:
    response = client.get(f"{BASE}{path}", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


# ── One player (#121) ───────────────────────────────────────────────────────


def test_one_player(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][STARTER]
    body = _get(client, headers, f"/{player_id}")
    assert (body["id"], body["name"], body["statsbomb_id"]) == (
        str(player_id),
        "Full Match",
        STARTER[0],
    )
    assert body["match_count"] == 3


def test_one_player_404s(client: TestClient, headers: dict[str, str]) -> None:
    response = client.get(f"{BASE}/{uuid.uuid4()}", headers=headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Player not found"


def test_one_player_rejects_a_non_uuid(
    client: TestClient, headers: dict[str, str]
) -> None:
    response = client.get(f"{BASE}/not-a-uuid", headers=headers)
    assert response.status_code == 422


# ── One match (#125) ────────────────────────────────────────────────────────


def _line(type_name: str, count: int, per_90: float) -> dict[str, Any]:
    """A match stat line without qualifier values."""
    return {
        "type_name": type_name,
        "qualifier": "",
        "value": "",
        "count": count,
        "per_90": per_90,
        "breakdown": [],
    }


def _key(stats: list[dict[str, Any]]) -> dict[str, tuple[Any, ...]]:
    return {s["name"]: (s.get("count", s.get("total")), s["pct"]) for s in stats}


def test_a_full_match_starter(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][STARTER]
    body = _get(client, headers, f"/{player_id}/matches/{seeded['first']}")

    assert body["player_name"] == "Full Match"
    assert (body["match_date"], body["team_name"], body["opponent_name"]) == (
        "2099-05-01",
        "Endpoint FC",
        "Away FC",
    )
    assert (body["is_home"], body["team_score"], body["opponent_score"]) == (
        True,
        3,
        1,
    )
    assert (body["competition_name"], body["season_name"]) == ("Test League", "2099")
    assert (body["started"], body["appeared"], body["jersey_number"]) == (True, True, 9)
    # The open-ended stint ends at the match's last event, 92:30.
    assert body["minutes_played"] == 92.5
    assert [(s["from_seconds"], s["to_seconds"]) for s in body["stints"]] == [(0, 5550)]
    assert body["stints"][0]["position"] == "Center Forward"

    # Exactly this player's events in this match, in order.
    assert [e["index"] for e in body["events"]] == [1, 3, 6]
    assert {e["player"] for e in body["events"]} == {"Full Match"}
    counts = Counter(e["type_name"] for e in body["events"])
    assert {s["type_name"]: s["count"] for s in body["stats"]} == counts
    passes = next(s for s in body["stats"] if s["type_name"] == "Pass")
    assert passes["per_90"] == round(2 * 90 / 92.5, 2)
    # 0.124, to 2 decimals.
    assert body["xg"] == 0.12


def test_a_substitute(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][SUB]
    body = _get(client, headers, f"/{player_id}/matches/{seeded['first']}")
    assert (body["started"], body["appeared"]) == (False, True)
    assert body["minutes_played"] == 32.5
    assert body["stints"][0]["start_reason"] == "Substitution - On"
    assert body["stats"] == [_line("Pass", 1, round(90 / 32.5, 2))]


def test_an_unused_substitute(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][UNUSED]
    body = _get(client, headers, f"/{player_id}/matches/{seeded['first']}")
    assert (body["appeared"], body["minutes_played"], body["stints"]) == (
        False,
        0.0,
        [],
    )
    # Bench cards are still returned and counted, at 0 per 90.
    assert [e["type_name"] for e in body["events"]] == ["Bad Behaviour"]
    assert body["stats"] == [_line("Bad Behaviour", 1, 0.0)]


def test_xg_rates_without_minutes_or_appearances_are_0(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    """A shot by an unused substitute (no minutes, no appearance): its xG is
    counted, its rates are 0."""
    player = (92060, "Bench Shooter")
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            92060,
            matches=match_payload(
                92060, competition_id=92060, season_id=92060, home=HOME, away=AWAY
            ),
            events=events_payload(
                event_payload(
                    1,
                    type_name="Shot",
                    team=HOME,
                    player=player,
                    minute=10,
                    shot={"statsbomb_xg": 0.3},
                ),
            ),
            lineups=lineups_payload((HOME, [lineup_player(*player, positions=[])])),
        )
        run_stats_jobs(db)
    player_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92060)).one()
    match = _get(client, headers, f"/{player_id}/matches/{match_id}")
    assert (match["appeared"], match["minutes_played"], match["xg"]) == (
        False,
        0.0,
        0.3,
    )
    body = _get(client, headers, f"/{player_id}/stats")
    for totals in (body["seasons"][0], body["career"]):
        assert (totals["appearances"], totals["minutes_played"]) == (0, 0.0)
        assert (totals["xg"], totals["xg_per_90"], totals["xg_per_match"]) == (
            0.3,
            0.0,
            0.0,
        )


def test_overlapping_stints_count_once(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][OVERLAP]
    body = _get(client, headers, f"/{player_id}/matches/{seeded['first']}")
    assert len(body["stints"]) == 2
    assert body["minutes_played"] == 92.5


def test_an_away_player_sees_the_match_from_their_side(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][AWAY_PLAYER]
    body = _get(client, headers, f"/{player_id}/matches/{seeded['first']}")
    assert (body["team_name"], body["opponent_name"], body["is_home"]) == (
        "Away FC",
        "Endpoint FC",
        False,
    )
    assert (body["team_score"], body["opponent_score"]) == (1, 3)


@pytest.mark.parametrize(
    ("player", "match", "detail"),
    [
        ("unknown", "first", "Player not found"),
        (STARTER, "unknown", "Match not found"),
        (SUB, "second", "Player is not in this match's lineup"),
    ],
)
def test_one_match_404s(
    client: TestClient,
    headers: dict[str, str],
    seeded: dict[str, Any],
    player: Any,
    match: str,
    detail: str,
) -> None:
    player_id = seeded["players"].get(player, uuid.uuid4())
    match_id = seeded.get(match, uuid.uuid4())
    response = client.get(f"{BASE}/{player_id}/matches/{match_id}", headers=headers)
    assert response.status_code == 404
    assert response.json()["detail"] == detail


# ── Match index ─────────────────────────────────────────────────────────────


def test_the_match_index_is_newest_first(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][STARTER]
    body = _get(client, headers, f"/{player_id}/matches")
    assert body["count"] == 3
    assert [m["match_id"] for m in body["data"]] == [
        str(seeded["second"]),
        str(seeded["first"]),
        str(seeded["cup"]),
    ]
    latest = body["data"][0]
    assert (latest["is_home"], latest["opponent_name"], latest["started"]) == (
        False,
        "Away FC",
        True,
    )
    assert latest["minutes_played"] == 90.0
    assert [m["xg"] for m in body["data"]] == [0.46, 0.12, 0.0]


def test_the_match_index_filters_by_competition_season(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][STARTER]
    cup = _get(client, headers, f"/{player_id}/matches")["data"][2]
    body = _get(
        client,
        headers,
        f"/{player_id}/matches",
        competition_season_id=cup["competition_season_id"],
    )
    assert body["count"] == 1
    assert body["data"][0]["match_id"] == str(seeded["cup"])


def test_the_match_index_of_an_unknown_player_404s(
    client: TestClient, headers: dict[str, str]
) -> None:
    response = client.get(f"{BASE}/{uuid.uuid4()}/matches", headers=headers)
    assert response.status_code == 404


# ── Season and career stats (#126) ──────────────────────────────────────────


def test_season_and_career_stats(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][STARTER]
    body = _get(client, headers, f"/{player_id}/stats")
    seasons = {row["competition_season_id"]: row for row in body["seasons"]}
    # Two competitions sharing the "2099" label: two rows.
    assert len(seasons) == 2
    matches = _get(client, headers, f"/{player_id}/matches")["data"]
    league = seasons[matches[0]["competition_season_id"]]
    cup = seasons[matches[2]["competition_season_id"]]

    # The season row is the sum of its match rows.
    league_matches = [
        _get(client, headers, f"/{player_id}/matches/{m}")
        for m in (seeded["first"], seeded["second"])
    ]
    assert league["appearances"] == 2
    assert league["minutes_played"] == sum(m["minutes_played"] for m in league_matches)
    league_counts = Counter[str]()
    for match in league_matches:
        league_counts.update({s["type_name"]: s["count"] for s in match["stats"]})
    assert {s["type_name"]: s["total"] for s in league["stats"]} == league_counts
    passes = next(s for s in league["stats"] if s["type_name"] == "Pass")
    assert passes["total"] == 3
    assert passes["per_90"] == round(3 * 90 / 182.5, 2)
    assert passes["per_match"] == 1.5
    # 0.124 + 0.456 over 182.5 minutes and 2 appearances.
    assert (league["xg"], league["xg_per_90"], league["xg_per_match"]) == (
        0.58,
        round(0.58 * 90 / 182.5, 2),
        0.29,
    )
    assert (cup["xg"], cup["xg_per_90"], cup["xg_per_match"]) == (0.0, 0.0, 0.0)

    # The career row is the sum of the season rows.
    career = body["career"]
    assert career["appearances"] == league["appearances"] + cup["appearances"]
    assert career["minutes_played"] == league["minutes_played"] + cup["minutes_played"]
    assert (career["xg"], career["xg_per_90"], career["xg_per_match"]) == (
        0.58,
        round(0.58 * 90 / 272.5, 2),
        round(0.58 / 3, 2),
    )
    career_passes = next(s for s in career["stats"] if s["type_name"] == "Pass")
    assert career_passes["total"] == 4
    assert career_passes["per_match"] == round(4 / 3, 2)


def test_stats_no_longer_take_a_season_id(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][STARTER]
    everything = _get(client, headers, f"/{player_id}/stats")
    assert _get(client, headers, f"/{player_id}/stats", season_id=uuid.uuid4()) == (
        everything
    )


def test_stats_before_the_rollups_have_run(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    """In the lineup, but the stats jobs haven't run: the match is a distinct
    404, and there's no career row yet (null, not zeros)."""
    player = (92020, "Not Built Yet")
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            92020,
            matches=match_payload(
                92020, competition_id=92020, season_id=92020, home=HOME, away=AWAY
            ),
            lineups=lineups_payload((HOME, [lineup_player(*player)])),
        )
    db.execute(text("UPDATE procrastinate_jobs SET status = 'succeeded'"))
    db.commit()
    player_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92020)).one()

    response = client.get(f"{BASE}/{player_id}/matches/{match_id}", headers=headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Stats for this match are not built yet"
    body = _get(client, headers, f"/{player_id}/stats")
    assert (body["seasons"], body["career"]) == ([], None)


def test_seasons_are_ordered_by_year_newest_first(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    """Season names aren't ordered as text: "2016" (a single-year
    tournament) is newer than "2015/2016" and older than "2016/2017"."""
    player = (92030, "Many Seasons")
    # As text, "Spring Cup" would sort first and "2016" after "2016/2017"'s
    # year peers only by accident: a text sort fails this.
    names = ["2015/2016", "Spring Cup", "2016", "2014/2015", "2016/2017"]
    with procrastinate_app.open():
        for n, name in enumerate(names):
            match_id = 92030 + n
            store_and_transform(
                db,
                match_id,
                matches=match_payload(
                    match_id,
                    competition_id=match_id,
                    season_id=match_id,
                    home=HOME,
                    away=AWAY,
                    season={"season_id": match_id, "season_name": name},
                ),
                lineups=lineups_payload((HOME, [lineup_player(*player)])),
            )
        run_stats_jobs(db)
    player_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92030)).one()
    body = _get(client, headers, f"/{player_id}/stats")
    assert [row["season_name"] for row in body["seasons"]] == [
        "2016/2017",
        "2016",
        "2015/2016",
        "2014/2015",
        "Spring Cup",
    ]


def test_same_day_matches_are_ordered_by_kick_off_unknown_last(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    player = (92040, "Same Day")
    kick_offs = {92040: None, 92041: "15:00:00.000", 92042: "20:00:00.000"}
    with procrastinate_app.open():
        for match_id, kick_off in kick_offs.items():
            store_and_transform(
                db,
                match_id,
                matches=match_payload(
                    match_id,
                    competition_id=92040,
                    season_id=92040,
                    home=HOME,
                    away=AWAY,
                    match_date="2099-07-01",
                    kick_off=kick_off,
                ),
                lineups=lineups_payload((HOME, [lineup_player(*player)])),
            )
        run_stats_jobs(db)
    player_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92040)).one()
    data = _get(client, headers, f"/{player_id}/matches")["data"]
    ids = {
        m: db.exec(select(SoccerMatch.id).where(SoccerMatch.statsbomb_id == m)).one()
        for m in kick_offs
    }
    assert [d["match_id"] for d in data] == [
        str(ids[92042]),
        str(ids[92041]),
        str(ids[92040]),
    ]


@pytest.mark.parametrize("params", [{"skip": -1}, {"limit": 0}, {"limit": 201}])
def test_the_match_index_rejects_bad_paging(
    client: TestClient,
    headers: dict[str, str],
    seeded: dict[str, Any],
    params: dict[str, int],
) -> None:
    player_id = seeded["players"][STARTER]
    response = client.get(f"{BASE}/{player_id}/matches", headers=headers, params=params)
    assert response.status_code == 422


def test_shootout_kicks_are_listed_but_not_counted(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    """The match's event list keeps period 5 events; the counts leave them
    out."""
    player = (92050, "Penalty Taker")
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            92050,
            matches=match_payload(
                92050, competition_id=92050, season_id=92050, home=HOME, away=AWAY
            ),
            events=events_payload(
                event_payload(
                    1,
                    type_name="Shot",
                    team=HOME,
                    player=player,
                    minute=100,
                    period=3,
                    shot={"statsbomb_xg": 0.2},
                ),
                event_payload(2, type_name="Half End", team=HOME, minute=120, period=4),
                event_payload(
                    3,
                    type_name="Shot",
                    team=HOME,
                    player=player,
                    minute=121,
                    period=5,
                    shot={"statsbomb_xg": 0.76},
                ),
            ),
            lineups=lineups_payload((HOME, [lineup_player(*player)])),
        )
        run_stats_jobs(db)
    player_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92050)).one()
    body = _get(client, headers, f"/{player_id}/matches/{match_id}")
    assert [(e["type_name"], e["period"]) for e in body["events"]] == [
        ("Shot", 3),
        ("Shot", 5),
    ]
    assert body["stats"] == [_line("Shot", 1, 0.75)]
    assert body["xg"] == 0.2


def test_match_breakdowns_and_key_stats(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    """Each type lists its qualifier values; key stats are derived from them."""
    player_id = seeded["players"][STARTER]
    body = _get(client, headers, f"/{player_id}/matches/{seeded['first']}")
    stats = {s["type_name"]: s for s in body["stats"]}
    per_90 = round(90 / 92.5, 2)
    assert stats["Pass"]["breakdown"] == [
        {
            "type_name": "Pass",
            "qualifier": "pass_outcome",
            "value": "Incomplete",
            "count": 1,
            "per_90": per_90,
            "breakdown": [],
        }
    ]
    assert [(b["qualifier"], b["value"]) for b in stats["Shot"]["breakdown"]] == [
        ("shot_outcome", "Goal")
    ]
    key = _key(body["key_stats"])
    # One of two passes incomplete; the one shot scored.
    assert key["Passes"] == (2, None)
    assert key["Passes completed"] == (1, 50.0)
    assert key["Goals"] == (1, None)
    assert key["Shots on target"] == (1, 100.0)
    # No dribbles: no percentage rather than a division by 0.
    assert key["Dribbles completed"] == (0, None)
    sections: dict[str, set[str]] = {}
    for s in body["key_stats"]:
        sections.setdefault(s["name"], set()).add(s["group"])
    assert sections["Goals"] == sections["xG"] == {"Overview", "Attacking"}
    assert sections["Tackles"] == {"Defense"}
    # xG comes from the stats row, flagged as a decimal.
    xg = next(s for s in body["key_stats"] if s["name"] == "xG")
    assert xg["count"] == round(body["xg"], 2)
    assert xg["decimal"]
    assert not next(s for s in body["key_stats"] if s["name"] == "Goals")["decimal"]
    assert "xGA" not in sections  # a team's only
    goals = next(s for s in body["key_stats"] if s["name"] == "Goals")
    assert goals["per_90"] == per_90


def test_season_breakdowns_and_key_stats(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    player_id = seeded["players"][STARTER]
    career = _get(client, headers, f"/{player_id}/stats")["career"]
    passes = next(s for s in career["stats"] if s["type_name"] == "Pass")
    incomplete = passes["breakdown"][0]
    assert (incomplete["qualifier"], incomplete["value"], incomplete["total"]) == (
        "pass_outcome",
        "Incomplete",
        1,
    )
    assert incomplete["per_match"] == round(1 / 3, 2)
    key = _key(career["key_stats"])
    assert key["Passes completed"] == (3, 75.0)
    assert key["Goals"] == (1, None)


# ── Goalkeeping ─────────────────────────────────────────────────────────────


def _keeper_event(index: int, keeper: tuple[int, str], kind: str) -> dict[str, Any]:
    return event_payload(
        index,
        type_name="Goal Keeper",
        team=HOME,
        player=keeper,
        minute=index,
        goalkeeper={"type": {"id": 1, "name": kind}},
    )


def _away_shot(index: int, xg: float, **shot: Any) -> dict[str, Any]:
    return event_payload(
        index,
        type_name="Shot",
        team=AWAY,
        minute=index,
        shot={"statsbomb_xg": xg, **shot},
    )


def test_a_keeper_gets_a_goalkeeping_section_first(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    """A player who kept goal gets the Goalkeeping section, first, in every
    row and in the match; an outfield teammate doesn't get it at all. Goals
    prevented are xG faced less the goals scored past the keeper."""
    keeper, outfield = (92060, "Keeper"), (92061, "Outfield")
    goal = {"outcome": {"id": 97, "name": "Goal"}}
    saved = {"outcome": {"id": 100, "name": "Saved"}}
    # Wide: in xG faced, so in goals prevented too.
    wide = {"outcome": {"id": 98, "name": "Off T"}}
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            92060,
            matches=match_payload(
                92060,
                competition_id=92060,
                season_id=92060,
                home=HOME,
                away=AWAY,
                home_score=0,
                away_score=1,
            ),
            events=events_payload(
                _away_shot(1, 0.3, **saved),
                _keeper_event(2, keeper, "Shot Saved"),
                _away_shot(3, 0.4, **saved),
                _keeper_event(4, keeper, "Shot Saved"),
                _away_shot(5, 0.5, **goal),
                _keeper_event(6, keeper, "Goal Conceded"),
                _away_shot(7, 0.1, **wide),
                event_payload(8, type_name="Pass", team=HOME, player=outfield),
                event_payload(9, type_name="Half End", team=HOME, minute=90),
            ),
            lineups=lineups_payload(
                (
                    HOME,
                    [
                        lineup_player(*keeper, positions=[stint((1, "Goalkeeper"))]),
                        lineup_player(*outfield),
                    ],
                )
            ),
        )
        run_stats_jobs(db)
    keeper_id, outfield_id = (
        db.exec(select(Player.id).where(Player.statsbomb_id == n)).one()
        for n in (92060, 92061)
    )

    career = _get(client, headers, f"/{keeper_id}/stats")["career"]
    assert career["minutes_in_goal"] == 90.0
    assert career["key_stats"][0]["group"] == "Goalkeeping"
    keeping = {s["name"]: s for s in career["key_stats"] if s["group"] == "Goalkeeping"}
    expected = {
        "Clean sheets": (0, None),
        "Goals conceded": (1, None),
        "xG faced": (1.3, None),
        # 1.3 xG faced, 1 scored past the keeper.
        "Goals prevented": (0.3, None),
        "Shots on target faced": (3, None),
        "Saves": (2, 66.7),
    }
    assert {
        name: (keeping[name]["total"], keeping[name]["pct"]) for name in expected
    } == expected
    assert keeping["xG faced"]["decimal"] and keeping["Goals prevented"]["decimal"]
    assert not keeping["Clean sheets"]["decimal"]
    # Saves moved here from Defense.
    assert "Saves" not in {
        s["name"] for s in career["key_stats"] if s["group"] == "Defense"
    }
    # Rates per 90 minutes in goal, here all 90.
    assert keeping["Saves"]["per_90"] == 2.0
    match = _get(client, headers, f"/{keeper_id}/matches/{match_id}")
    assert match["key_stats"][0]["group"] == "Goalkeeping"
    assert match["minutes_in_goal"] == 90.0

    outfield_career = _get(client, headers, f"/{outfield_id}/stats")["career"]
    assert outfield_career["minutes_in_goal"] == 0
    outfield_match = _get(client, headers, f"/{outfield_id}/matches/{match_id}")
    for stats in (outfield_career, outfield_match):
        assert "Goalkeeping" not in {s["group"] for s in stats["key_stats"]}


def test_foundations_stats_on_player_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    player = (92070, "Aerial Crosser")
    incomplete = {"outcome": {"id": 9, "name": "Incomplete"}}
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            92070,
            matches=match_payload(
                92070, competition_id=92070, season_id=92070, home=HOME, away=AWAY
            ),
            events=events_payload(
                event_payload(
                    1,
                    type_name="Pass",
                    team=HOME,
                    player=player,
                    **{"pass": {"cross": True}},
                ),
                event_payload(
                    2,
                    type_name="Pass",
                    team=HOME,
                    player=player,
                    **{"pass": {"cross": True, **incomplete}},
                ),
                event_payload(
                    3,
                    type_name="Pass",
                    team=HOME,
                    player=player,
                    **{"pass": {"aerial_won": True}},
                ),
                event_payload(
                    4,
                    type_name="Duel",
                    team=HOME,
                    player=player,
                    duel={"type": {"id": 10, "name": "Aerial Lost"}},
                ),
                event_payload(5, type_name="Ball Recovery", team=HOME, player=player),
                event_payload(
                    6,
                    type_name="Ball Recovery",
                    team=HOME,
                    player=player,
                    ball_recovery={"recovery_failure": True},
                ),
                event_payload(7, type_name="Half End", team=HOME, minute=90),
            ),
            lineups=lineups_payload((HOME, [lineup_player(*player)])),
        )
        run_stats_jobs(db)

    player_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92070)).one()
    match = _get(client, headers, f"/{player_id}/matches/{match_id}")
    stats_body = _get(client, headers, f"/{player_id}/stats")
    for key_list in (
        match["key_stats"],
        stats_body["seasons"][0]["key_stats"],
        stats_body["career"]["key_stats"],
    ):
        by_name = {s["name"]: s for s in key_list}
        assert by_name["Crosses completed"]["group"] == "Attacking"
        assert by_name["Crosses completed"]["rated"] is True
        assert by_name["Crosses completed"]["decimal"] is False
        assert (
            by_name["Crosses completed"].get(
                "count", by_name["Crosses completed"].get("total")
            )
            == 1
        )
        assert by_name["Crosses completed"]["pct"] == 50.0
        assert by_name["Aerial duels"]["group"] == "Defense"
        assert by_name["Aerial duels won"]["group"] == "Defense"
        assert by_name["Aerial duels won"]["pct"] == 50.0
        assert (
            by_name["Ball recoveries"].get(
                "count", by_name["Ball recoveries"].get("total")
            )
            == 1
        )


def test_progression_section_on_player_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    passer, receiver = (92075, "Prog Passer"), (92076, "Prog Receiver")
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            92075,
            matches=match_payload(
                92075, competition_id=92075, season_id=92075, home=HOME, away=AWAY
            ),
            events=events_payload(
                event_payload(
                    1,
                    type_name="Pass",
                    team=HOME,
                    player=passer,
                    location=[60.0, 40.0],
                    **{
                        "pass": {
                            "end_location": [85.0, 40.0],
                            "recipient": {"id": receiver[0], "name": receiver[1]},
                        }
                    },
                ),
                event_payload(
                    2,
                    type_name="Carry",
                    team=HOME,
                    player=receiver,
                    location=[100.0, 40.0],
                    carry={"end_location": [108.0, 40.0]},
                ),
                event_payload(3, type_name="Half End", team=HOME, minute=90),
            ),
            lineups=lineups_payload(
                (HOME, [lineup_player(*passer), lineup_player(*receiver)])
            ),
        )
        run_stats_jobs(db)

    passer_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92075)).one()
    receiver_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92076)).one()
    p_match = _get(client, headers, f"/{passer_id}/matches/{match_id}")
    p_stats = _get(client, headers, f"/{passer_id}/stats")
    for key_list in (
        p_match["key_stats"],
        p_stats["seasons"][0]["key_stats"],
        p_stats["career"]["key_stats"],
    ):
        prog = {s["name"]: s for s in key_list if s["group"] == "Progression"}
        assert (
            prog["Progressive passes"].get(
                "count", prog["Progressive passes"].get("total")
            )
            == 1
        )
        assert prog["Progressive pass distance"]["decimal"] is True
        assert (
            prog["Progressive pass distance"].get(
                "count", prog["Progressive pass distance"].get("total")
            )
            == 25.0
        )
        assert (
            prog["Passes into final third"].get(
                "count", prog["Passes into final third"].get("total")
            )
            == 1
        )
        assert "Final third passes" not in prog

    r_stats = _get(client, headers, f"/{receiver_id}/stats")["career"]["key_stats"]
    r_prog = {s["name"]: s for s in r_stats if s["group"] == "Progression"}
    assert r_prog["Progressive passes received"]["total"] == 1
    assert r_prog["Progressive carries"]["total"] == 1
    assert r_prog["Carries into penalty area"]["total"] == 1
    assert r_prog["Progressive carry distance"]["total"] == 8.0


def test_finishing_and_chance_creation_on_player_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    creator, shooter = (92080, "Creator"), (92081, "Finisher")
    with procrastinate_app.open():
        for m_id, date, shot_x, xg, outcome in (
            (92080, "2099-08-01", 110.0, 0.4, "Goal"),
            (92081, "2099-08-08", 100.0, 0.2, "Saved"),
        ):
            store_and_transform(
                db,
                m_id,
                matches=match_payload(
                    m_id,
                    competition_id=92080,
                    season_id=92080,
                    home=HOME,
                    away=AWAY,
                    match_date=date,
                ),
                events=events_payload(
                    event_payload(
                        1,
                        event_id=f"{m_id}-kp",
                        type_name="Pass",
                        team=HOME,
                        player=creator,
                        **{
                            "pass": {
                                "assisted_shot_id": f"{m_id}-sh",
                                "shot_assist": True,
                            }
                        },
                    ),
                    event_payload(
                        2,
                        event_id=f"{m_id}-sh",
                        type_name="Shot",
                        team=HOME,
                        player=shooter,
                        location=[shot_x, 40.0],
                        shot={
                            "statsbomb_xg": xg,
                            "type": {"id": 87, "name": "Open Play"},
                            "outcome": {"id": 1, "name": outcome},
                            "key_pass_id": f"{m_id}-kp",
                        },
                    ),
                    event_payload(3, type_name="Half End", team=HOME, minute=90),
                ),
                lineups=lineups_payload(
                    (HOME, [lineup_player(*creator), lineup_player(*shooter)])
                ),
            )
        run_stats_jobs(db)

    creator_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92080)).one()
    shooter_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92081)).one()
    c_career = _get(client, headers, f"/{creator_id}/stats")["career"]["key_stats"]
    c_att = {s["name"]: s for s in c_career if s["group"] == "Attacking"}
    assert c_att["xAG"]["total"] == 0.6
    assert c_att["xAG"]["decimal"] is True
    assert c_att["SCA"]["total"] == 2
    assert c_att["GCA"]["total"] == 1
    assert c_att["Big chances created"]["total"] == 1
    c_ov = {s["name"]: s for s in c_career if s["group"] == "Overview"}
    assert c_ov["xAG"]["total"] == 0.6

    s_career = _get(client, headers, f"/{shooter_id}/stats")["career"]["key_stats"]
    fin = {s["name"]: s for s in s_career if s["group"] == "Finishing"}
    assert fin["Non-penalty goals"]["total"] == 1
    assert fin["npxG"]["total"] == 0.6
    assert fin["npG - npxG"]["total"] == 0.4
    # Ratio stats must stay invariant across total, per_90, and per_match (2 matches, 180 min)
    for name, expected in (("npxG / shot", 0.3), ("Avg shot distance", 15.0)):
        assert fin[name]["total"] == expected
        assert fin[name]["per_90"] == expected
        assert fin[name]["per_match"] == expected
        assert fin[name]["decimal"] is True


def test_passing_section_and_turnovers_on_player_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    player = (92085, "Ball Carrier")
    incomplete = {"outcome": {"id": 9, "name": "Incomplete"}}
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            92085,
            matches=match_payload(
                92085, competition_id=92085, season_id=92085, home=HOME, away=AWAY
            ),
            events=events_payload(
                event_payload(
                    1,
                    type_name="Pass",
                    team=HOME,
                    player=player,
                    under_pressure=True,
                    **{"pass": {"length": 10.0}},
                ),
                event_payload(
                    2,
                    type_name="Pass",
                    team=HOME,
                    player=player,
                    **{"pass": {"length": 20.0, **incomplete}},
                ),
                event_payload(
                    3,
                    type_name="Pass",
                    team=HOME,
                    player=player,
                    **{"pass": {"length": 35.0}},
                ),
                event_payload(4, type_name="Dispossessed", team=HOME, player=player),
                event_payload(5, type_name="Miscontrol", team=HOME, player=player),
                event_payload(
                    6,
                    type_name="Dribble",
                    team=HOME,
                    player=player,
                    dribble={"outcome": {"id": 9, "name": "Incomplete"}},
                ),
                event_payload(7, type_name="Half End", team=HOME, minute=90),
            ),
            lineups=lineups_payload((HOME, [lineup_player(*player)])),
        )
        run_stats_jobs(db)

    player_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92085)).one()
    p_match = _get(client, headers, f"/{player_id}/matches/{match_id}")
    p_stats = _get(client, headers, f"/{player_id}/stats")
    for key_list in (
        p_match["key_stats"],
        p_stats["seasons"][0]["key_stats"],
        p_stats["career"]["key_stats"],
    ):
        passing = {s["name"]: s for s in key_list if s["group"] == "Passing"}
        for team_only in (
            "Possession %",
            "Passes / possession",
            "Avg possession (s)",
            "Direct speed (yd/s)",
        ):
            assert team_only not in passing
        assert (
            passing["Short passes completed"].get(
                "count", passing["Short passes completed"].get("total")
            )
            == 1
        )
        assert passing["Short passes completed"]["pct"] == 100.0
        assert passing["Short passes completed"]["rated"] is True
        assert passing["Medium passes completed"]["pct"] == 0.0
        assert passing["Long passes completed"]["pct"] == 100.0
        assert passing["Passes under pressure completed"]["pct"] == 100.0

        midfield = {s["name"]: s for s in key_list if s["group"] == "Midfield"}
        assert (
            midfield["Turnovers"].get("count", midfield["Turnovers"].get("total")) == 3
        )
        assert (
            midfield["Dispossessed"].get("count", midfield["Dispossessed"].get("total"))
            == 1
        )
        assert (
            midfield["Miscontrols"].get("count", midfield["Miscontrols"].get("total"))
            == 1
        )


def test_pressing_and_defending_on_player_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    defender, opp = (92090, "Presser"), (92091, "Opp Player")
    with procrastinate_app.open():
        for m_id, date in ((92090, "2099-09-01"), (92091, "2099-09-08")):
            store_and_transform(
                db,
                m_id,
                matches=match_payload(
                    m_id,
                    competition_id=92090,
                    season_id=92090,
                    home=HOME,
                    away=AWAY,
                    match_date=date,
                ),
                events=events_payload(
                    event_payload(
                        1,
                        type_name="Pass",
                        team=HOME,
                        player=defender,
                        minute=0,
                        second=0,
                        duration=50.0,
                        possession=1,
                        possession_team={"id": HOME[0], "name": HOME[1]},
                    ),
                    event_payload(
                        2,
                        type_name="Pass",
                        team=AWAY,
                        player=opp,
                        minute=1,
                        second=0,
                        duration=50.0,
                        possession=2,
                        possession_team={"id": AWAY[0], "name": AWAY[1]},
                    ),
                    event_payload(
                        3,
                        type_name="Duel",
                        team=HOME,
                        player=defender,
                        minute=1,
                        second=10,
                        duration=0.0,
                        possession=2,
                        possession_team={"id": AWAY[0], "name": AWAY[1]},
                        location=[50.0, 40.0],
                        duel={
                            "type": {"id": 11, "name": "Tackle"},
                            "outcome": {"id": 4, "name": "Won"},
                        },
                    ),
                    event_payload(
                        4,
                        type_name="Dribbled Past",
                        team=HOME,
                        player=defender,
                        minute=1,
                        second=12,
                        duration=0.0,
                        possession=2,
                        possession_team={"id": AWAY[0], "name": AWAY[1]},
                        location=[55.0, 40.0],
                    ),
                    event_payload(
                        5,
                        type_name="Interception",
                        team=HOME,
                        player=defender,
                        minute=1,
                        second=15,
                        duration=0.0,
                        possession=2,
                        possession_team={"id": AWAY[0], "name": AWAY[1]},
                        location=[70.0, 40.0],
                        interception={"outcome": {"id": 4, "name": "Won"}},
                    ),
                    event_payload(
                        6,
                        type_name="Pressure",
                        team=HOME,
                        player=defender,
                        minute=1,
                        second=20,
                        duration=0.0,
                        possession=2,
                        possession_team={"id": AWAY[0], "name": AWAY[1]},
                        location=[90.0, 40.0],
                        counterpress=True,
                    ),
                    event_payload(
                        7,
                        type_name="Ball Recovery",
                        team=HOME,
                        player=defender,
                        minute=1,
                        second=23,
                        duration=0.0,
                        possession=3,
                        possession_team={"id": HOME[0], "name": HOME[1]},
                        location=[90.0, 40.0],
                    ),
                    event_payload(
                        8,
                        type_name="Shot",
                        team=HOME,
                        player=defender,
                        minute=1,
                        second=25,
                        duration=0.0,
                        possession=3,
                        possession_team={"id": HOME[0], "name": HOME[1]},
                        location=[105.0, 40.0],
                    ),
                    event_payload(
                        9,
                        type_name="Half End",
                        team=HOME,
                        minute=90,
                        second=0,
                        duration=0.0,
                        possession=4,
                    ),
                ),
                lineups=lineups_payload(
                    (HOME, [lineup_player(*defender)]),
                    (AWAY, [lineup_player(*opp)]),
                ),
            )
        run_stats_jobs(db)

    defender_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92090)).one()
    career = _get(client, headers, f"/{defender_id}/stats")["career"]["key_stats"]
    pressing = {s["name"]: s for s in career if s["group"] == "Pressing"}
    defense = {s["name"]: s for s in career if s["group"] == "Defense"}

    assert pressing["Pressure regains"]["total"] == 2
    assert pressing["Counterpress regains"]["total"] == 2
    assert pressing["High turnovers"]["total"] == 2
    assert pressing["High turnovers to shot"]["total"] == 2
    assert defense["Dribbled past"]["total"] == 2

    # 2 tackles won / (2 tackles + 2 dribbled past) = 50%; heights 50, 70, 90 -> 70.0
    for stat, expected in (
        (defense["Challenge win %"], 50.0),
        (pressing["Avg def action height"], 70.0),
    ):
        assert stat["total"] == expected
        assert stat["per_90"] == expected
        assert stat["per_match"] == expected
        assert stat["decimal"] is True

    # team own = 52s (spell 1: 50s, spell 3: 2s, spell 4: 0s), opp = 50s, total = 102s -> scale = 1.02
    assert defense["PAdj tackles"]["decimal"] is True
    assert defense["PAdj interceptions"]["decimal"] is True
    assert pressing["PAdj pressures"]["decimal"] is True
    assert defense["PAdj tackles"]["total"] == pytest.approx(2.04, abs=0.01)
    assert defense["PAdj tackles"]["per_match"] == pytest.approx(1.02, abs=0.01)
    assert defense["PAdj tackles"]["per_90"] == pytest.approx(1.02, abs=0.01)


def test_goalkeeping_extensions_and_impact_on_player_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    keeper, outfield = (92100, "Ext Keeper"), (92101, "Ext Outfield")
    incomplete = {"outcome": {"id": 9, "name": "Incomplete"}}
    with procrastinate_app.open():
        for m_id, date, sweeps_x, crosses_faced, claims, cong_defenders in (
            (92100, "2099-08-01", 16.0, 2, 1, [[110.0, 40.0]]),
            (
                92101,
                "2099-08-08",
                24.0,
                2,
                0,
                [[110.0, 40.0], [112.0, 40.0], [108.0, 40.0]],
            ),
        ):
            events = [
                event_payload(
                    1,
                    type_name="Pass",
                    team=HOME,
                    player=keeper,
                    minute=10,
                    **{"pass": {"length": 45.0}},
                ),
                event_payload(
                    2,
                    type_name="Pass",
                    team=HOME,
                    player=keeper,
                    minute=15,
                    **{"pass": {"length": 20.0, **incomplete}},
                ),
                event_payload(
                    3,
                    type_name="Goal Keeper",
                    team=HOME,
                    player=keeper,
                    minute=20,
                    location=[sweeps_x, 40.0],
                    goalkeeper={"type": {"id": 32, "name": "Keeper Sweeper"}},
                ),
                *(
                    event_payload(
                        4 + i,
                        type_name="Pass",
                        team=AWAY,
                        minute=25 + i,
                        **{"pass": {"cross": True}},
                    )
                    for i in range(crosses_faced)
                ),
                *(
                    event_payload(
                        10 + i,
                        type_name="Goal Keeper",
                        team=HOME,
                        player=keeper,
                        minute=30 + i,
                        goalkeeper={"type": {"id": 30, "name": "Collected"}},
                    )
                    for i in range(claims)
                ),
                event_payload(
                    15,
                    type_name="Shot",
                    team=HOME,
                    player=outfield,
                    minute=35,
                    location=[100.0, 40.0],
                    shot={
                        "statsbomb_xg": 0.4,
                        "outcome": {"id": 97, "name": "Goal"},
                        "freeze_frame": [
                            {
                                "location": loc,
                                "player": {"id": 92105 + idx, "name": f"Def {idx}"},
                                "position": {"id": 3, "name": "Right Center Back"},
                                "teammate": False,
                            }
                            for idx, loc in enumerate(cong_defenders)
                        ],
                    },
                ),
                event_payload(
                    16,
                    type_name="Shot",
                    team=AWAY,
                    minute=70,
                    period=2,
                    shot={"statsbomb_xg": 0.25},
                ),
                event_payload(17, type_name="Half End", team=HOME, minute=90, period=2),
            ]
            store_and_transform(
                db,
                m_id,
                matches=match_payload(
                    m_id,
                    competition_id=92100,
                    season_id=92100,
                    home=HOME,
                    away=AWAY,
                    match_date=date,
                ),
                events=events_payload(*events),
                lineups=lineups_payload(
                    (
                        HOME,
                        [
                            # Keeper plays 45 min in goal and 45 min outfield to verify minutes_in_goal per_90
                            lineup_player(
                                *keeper,
                                positions=[
                                    stint(
                                        (1, "Goalkeeper"),
                                        start="00:00",
                                        end="45:00",
                                        from_period=1,
                                        to_period=2,
                                    ),
                                    stint(
                                        (23, "Center Forward"),
                                        start="45:00",
                                        end=None,
                                        from_period=2,
                                    ),
                                ],
                            ),
                            lineup_player(*outfield),
                        ],
                    )
                ),
            )
        run_stats_jobs(db)

    keeper_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92100)).one()
    outfield_id = db.exec(select(Player.id).where(Player.statsbomb_id == 92101)).one()

    k_career = _get(client, headers, f"/{keeper_id}/stats")["career"]
    assert k_career["minutes_in_goal"] == 90.0
    assert k_career["minutes_played"] == 180.0
    k_gk = {s["name"]: s for s in k_career["key_stats"] if s["group"] == "Goalkeeping"}
    assert k_gk["GK launches"]["total"] == 2
    assert k_gk["GK launches"]["per_90"] == 2.0
    assert k_gk["GK launches completed"]["total"] == 2
    assert k_gk["GK launches completed"]["pct"] == 100.0
    for name, expected in (
        ("Crosses stopped %", 25.0),
        ("GK launch %", 50.0),
        ("Avg sweeper distance", 20.0),
    ):
        assert k_gk[name]["total"] == expected
        assert k_gk[name]["per_90"] == expected
        assert k_gk[name]["per_match"] == expected
        assert k_gk[name]["decimal"] is True

    o_career = _get(client, headers, f"/{outfield_id}/stats")["career"]["key_stats"]
    o_names = {s["name"] for s in o_career}
    for gk_stat in (
        "Crosses stopped %",
        "GK launch %",
        "Avg sweeper distance",
        "GK launches",
        "GK launches completed",
    ):
        assert gk_stat not in o_names
    o_groups = [s["group"] for s in o_career]
    assert "Impact" in o_groups
    assert o_groups.index("Impact") > o_groups.index("Defense")
    o_impact = {s["name"]: s for s in o_career if s["group"] == "Impact"}
    assert o_impact["Team goals on pitch"]["total"] == 2
    assert o_impact["Opp goals on pitch"]["total"] == 0
    assert o_impact["On-pitch GD"]["total"] == 2
    assert o_impact["On-pitch GD"]["decimal"] is False
    assert o_impact["Team xG on pitch"]["total"] == 0.8
    assert o_impact["Opp xG on pitch"]["total"] == 0.5
    assert o_impact["On-pitch xG diff"]["total"] == 0.3
    assert o_impact["On-pitch xG diff"]["decimal"] is True

    o_fin = {s["name"]: s for s in o_career if s["group"] == "Finishing"}
    assert o_fin["Avg shot congestion"]["total"] == 2.0
    assert o_fin["Avg shot congestion"]["per_90"] == 2.0
    assert o_fin["Avg shot congestion"]["per_match"] == 2.0
    assert o_fin["Avg shot congestion"]["decimal"] is True
