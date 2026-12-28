"""Team endpoints on the calculated layer (#132): one match, the match index,
and season and career stats.

Match, player, team and competition ids 89001-89999 are reserved for this file.
"""

import uuid
from collections import Counter
from collections.abc import Sequence
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app.core.config import settings
from app.core.models.team import Team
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

BASE = f"{settings.API_V1_STR}/soccer/teams"

HOME = (89900, "Team Endpoint FC")
AWAY = (89901, "Team Away FC")
OTHER = (89902, "Elsewhere FC")
PLAYER = (89001, "Team Player")


def _store(
    db: Session,
    match_id: int,
    home: tuple[int, str],
    away: tuple[int, str],
    events: Sequence[tuple[str, tuple[int, str]]] = (),
    xg: dict[int, float] | None = None,
    **fields: Any,
) -> uuid.UUID:
    """`xg` maps an event's position in `events` to its shot's xG."""
    xg = xg or {}
    return store_and_transform(
        db,
        match_id,
        matches=match_payload(match_id, home=home, away=away, **fields),
        events=events_payload(
            *(
                event_payload(
                    i + 1,
                    type_name=type_name,
                    team=team,
                    **({"shot": {"statsbomb_xg": xg[i]}} if i in xg else {}),
                )
                for i, (type_name, team) in enumerate(events)
            )
        ),
        lineups=lineups_payload((home, [lineup_player(*PLAYER)])),
    )


def _team_id(db: Session, team: tuple[int, str]) -> uuid.UUID:
    return db.exec(select(Team.id).where(Team.external_id == str(team[0]))).one()


FIRST_EVENTS = [
    ("Pass", HOME),
    ("Pass", HOME),
    ("Shot", HOME),
    ("Pass", AWAY),
    ("Clearance", AWAY),
    ("Clearance", AWAY),
]


@pytest.fixture(scope="module")
def seeded(db: Session) -> dict[str, Any]:
    """Two matches of one competition season and one of another, HOME
    against AWAY, plus one OTHER plays; stats jobs run."""
    league = {"competition_id": 89001, "season_id": 89001}
    with procrastinate_app.open():
        db.execute(text("UPDATE procrastinate_jobs SET status = 'succeeded'"))
        db.commit()
        first = _store(
            db,
            89001,
            HOME,
            AWAY,
            FIRST_EVENTS,
            xg={2: 0.314},
            match_date="2099-05-01",
            home_score=3,
            away_score=1,
            **league,
        )
        second = _store(
            db,
            89002,
            AWAY,
            HOME,
            [("Pass", HOME), ("Shot", AWAY), ("Shot", HOME)],
            xg={1: 0.4, 2: 0.238},
            match_date="2099-05-08",
            home_score=1,
            away_score=1,
            **league,
        )
        # Another competition, same season label.
        cup = _store(
            db,
            89003,
            HOME,
            AWAY,
            [("Pass", HOME)],
            match_date="2099-04-01",
            home_score=0,
            away_score=2,
            competition_id=89002,
            season_id=89001,
        )
        elsewhere = _store(db, 89004, OTHER, AWAY, **league)
        run_stats_jobs(db)
    teams = {team: _team_id(db, team) for team in (HOME, AWAY, OTHER)}
    return {
        "first": first,
        "second": second,
        "cup": cup,
        "elsewhere": elsewhere,
        "teams": teams,
    }


@pytest.fixture(scope="module")
def headers(normal_user_token_headers: dict[str, str]) -> dict[str, str]:
    return normal_user_token_headers


def _get(client: TestClient, headers: dict[str, str], path: str, **params: Any) -> Any:
    response = client.get(f"{BASE}{path}", headers=headers, params=params)
    assert response.status_code == 200, response.text
    return response.json()


# ── One match ───────────────────────────────────────────────────────────────


def test_one_match_from_each_side(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    home_id, away_id = seeded["teams"][HOME], seeded["teams"][AWAY]
    home = _get(client, headers, f"/{home_id}/matches/{seeded['first']}")
    away = _get(client, headers, f"/{away_id}/matches/{seeded['first']}")

    assert (home["match_date"], home["team_name"], home["opponent_name"]) == (
        "2099-05-01",
        "Team Endpoint FC",
        "Team Away FC",
    )
    assert (home["competition_name"], home["season_name"]) == ("Test League", "2099")
    assert (
        home["is_home"],
        home["goals_for"],
        home["goals_against"],
        home["result"],
    ) == (True, 3, 1, "W")
    assert (
        away["is_home"],
        away["goals_for"],
        away["goals_against"],
        away["result"],
    ) == (False, 1, 3, "L")
    assert away["opponent_id"] == str(home_id)
    # 0.314, to 2 decimals; one side's xG for is the other's against.
    assert (home["xg_for"], home["xg_against"]) == (0.31, 0.0)
    assert (away["xg_for"], away["xg_against"]) == (0.0, 0.31)

    for body, team in ((home, HOME), (away, AWAY)):
        expected = Counter(name for name, t in FIRST_EVENTS if t == team)
        assert {s["type_name"]: s["count"] for s in body["stats"]} == expected
    # Most frequent first.
    assert [s["type_name"] for s in home["stats"]] == ["Pass", "Shot"]


@pytest.mark.parametrize(
    ("team", "match", "detail"),
    [
        ("unknown", "first", "Team not found"),
        (HOME, "unknown", "Match not found"),
        (OTHER, "first", "Team did not play in this match"),
    ],
)
def test_one_match_404s(
    client: TestClient,
    headers: dict[str, str],
    seeded: dict[str, Any],
    team: Any,
    match: str,
    detail: str,
) -> None:
    team_id = seeded["teams"].get(team, uuid.uuid4())
    match_id = seeded.get(match, uuid.uuid4())
    response = client.get(f"{BASE}/{team_id}/matches/{match_id}", headers=headers)
    assert response.status_code == 404
    assert response.json()["detail"] == detail


# ── Match index ─────────────────────────────────────────────────────────────


def test_the_match_index_is_newest_first(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    team_id = seeded["teams"][HOME]
    body = _get(client, headers, f"/{team_id}/matches")
    assert body["count"] == 3
    assert [m["match_id"] for m in body["data"]] == [
        str(seeded["second"]),
        str(seeded["first"]),
        str(seeded["cup"]),
    ]
    latest = body["data"][0]
    assert (latest["is_home"], latest["opponent_name"], latest["result"]) == (
        False,
        "Team Away FC",
        "D",
    )
    assert [(m["xg_for"], m["xg_against"]) for m in body["data"]] == [
        (0.24, 0.4),
        (0.31, 0.0),
        (0.0, 0.0),
    ]


def test_the_match_index_filters_by_competition_season(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    team_id = seeded["teams"][HOME]
    cup = _get(client, headers, f"/{team_id}/matches")["data"][2]
    body = _get(
        client,
        headers,
        f"/{team_id}/matches",
        competition_season_id=cup["competition_season_id"],
    )
    assert body["count"] == 1
    assert body["data"][0]["match_id"] == str(seeded["cup"])


@pytest.mark.parametrize("path", ["/matches", "/stats"])
def test_an_unknown_team_404s(
    client: TestClient, headers: dict[str, str], path: str
) -> None:
    response = client.get(f"{BASE}/{uuid.uuid4()}{path}", headers=headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Team not found"


# ── Season and career stats ─────────────────────────────────────────────────


def test_season_and_career_stats(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    team_id = seeded["teams"][HOME]
    body = _get(client, headers, f"/{team_id}/stats")
    assert body["team_name"] == "Team Endpoint FC"
    seasons = {row["competition_season_id"]: row for row in body["seasons"]}
    assert len(seasons) == 2
    matches = _get(client, headers, f"/{team_id}/matches")["data"]
    league = seasons[matches[0]["competition_season_id"]]
    cup = seasons[matches[2]["competition_season_id"]]

    # The season row is the sum of its match rows.
    league_matches = [
        _get(client, headers, f"/{team_id}/matches/{m}")
        for m in (seeded["first"], seeded["second"])
    ]
    assert (league["matches_played"], league["wins"], league["draws"]) == (2, 1, 1)
    assert league["losses"] == 0
    assert league["goals_for"] == sum(m["goals_for"] for m in league_matches) == 4
    assert league["goals_against"] == sum(m["goals_against"] for m in league_matches)
    assert league["goals_for_per_match"] == 2.0
    league_counts = Counter[str]()
    for match in league_matches:
        league_counts.update({s["type_name"]: s["count"] for s in match["stats"]})
    assert {s["type_name"]: s["total"] for s in league["stats"]} == league_counts
    passes = next(s for s in league["stats"] if s["type_name"] == "Pass")
    assert (passes["total"], passes["per_match"]) == (3, 1.5)
    # 0.314 + 0.238 for, 0.4 against, over 2 matches.
    assert (league["xg_for"], league["xg_against"]) == (0.55, 0.4)
    assert (league["xg_for_per_match"], league["xg_against_per_match"]) == (
        0.28,
        0.2,
    )

    # The career row is the sum of the season rows.
    career = body["career"]
    for field in ("matches_played", "wins", "draws", "losses"):
        assert career[field] == league[field] + cup[field], field
    assert (career["goals_for"], career["goals_against"]) == (4, 4)
    assert career["goals_against_per_match"] == round(4 / 3, 2)
    assert (career["xg_for"], career["xg_against"]) == (0.55, 0.4)
    assert (career["xg_for_per_match"], career["xg_against_per_match"]) == (
        round(0.552 / 3, 2),
        round(0.4 / 3, 2),
    )
    career_passes = next(s for s in career["stats"] if s["type_name"] == "Pass")
    assert (career_passes["total"], career_passes["per_match"]) == (4, round(4 / 3, 2))


def test_stats_before_the_stats_jobs_have_run(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    """In the match, but the stats jobs haven't run: the match is a distinct
    404, and there are no season or career rows yet (null, not zeros)."""
    team = (89920, "Not Built Yet FC")
    with procrastinate_app.open():
        match_id = _store(db, 89020, team, AWAY, competition_id=89020, season_id=89020)
    db.execute(text("UPDATE procrastinate_jobs SET status = 'succeeded'"))
    db.commit()
    team_id = _team_id(db, team)

    response = client.get(f"{BASE}/{team_id}/matches/{match_id}", headers=headers)
    assert response.status_code == 404
    assert response.json()["detail"] == "Stats for this match are not built yet"
    body = _get(client, headers, f"/{team_id}/stats")
    assert (body["seasons"], body["career"]) == ([], None)
    assert _get(client, headers, f"/{team_id}/matches")["count"] == 0


def test_seasons_are_ordered_by_year_newest_first(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    """The same order as the player endpoint: "2016" is newer than
    "2015/2016" and older than "2016/2017"; names without a year last."""
    team = (89930, "Many Seasons FC")
    names = ["2015/2016", "Spring Cup", "2016", "2014/2015", "2016/2017"]
    with procrastinate_app.open():
        for n, name in enumerate(names):
            match_id = 89030 + n
            _store(
                db,
                match_id,
                team,
                AWAY,
                competition_id=match_id,
                season_id=match_id,
                season={"season_id": match_id, "season_name": name},
            )
        run_stats_jobs(db)
    body = _get(client, headers, f"/{_team_id(db, team)}/stats")
    assert [row["season_name"] for row in body["seasons"]] == [
        "2016/2017",
        "2016",
        "2015/2016",
        "2014/2015",
        "Spring Cup",
    ]


@pytest.mark.parametrize("params", [{"skip": -1}, {"limit": 0}, {"limit": 201}])
def test_the_match_index_rejects_bad_paging(
    client: TestClient,
    headers: dict[str, str],
    seeded: dict[str, Any],
    params: dict[str, int],
) -> None:
    team_id = seeded["teams"][HOME]
    response = client.get(f"{BASE}/{team_id}/matches", headers=headers, params=params)
    assert response.status_code == 422


def test_shootout_kicks_are_listed_but_not_counted(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    """The match's event list keeps period 5 events; the team's counts leave
    them out."""
    team = (89940, "Shootout FC")
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            89040,
            matches=match_payload(
                89040, competition_id=89040, season_id=89040, home=team, away=AWAY
            ),
            events=events_payload(
                event_payload(
                    1,
                    type_name="Shot",
                    team=team,
                    minute=100,
                    period=3,
                    shot={"statsbomb_xg": 0.15},
                ),
                *(
                    event_payload(
                        n,
                        type_name="Shot",
                        team=t,
                        minute=120 + n,
                        period=5,
                        shot={"statsbomb_xg": 0.76},
                    )
                    for n, t in ((2, team), (3, AWAY))
                ),
            ),
            lineups=lineups_payload((team, [lineup_player(*PLAYER)])),
        )
        run_stats_jobs(db)
    response = client.get(
        f"{settings.API_V1_STR}/soccer/events/",
        headers=headers,
        params={"match_id": str(match_id)},
    )
    assert response.status_code == 200, response.text
    assert [e["period"] for e in response.json()["data"]] == [3, 5, 5]
    body = _get(client, headers, f"/{_team_id(db, team)}/matches/{match_id}")
    assert body["stats"] == [
        {"type_name": "Shot", "qualifier": "", "value": "", "count": 1, "breakdown": []}
    ]
    assert (body["xg_for"], body["xg_against"]) == (0.15, 0.0)


def test_key_stats(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    """Key stats come from the team's counts, at match, season and career
    level. The seeded passes have no outcome, so they're all complete."""
    home_id = seeded["teams"][HOME]
    match = _get(client, headers, f"/{home_id}/matches/{seeded['first']}")
    passes = Counter(name for name, t in FIRST_EVENTS if t == HOME)["Pass"]
    key = {s["name"]: (s["count"], s["pct"]) for s in match["key_stats"]}
    assert key["Passes"] == (passes, None)
    assert key["Passes completed"] == (passes, 100.0)
    assert key["Shots on target"] == (0, 0.0)

    career = _get(client, headers, f"/{home_id}/stats")["career"]
    shots = next(s for s in career["key_stats"] if s["name"] == "Shots")
    total = next(s for s in career["stats"] if s["type_name"] == "Shot")
    assert (shots["total"], shots["per_match"]) == (total["total"], total["per_match"])

    # xG and xGA are placed like key stats, with the stats row's own rates.
    sections: dict[str, set[str]] = {}
    for s in career["key_stats"]:
        sections.setdefault(s["name"], set()).add(s["group"])
    assert sections["xG"] == {"Overview", "Attacking"}
    assert sections["xGA"] == {"Overview"}
    xg = {s["name"]: s for s in career["key_stats"]}
    assert (xg["xG"]["total"], xg["xG"]["per_match"]) == (
        career["xg_for"],
        career["xg_for_per_match"],
    )
    assert xg["xGA"]["per_match"] == career["xg_against_per_match"]


def test_one_team(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    body = _get(client, headers, f"/{seeded['teams'][HOME]}")
    assert body["name"] == "Team Endpoint FC"
    response = client.get(
        f"{settings.API_V1_STR}/soccer/teams/{uuid.uuid4()}", headers=headers
    )
    assert response.status_code == 404


def test_a_teams_goalkeeping_section_comes_last(
    client: TestClient, headers: dict[str, str], seeded: dict[str, Any]
) -> None:
    """Every team gets the Goalkeeping section, after its own play. Its xG
    faced is the xG against, and its goals conceded the goals against."""
    home_id = seeded["teams"][HOME]
    career = _get(client, headers, f"/{home_id}/stats")["career"]
    groups = [s["group"] for s in career["key_stats"]]
    assert groups[-1] == "Goalkeeping"
    assert groups.index("Goalkeeping") > groups.index("Defense")
    keeping = {
        s["name"]: s["total"]
        for s in career["key_stats"]
        if s["group"] == "Goalkeeping"
    }
    assert keeping["xG faced"] == career["xg_against"]
    assert keeping["Goals conceded"] == career["goals_against"]
    assert keeping["Clean sheets"] == career["clean_sheets"]


def test_foundations_stats_on_team_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    team = (89950, "Foundations FC")
    incomplete = {"outcome": {"id": 9, "name": "Incomplete"}}
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            89050,
            matches=match_payload(
                89050, competition_id=89050, season_id=89050, home=team, away=AWAY
            ),
            events=events_payload(
                event_payload(
                    1,
                    type_name="Pass",
                    team=team,
                    **{"pass": {"cross": True}},
                ),
                event_payload(
                    2,
                    type_name="Pass",
                    team=team,
                    **{"pass": {"cross": True, **incomplete}},
                ),
                event_payload(
                    3,
                    type_name="Pass",
                    team=team,
                    **{"pass": {"aerial_won": True}},
                ),
                event_payload(
                    4,
                    type_name="Duel",
                    team=team,
                    duel={"type": {"id": 10, "name": "Aerial Lost"}},
                ),
                event_payload(5, type_name="Ball Recovery", team=team),
                event_payload(
                    6,
                    type_name="Ball Recovery",
                    team=team,
                    ball_recovery={"recovery_failure": True},
                ),
            ),
            lineups=lineups_payload((team, [lineup_player(*PLAYER)])),
        )
        run_stats_jobs(db)

    team_id = _team_id(db, team)
    match = _get(client, headers, f"/{team_id}/matches/{match_id}")
    stats_body = _get(client, headers, f"/{team_id}/stats")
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


def test_progression_section_on_team_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    team, opp = (89955, "Progression FC"), (89956, "Block FC")
    with procrastinate_app.open():
        match_id = store_and_transform(
            db,
            89055,
            matches=match_payload(
                89055, competition_id=89055, season_id=89055, home=team, away=opp
            ),
            events=events_payload(
                event_payload(
                    1,
                    type_name="Pass",
                    team=team,
                    location=[85.0, 40.0],
                    **{"pass": {"end_location": [105.0, 40.0]}},
                ),
                event_payload(
                    2,
                    type_name="Pass",
                    team=team,
                    location=[90.0, 40.0],
                    **{"pass": {"end_location": [95.0, 40.0]}},
                ),
                event_payload(
                    3,
                    type_name="Pass",
                    team=team,
                    location=[80.0, 40.0],
                    **{"pass": {"end_location": [85.0, 40.0]}},
                ),
                event_payload(
                    4,
                    type_name="Pass",
                    team=opp,
                    location=[82.0, 40.0],
                    **{"pass": {"end_location": [90.0, 40.0]}},
                ),
            ),
            lineups=lineups_payload((team, [lineup_player(*PLAYER)])),
        )
        run_stats_jobs(db)

    team_id = _team_id(db, team)
    t_match = _get(client, headers, f"/{team_id}/matches/{match_id}")
    t_stats = _get(client, headers, f"/{team_id}/stats")
    for key_list in (
        t_match["key_stats"],
        t_stats["seasons"][0]["key_stats"],
        t_stats["career"]["key_stats"],
    ):
        prog = {s["name"]: s for s in key_list if s["group"] == "Progression"}
        assert "Progressive passes received" not in prog
        assert prog["Final third passes"]["rated"] is True
        assert prog["Final third passes"]["decimal"] is False
        assert (
            prog["Final third passes"].get(
                "count", prog["Final third passes"].get("total")
            )
            == 3
        )
        assert prog["Final third passes"]["pct"] == 75.0
        assert (
            prog["Progressive passes"].get(
                "count", prog["Progressive passes"].get("total")
            )
            == 1
        )
        assert (
            prog["Passes into penalty area"].get(
                "count", prog["Passes into penalty area"].get("total")
            )
            == 1
        )
        assert (
            prog["Deep completions"].get("count", prog["Deep completions"].get("total"))
            == 1
        )


def test_finishing_ratio_invariance_on_team_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    team, opp = (89960, "Finishing FC"), (89961, "Target FC")
    with procrastinate_app.open():
        for m_id, date, shot_x, xg, outcome in (
            (89060, "2099-08-01", 110.0, 0.4, "Goal"),
            (89061, "2099-08-08", 100.0, 0.2, "Saved"),
        ):
            store_and_transform(
                db,
                m_id,
                matches=match_payload(
                    m_id,
                    competition_id=89060,
                    season_id=89060,
                    home=team,
                    away=opp,
                    match_date=date,
                ),
                events=events_payload(
                    event_payload(
                        1,
                        type_name="Shot",
                        team=team,
                        location=[shot_x, 40.0],
                        shot={
                            "statsbomb_xg": xg,
                            "type": {"id": 87, "name": "Open Play"},
                            "outcome": {"id": 1, "name": outcome},
                        },
                    ),
                ),
                lineups=lineups_payload((team, [lineup_player(*PLAYER)])),
            )
        run_stats_jobs(db)

    team_id = _team_id(db, team)
    career = _get(client, headers, f"/{team_id}/stats")["career"]["key_stats"]
    fin = {s["name"]: s for s in career if s["group"] == "Finishing"}
    assert fin["Non-penalty goals"]["total"] == 1
    assert fin["npxG"]["total"] == 0.6
    assert fin["npG - npxG"]["total"] == 0.4
    for name, expected in (("npxG / shot", 0.3), ("Avg shot distance", 15.0)):
        assert fin[name]["total"] == expected
        assert fin[name]["per_match"] == expected
        assert fin[name]["decimal"] is True


def test_passing_and_possession_ratio_invariance_on_team_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    team, opp = (89965, "Possession FC"), (89966, "Chaser FC")
    team_ref = {"id": team[0], "name": team[1]}
    opp_ref = {"id": opp[0], "name": opp[1]}
    with procrastinate_app.open():
        for m_id, date, home_events in (
            (
                89065,
                "2099-09-01",
                [
                    event_payload(
                        1,
                        type_name="Pass",
                        team=team,
                        possession=1,
                        possession_team=team_ref,
                        location=[20.0, 40.0],
                        minute=0,
                        second=0,
                        duration=5.0,
                        **{"pass": {"end_location": [40.0, 40.0], "length": 20.0}},
                    ),
                    event_payload(
                        2,
                        type_name="Pass",
                        team=team,
                        possession=1,
                        possession_team=team_ref,
                        location=[40.0, 40.0],
                        minute=0,
                        second=5,
                        duration=5.0,
                        **{"pass": {"end_location": [70.0, 40.0], "length": 30.0}},
                    ),
                    event_payload(
                        3,
                        type_name="Pass",
                        team=opp,
                        possession=2,
                        possession_team=opp_ref,
                        location=[60.0, 40.0],
                        minute=1,
                        second=0,
                        duration=10.0,
                        **{"pass": {"end_location": [50.0, 40.0], "length": 10.0}},
                    ),
                ],
            ),
            (
                89066,
                "2099-09-08",
                [
                    event_payload(
                        1,
                        type_name="Pass",
                        team=team,
                        possession=1,
                        possession_team=team_ref,
                        location=[30.0, 40.0],
                        minute=0,
                        second=0,
                        duration=10.0,
                        under_pressure=True,
                        **{"pass": {"end_location": [40.0, 40.0], "length": 10.0}},
                    ),
                    event_payload(
                        2,
                        type_name="Pass",
                        team=opp,
                        possession=2,
                        possession_team=opp_ref,
                        location=[70.0, 40.0],
                        minute=1,
                        second=0,
                        duration=10.0,
                        **{"pass": {"end_location": [50.0, 40.0], "length": 20.0}},
                    ),
                ],
            ),
        ):
            store_and_transform(
                db,
                m_id,
                matches=match_payload(
                    m_id,
                    competition_id=89065,
                    season_id=89065,
                    home=team,
                    away=opp,
                    match_date=date,
                ),
                events=events_payload(*home_events),
                lineups=lineups_payload((team, [lineup_player(*PLAYER)])),
            )
        run_stats_jobs(db)

    team_id = _team_id(db, team)
    career = _get(client, headers, f"/{team_id}/stats")["career"]["key_stats"]
    passing = {s["name"]: s for s in career if s["group"] == "Passing"}
    overview = {s["name"]: s for s in career if s["group"] == "Overview"}

    # Total across 2 matches: poss_seconds=20, match_poss_seconds=40, possessions=2,
    # poss_passes=3, direct_yards=60, direct_seconds=20.
    expected_ratios = (
        ("Possession %", 50.0),
        ("Passes / possession", 1.5),
        ("Avg possession (s)", 10.0),
        ("Direct speed (yd/s)", 3.0),
    )
    for name, expected in expected_ratios:
        assert passing[name]["total"] == expected
        assert passing[name]["per_match"] == expected
        assert passing[name]["decimal"] is True

    assert overview["Possession %"]["total"] == 50.0
    assert overview["Possession %"]["per_match"] == 50.0
    assert passing["Short passes"]["total"] == 1
    assert passing["Medium passes"]["total"] == 2
    assert passing["Passes under pressure"]["total"] == 1


def test_pressing_and_defending_on_team_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    team, opp = (89970, "Pressing FC"), (89971, "BuildUp FC")
    with procrastinate_app.open():
        for m_id, date in ((89070, "2099-09-01"), (89071, "2099-09-08")):
            store_and_transform(
                db,
                m_id,
                matches=match_payload(
                    m_id,
                    competition_id=89070,
                    season_id=89070,
                    home=team,
                    away=opp,
                    match_date=date,
                ),
                events=events_payload(
                    event_payload(
                        1,
                        type_name="Pass",
                        team=team,
                        minute=0,
                        second=0,
                        duration=40.0,
                        possession=1,
                        possession_team={"id": team[0], "name": team[1]},
                        location=[50.0, 40.0],
                    ),
                    event_payload(
                        2,
                        type_name="Pass",
                        team=opp,
                        minute=1,
                        second=0,
                        duration=20.0,
                        possession=2,
                        possession_team={"id": opp[0], "name": opp[1]},
                        location=[30.0, 40.0],
                    ),
                    event_payload(
                        3,
                        type_name="Pass",
                        team=opp,
                        minute=1,
                        second=20,
                        duration=20.0,
                        possession=2,
                        possession_team={"id": opp[0], "name": opp[1]},
                        location=[40.0, 40.0],
                    ),
                    event_payload(
                        4,
                        type_name="Pass",
                        team=opp,
                        minute=1,
                        second=40,
                        duration=20.0,
                        possession=2,
                        possession_team={"id": opp[0], "name": opp[1]},
                        location=[50.0, 40.0],
                    ),
                    event_payload(
                        5,
                        type_name="Pass",
                        team=opp,
                        minute=2,
                        second=0,
                        duration=20.0,
                        possession=2,
                        possession_team={"id": opp[0], "name": opp[1]},
                        location=[60.0, 40.0],
                    ),
                    event_payload(
                        6,
                        type_name="Duel",
                        team=team,
                        minute=2,
                        second=10,
                        duration=0.0,
                        possession=2,
                        possession_team={"id": opp[0], "name": opp[1]},
                        location=[50.0, 40.0],
                        duel={
                            "type": {"id": 11, "name": "Tackle"},
                            "outcome": {"id": 4, "name": "Won"},
                        },
                    ),
                    event_payload(
                        7,
                        type_name="Dribbled Past",
                        team=team,
                        minute=2,
                        second=12,
                        duration=0.0,
                        possession=2,
                        possession_team={"id": opp[0], "name": opp[1]},
                        location=[70.0, 40.0],
                    ),
                    event_payload(
                        8,
                        type_name="Interception",
                        team=team,
                        minute=2,
                        second=15,
                        duration=0.0,
                        possession=2,
                        possession_team={"id": opp[0], "name": opp[1]},
                        location=[70.0, 40.0],
                        interception={"outcome": {"id": 4, "name": "Won"}},
                    ),
                    event_payload(
                        9,
                        type_name="Pressure",
                        team=team,
                        minute=2,
                        second=20,
                        duration=0.0,
                        possession=2,
                        possession_team={"id": opp[0], "name": opp[1]},
                        location=[90.0, 40.0],
                        counterpress=True,
                    ),
                    event_payload(
                        10,
                        type_name="Ball Recovery",
                        team=team,
                        minute=2,
                        second=22,
                        duration=0.0,
                        possession=3,
                        possession_team={"id": team[0], "name": team[1]},
                        location=[85.0, 40.0],
                    ),
                    event_payload(
                        11,
                        type_name="Shot",
                        team=team,
                        minute=2,
                        second=24,
                        duration=0.0,
                        possession=3,
                        possession_team={"id": team[0], "name": team[1]},
                        location=[105.0, 40.0],
                    ),
                ),
                lineups=lineups_payload((team, [lineup_player(*PLAYER)])),
            )
        run_stats_jobs(db)

    team_id = _team_id(db, team)
    career = _get(client, headers, f"/{team_id}/stats")["career"]["key_stats"]
    pressing = {s["name"]: s for s in career if s["group"] == "Pressing"}
    defense = {s["name"]: s for s in career if s["group"] == "Defense"}

    assert pressing["Pressure regains"]["total"] == 2
    assert pressing["Counterpress regains"]["total"] == 2
    assert pressing["High turnovers"]["total"] == 2
    assert pressing["High turnovers to shot"]["total"] == 2
    assert defense["Dribbled past"]["total"] == 2

    # PPDA = 4 opp passes / 3 def actions (tackle, dribbled past, interception) = 1.33
    # Challenge win % = 2 / (2 + 2) = 50.0; Avg def action height = (50 + 70 + 90) / 3 = 70.0
    for stat, expected in (
        (pressing["PPDA"], 1.33),
        (defense["Challenge win %"], 50.0),
        (pressing["Avg def action height"], 70.0),
    ):
        assert stat["total"] == expected
        assert stat["per_match"] == expected
        assert stat["decimal"] is True

    # PAdj scales with possession: team own = 42s, opp own = 80s, total = 122s -> scale = 0.5 / (80/122) = 0.7625
    # Across 2 matches: tackles = 2 * 0.7625 = 1.53 (1.525 rounded), per_match = 0.76
    assert defense["PAdj tackles"]["decimal"] is True
    assert defense["PAdj interceptions"]["decimal"] is True
    assert pressing["PAdj pressures"]["decimal"] is True
    assert defense["PAdj tackles"]["total"] == pytest.approx(1.53, abs=0.01)
    assert defense["PAdj tackles"]["per_match"] == pytest.approx(0.76, abs=0.01)


def test_goalkeeping_extensions_and_no_impact_on_team_endpoints(
    client: TestClient, headers: dict[str, str], db: Session
) -> None:
    team, opp = (89980, "GK Team FC"), (89981, "Cross Team FC")
    keeper = (89080, "Team Keeper")
    with procrastinate_app.open():
        for m_id, date, sweeps_x, cong_defenders in (
            (89080, "2099-08-01", 16.0, [[110.0, 40.0]]),
            (89081, "2099-08-08", 24.0, [[110.0, 40.0], [112.0, 40.0], [108.0, 40.0]]),
        ):
            store_and_transform(
                db,
                m_id,
                matches=match_payload(
                    m_id,
                    competition_id=89080,
                    season_id=89080,
                    home=team,
                    away=opp,
                    match_date=date,
                ),
                events=events_payload(
                    event_payload(
                        1,
                        type_name="Pass",
                        team=team,
                        player=keeper,
                        minute=10,
                        **{"pass": {"length": 45.0}},
                    ),
                    event_payload(
                        2,
                        type_name="Pass",
                        team=opp,
                        minute=15,
                        **{"pass": {"cross": True}},
                    ),
                    event_payload(
                        3,
                        type_name="Goal Keeper",
                        team=team,
                        player=keeper,
                        minute=20,
                        location=[sweeps_x, 40.0],
                        goalkeeper={"type": {"id": 32, "name": "Keeper Sweeper"}},
                    ),
                    event_payload(
                        4,
                        type_name="Shot",
                        team=team,
                        player=keeper,
                        minute=30,
                        location=[100.0, 40.0],
                        shot={
                            "statsbomb_xg": 0.2,
                            "freeze_frame": [
                                {
                                    "location": loc,
                                    "player": {"id": 89085 + idx, "name": f"Def {idx}"},
                                    "position": {"id": 3, "name": "Right Center Back"},
                                    "teammate": False,
                                }
                                for idx, loc in enumerate(cong_defenders)
                            ],
                        },
                    ),
                    event_payload(5, type_name="Half End", team=team, minute=90),
                ),
                lineups=lineups_payload(
                    (
                        team,
                        [lineup_player(*keeper, positions=[stint((1, "Goalkeeper"))])],
                    )
                ),
            )
        run_stats_jobs(db)

    team_id = _team_id(db, team)
    career = _get(client, headers, f"/{team_id}/stats")["career"]["key_stats"]
    groups = [s["group"] for s in career]
    assert "Impact" not in groups
    assert groups[-1] == "Goalkeeping"

    gk = {s["name"]: s for s in career if s["group"] == "Goalkeeping"}
    assert gk["GK launches"]["total"] == 2
    assert gk["GK launches completed"]["total"] == 2
    for name, expected in (
        ("Crosses stopped %", 0.0),
        ("GK launch %", 100.0),
        ("Avg sweeper distance", 20.0),
    ):
        assert gk[name]["total"] == expected
        assert gk[name]["per_match"] == expected
        assert gk[name]["decimal"] is True

    fin = {s["name"]: s for s in career if s["group"] == "Finishing"}
    assert fin["Avg shot congestion"]["total"] == 2.0
    assert fin["Avg shot congestion"]["per_match"] == 2.0
    assert fin["Avg shot congestion"]["decimal"] is True
