"""The match transform (#130): raw_payload → clean rows, one match per
transaction. Payloads are in StatsBomb's JSON shape (tests/utils/statsbomb_raw).

Match ids 97001-97099 are reserved for this file.
"""

import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from sqlalchemy import text
from sqlmodel import Session, col, select

from app.core.db import engine
from app.core.models.competition import Competition, CompetitionSeason, Season
from app.core.models.competition_stage import CompetitionStage
from app.core.models.data_source import DataSource
from app.core.models.event import Event
from app.core.models.event_relation import EventRelation
from app.core.models.frame360 import Frame360
from app.core.models.lineup import Lineup
from app.core.models.lineup_position import LineupPosition
from app.core.models.manager import Manager
from app.core.models.match import SoccerMatch
from app.core.models.match_formation import MatchFormation, MatchFormationSlot
from app.core.models.player import Player
from app.core.models.referee import Referee
from app.core.models.shot_freeze_frame import ShotFreezeFrame
from app.core.models.stadium import Stadium
from app.core.models.team import Team, TeamAlias
from app.core.queue import procrastinate_app
from app.core.services.job import JobService
from app.transform.canonical import EntityRef
from app.transform.repositories.entity import EntityRepository
from app.transform.services.match import TransformService
from app.transform.statsbomb import StatsBombAdapter
from app.transform.tasks import transform, transform_all
from tests.utils.statsbomb_raw import (
    AWAY,
    HOME,
    event_payload,
    events_payload,
    lineup_player,
    lineups_payload,
    match_payload,
    stint,
    store_and_transform,
    store_raw,
    transform_match,
)

ALICE = (98001, "Alice")
BOB = (98002, "Bob")
KEEPER = (98003, "Keeper")


@pytest.fixture(scope="module", autouse=True)
def open_procrastinate() -> Iterator[None]:
    with procrastinate_app.open():
        yield


def _finish_jobs(db: Session) -> None:
    db.execute(text("UPDATE procrastinate_jobs SET status = 'succeeded'"))
    db.commit()


def _rich_match(match_id: int) -> dict[str, Any]:
    """Payloads exercising every match-owned table."""
    ev = lambda n: f"{match_id}-ev-{n}"  # noqa: E731
    events = events_payload(
        event_payload(
            1,
            event_id=ev(1),
            type_name="Starting XI",
            tactics={
                "formation": 442,
                "lineup": [
                    {
                        "player": {"id": ALICE[0], "name": ALICE[1]},
                        "position": {"id": 23, "name": "Center Forward"},
                        "jersey_number": 9,
                    },
                    {
                        "player": {"id": BOB[0], "name": BOB[1]},
                        "position": {"id": 10, "name": "Center Midfield"},
                        "jersey_number": 8,
                    },
                ],
            },
        ),
        event_payload(
            2,
            event_id=ev(2),
            player=BOB,
            minute=10,
            related_events=[ev(3)],
            **{
                "pass": {
                    "recipient": {"id": ALICE[0], "name": ALICE[1]},
                    "end_location": [100.0, 30.0],
                    "length": 20.5,
                    "height": {"id": 1, "name": "Ground Pass"},
                    "assisted_shot_id": ev(4),
                    "shot_assist": True,
                }
            },
        ),
        event_payload(
            3,
            event_id=ev(3),
            type_name="Ball Receipt*",
            player=ALICE,
            minute=10,
            second=2,
            related_events=[ev(2), "not-in-this-match"],
        ),
        event_payload(
            4,
            event_id=ev(4),
            type_name="Shot",
            player=ALICE,
            minute=10,
            second=5,
            shot={
                "statsbomb_xg": 0.25,
                "end_location": [120.0, 38.0, 1.0],
                "key_pass_id": ev(2),
                "outcome": {"id": 97, "name": "Goal"},
                "freeze_frame": [
                    {
                        "player": {"id": KEEPER[0], "name": KEEPER[1]},
                        "position": {"id": 1, "name": "Goalkeeper"},
                        "location": [119.0, 40.0],
                        "teammate": False,
                    },
                    {
                        "player": {"id": BOB[0], "name": BOB[1]},
                        "position": {"id": 10, "name": "Center Midfield"},
                        "location": [100.0, 35.0],
                        "teammate": True,
                    },
                ],
            },
        ),
        event_payload(5, event_id=ev(5), type_name="Half End", minute=93, second=10),
    )
    lineups = lineups_payload(
        (
            HOME,
            [
                lineup_player(*ALICE, nickname="Ali", jersey_number=9),
                lineup_player(
                    *BOB,
                    jersey_number=8,
                    positions=[
                        stint((10, "Center Midfield"), "00:00", "60:00"),
                        stint(
                            (16, "Left Midfield"),
                            "60:00",
                            None,
                            start_reason="Tactical Shift",
                        ),
                    ],
                ),
            ],
        ),
        (AWAY, [lineup_player(*KEEPER, positions=[stint((1, "Goalkeeper"))])]),
    )
    frames = [
        {
            "event_uuid": ev(2),
            "match_id": match_id,
            "visible_area": [0, 0, 120, 80],
            "freeze_frame": [{"teammate": True, "actor": True, "location": [60, 40]}],
        },
        # A frame whose event isn't in the events file.
        {"event_uuid": "unknown-event", "visible_area": [], "freeze_frame": []},
    ]
    return {
        "matches": match_payload(
            match_id,
            match_status_360="available",
            referee={"id": 9101, "name": "A. Referee"},
            stadium={"id": 9102, "name": "Test Arena"},
        ),
        "events": events,
        "lineups": lineups,
        "frames": frames,
    }


_MATCH_ROW_QUERIES = {
    "soccer_match": "SELECT * FROM soccer_match WHERE id = :m",
    "event": "SELECT * FROM event WHERE match_id = :m",
    "event_relation": "SELECT r.* FROM event_relation r"
    " JOIN event e ON e.id = r.event_id WHERE e.match_id = :m",
    "match_formation": "SELECT * FROM match_formation WHERE match_id = :m",
    "match_formation_slot": "SELECT s.* FROM match_formation_slot s"
    " JOIN match_formation f ON f.id = s.match_formation_id WHERE f.match_id = :m",
    "shot_freeze_frame": "SELECT s.* FROM shot_freeze_frame s"
    " JOIN event e ON e.id = s.event_id WHERE e.match_id = :m",
    "frame360": "SELECT * FROM frame360 WHERE match_id = :m",
    "lineup": "SELECT * FROM lineup WHERE match_id = :m",
    "lineup_position": "SELECT p.* FROM lineup_position p"
    " JOIN lineup l ON l.id = p.lineup_id WHERE l.match_id = :m",
}


def _match_rows(db: Session, match_id: uuid.UUID) -> dict[str, list[tuple[str, ...]]]:
    """Every row the transform owns for a match, ids included."""
    return {
        table: sorted(
            tuple(map(str, row)) for row in db.execute(text(sql), {"m": match_id})
        )
        for table, sql in _MATCH_ROW_QUERIES.items()
    }


def _match(db: Session, match_id: int) -> SoccerMatch:
    return db.exec(
        select(SoccerMatch).where(SoccerMatch.statsbomb_id == match_id)
    ).one()


def _player(db: Session, external_id: int) -> Player:
    return db.exec(select(Player).where(Player.external_id == str(external_id))).one()


# ── The match and its shared entities ─────────────────────────────────────


def test_transform_builds_the_match_from_its_raw_rows(db: Session) -> None:
    match_id = store_and_transform(db, 97001, **_rich_match(97001))
    match = db.get(SoccerMatch, match_id)
    assert match is not None
    assert (match.external_id, match.statsbomb_id) == ("97001", 97001)
    assert (match.home_score, match.away_score, match.match_week) == (2, 1, 1)
    assert match.competition_stage_name == "Regular Season"
    assert match.home_team_country_name == "Testland"

    home = db.get(Team, match.home_team_id)
    assert home is not None and (home.external_id, home.name) == ("147", "Team A")
    assert db.get(Referee, match.referee_id).name == "A. Referee"
    assert db.get(Stadium, match.stadium_id).name == "Test Arena"
    stage = db.get(CompetitionStage, match.competition_stage_id)
    assert stage is not None and stage.name == "Regular Season"
    assert match.home_manager_id is None  # no managers in the payload

    # Without a competitions row, the competition season comes from the match.
    edition = db.get(CompetitionSeason, match.competition_season_id)
    assert edition is not None
    competition = db.get(Competition, edition.competition_id)
    assert competition is not None and competition.name == "Test League"


def test_managers_resolve_to_entities_and_names_are_kept(db: Session) -> None:
    payload = match_payload(97002)
    payload["home_team"]["managers"] = [
        {"id": 9201, "name": "Home Manager"},
        {"id": 9202, "name": "Assistant"},
    ]
    payload["away_team"]["managers"] = [{"id": 9203, "name": "Away Manager"}]
    match = db.get(SoccerMatch, store_and_transform(db, 97002, matches=payload))
    assert match is not None
    assert match.home_manager_name == "Home Manager, Assistant"
    assert db.get(Manager, match.home_manager_id).name == "Home Manager"
    assert db.get(Manager, match.away_manager_id).name == "Away Manager"


def test_competitions_row_supplies_the_catalog_fields(db: Session) -> None:
    store_raw(
        db,
        "9903:9903",
        competitions={
            "competition_id": 9903,
            "season_id": 9903,
            "competition_name": "Catalog Cup",
            "country_name": "Catalogland",
            "competition_gender": "female",
            "season_name": "2099/2100",
            "match_updated": "2099-01-01T00:00:00",
        },
    )
    match_id = store_and_transform(
        db, 97003, matches=match_payload(97003, competition_id=9903, season_id=9903)
    )
    match = db.get(SoccerMatch, match_id)
    assert match is not None
    edition = db.get(CompetitionSeason, match.competition_season_id)
    assert edition is not None and edition.match_updated == "2099-01-01T00:00:00"
    competition = db.get(Competition, edition.competition_id)
    assert competition is not None
    assert (competition.name, competition.gender) == ("Catalog Cup", "female")
    assert db.get(Season, edition.season_id).name == "2099/2100"

    # A changed competitions row updates them through transform(competition_season).
    store_raw(
        db,
        "9903:9903",
        competitions={
            "competition_id": 9903,
            "season_id": 9903,
            "competition_name": "Renamed Cup",
            "season_name": "2099/2100",
            "match_updated": "2099-02-01T00:00:00",
        },
    )
    assert transform("statsbomb", "competition_season", "9903:9903") == str(edition.id)
    db.refresh(edition)
    db.refresh(competition)
    assert edition.match_updated == "2099-02-01T00:00:00"
    assert competition.name == "Renamed Cup"
    # The new payload has no country or gender: the known ones stay.
    assert (competition.country_name, competition.gender) == ("Catalogland", "female")


def test_transform_competition_season_creates_nothing(db: Session) -> None:
    store_raw(
        db,
        "9904:9904",
        competitions={"competition_id": 9904, "season_id": 9904, "season_name": "x"},
    )
    assert transform("statsbomb", "competition_season", "9904:9904") is None
    assert not db.exec(
        select(Competition).where(Competition.external_id == "9904")
    ).first()


def test_a_match_without_a_matches_row_is_skipped(db: Session) -> None:
    assert TransformService(db, StatsBombAdapter()).transform_match("97004") is None
    db.rollback()


def test_a_missing_attribute_never_erases_a_known_one(db: Session) -> None:
    def lineups(nickname: str | None) -> dict[str, Any]:
        player = lineup_player(98011, "Samantha Kerr", nickname=nickname)
        return {"lineups": lineups_payload((HOME, [player]))}

    # Fetched first, but transformed last: it still fills the gap.
    store_raw(db, "97053", matches=match_payload(97053), **lineups("Sam Kerr"))
    store_and_transform(db, 97054, matches=match_payload(97054), **lineups(None))
    assert _player(db, 98011).nickname is None
    transform_match(db, 97053)
    db.expire_all()
    assert _player(db, 98011).nickname == "Sam Kerr"

    # A newer payload without a nickname leaves it alone.
    store_and_transform(db, 97055, matches=match_payload(97055), **lineups(None))
    db.expire_all()
    assert _player(db, 98011).nickname == "Sam Kerr"


def test_shared_attributes_come_from_the_most_recently_fetched_payload(
    db: Session,
) -> None:
    player = (98010, "Carla")
    store_and_transform(
        db,
        97005,
        matches=match_payload(97005),
        lineups=lineups_payload((HOME, [lineup_player(*player, nickname="C")])),
    )
    # A later fetch of another match renames her...
    store_and_transform(
        db,
        97006,
        matches=match_payload(97006),
        lineups=lineups_payload((HOME, [lineup_player(*player, nickname="Carlita")])),
    )
    assert _player(db, player[0]).nickname == "Carlita"
    # ...and reprocessing the older payload doesn't undo it.
    transform_match(db, 97005)
    db.expire_all()
    assert _player(db, player[0]).nickname == "Carlita"
    # An event mention never renames a player.
    store_and_transform(
        db,
        97007,
        matches=match_payload(97007),
        events=events_payload(event_payload(1, player=(player[0], "C. Spelled"))),
    )
    db.expire_all()
    assert _player(db, player[0]).name == "Carla"


def test_team_names_are_recorded_as_aliases(db: Session) -> None:
    events = events_payload(event_payload(1, team=(HOME[0], "Team A (events)")))
    match_id = store_and_transform(
        db, 97008, matches=match_payload(97008), events=events
    )
    match = db.get(SoccerMatch, match_id)
    assert match is not None
    aliases = db.exec(
        select(TeamAlias.name).where(TeamAlias.team_id == match.home_team_id)
    ).all()
    assert {"Team A", "Team A (events)"} <= set(aliases)
    home = db.get(Team, match.home_team_id)
    assert home is not None and home.name == "Team A"  # the match payload's


# ── Events ────────────────────────────────────────────────────────────────


def test_events_are_parsed_from_the_nested_payload(db: Session) -> None:
    store_and_transform(db, 97010, **_rich_match(97010))
    by_id = {
        e.statsbomb_id: e
        for e in db.exec(
            select(Event).where(Event.match_id == _match(db, 97010).id)
        ).all()
    }
    assert len(by_id) == 5
    passed, receipt, shot = (by_id[f"97010-ev-{n}"] for n in (2, 3, 4))
    assert passed.type_name == "Pass"
    assert (passed.end_location_x, passed.end_location_y) == (100.0, 30.0)
    assert passed.end_location_z is None
    assert (passed.pass_length, passed.pass_height) == (20.5, "Ground Pass")
    assert passed.pass_shot_assist is True
    assert db.get(Player, passed.pass_recipient_id).name == "Alice"
    assert db.get(Player, passed.player_id).name == "Bob"
    assert receipt.type_name == "Ball Receipt*"
    assert receipt.end_location_x is None and receipt.pass_recipient_id is None
    assert (shot.end_location_x, shot.end_location_y, shot.end_location_z) == (
        120.0,
        38.0,
        1.0,
    )
    assert (shot.shot_statsbomb_xg, shot.shot_outcome) == (0.25, "Goal")
    # Assist links point at events of the same match.
    assert shot.key_pass_event_id == passed.id
    assert passed.assisted_shot_event_id == shot.id


def test_event_graph_is_derived_within_the_match(db: Session) -> None:
    match_id = store_and_transform(db, 97011, **_rich_match(97011))
    events = {
        e.statsbomb_id: e.id
        for e in db.exec(select(Event).where(Event.match_id == match_id)).all()
    }
    edges = {
        (r.event_id, r.related_event_id)
        for r in db.exec(
            select(EventRelation).where(
                col(EventRelation.event_id).in_(events.values())
            )
        ).all()
    }
    # Both directions, as the source lists them; the unknown id is dropped.
    assert edges == {
        (events["97011-ev-2"], events["97011-ev-3"]),
        (events["97011-ev-3"], events["97011-ev-2"]),
    }

    [formation] = db.exec(
        select(MatchFormation).where(MatchFormation.match_id == match_id)
    ).all()
    assert formation.formation == "442"
    assert formation.event_id == events["97011-ev-1"]
    slots = db.exec(
        select(MatchFormationSlot).where(
            MatchFormationSlot.match_formation_id == formation.id
        )
    ).all()
    assert sorted(s.jersey_number for s in slots) == [8, 9]
    assert all(s.player_id and s.position_id for s in slots)

    frames = db.exec(
        select(ShotFreezeFrame).where(ShotFreezeFrame.event_id == events["97011-ev-4"])
    ).all()
    assert sorted((f.is_keeper, f.is_teammate) for f in frames) == [
        (False, True),
        (True, False),
    ]
    keeper = next(f for f in frames if f.is_keeper)
    assert db.get(Player, keeper.player_id).name == "Keeper"


def test_aerial_and_ball_recovery_flags_are_extracted(db: Session) -> None:
    match_id = store_and_transform(
        db,
        97070,
        matches=match_payload(97070),
        events=events_payload(
            event_payload(
                1,
                event_id="97070-ev-1",
                type_name="Pass",
                player=ALICE,
                **{"pass": {"aerial_won": True}},
            ),
            event_payload(
                2,
                event_id="97070-ev-2",
                type_name="Clearance",
                player=ALICE,
                clearance={"aerial_won": True},
            ),
            event_payload(
                3,
                event_id="97070-ev-3",
                type_name="Shot",
                player=ALICE,
                shot={"aerial_won": True, "statsbomb_xg": 0.1},
            ),
            event_payload(
                4,
                event_id="97070-ev-4",
                type_name="Miscontrol",
                player=ALICE,
                miscontrol={"aerial_won": True},
            ),
            event_payload(
                5,
                event_id="97070-ev-5",
                type_name="Ball Recovery",
                player=BOB,
                ball_recovery={"recovery_failure": True, "offensive": True},
            ),
        ),
    )
    by_id = {
        e.statsbomb_id: e
        for e in db.exec(select(Event).where(Event.match_id == match_id)).all()
    }
    assert by_id["97070-ev-1"].pass_aerial_won is True
    assert by_id["97070-ev-2"].clearance_aerial_won is True
    assert by_id["97070-ev-3"].shot_aerial_won is True
    assert by_id["97070-ev-4"].miscontrol_aerial_won is True
    assert by_id["97070-ev-5"].ball_recovery_recovery_failure is True
    assert by_id["97070-ev-5"].ball_recovery_offensive is True


def test_events_without_tactics_get_no_formation(db: Session) -> None:
    events = events_payload(event_payload(1, type_name="Starting XI"))
    match_id = store_and_transform(
        db, 97012, matches=match_payload(97012), events=events
    )
    assert not db.exec(
        select(MatchFormation).where(MatchFormation.match_id == match_id)
    ).first()


def test_an_event_without_a_team_is_skipped_with_a_warning(
    db: Session, caplog: pytest.LogCaptureFixture
) -> None:
    teamless = event_payload(2, event_id="97013-ev-2")
    del teamless["team"]
    match_id = store_and_transform(
        db,
        97013,
        matches=match_payload(97013),
        events=events_payload(event_payload(1, event_id="97013-ev-1"), teamless),
    )
    stored = db.exec(select(Event.statsbomb_id).where(Event.match_id == match_id))
    assert stored.all() == ["97013-ev-1"]
    assert "Skipping event 97013-ev-2" in caplog.text


# ── Lineups and frames ────────────────────────────────────────────────────


def test_lineups_and_stints(db: Session) -> None:
    match_id = store_and_transform(db, 97020, **_rich_match(97020))
    lineups = {
        lineup.statsbomb_player_id: lineup
        for lineup in db.exec(select(Lineup).where(Lineup.match_id == match_id)).all()
    }
    assert set(lineups) == {ALICE[0], BOB[0], KEEPER[0]}
    assert lineups[ALICE[0]].started is True
    assert lineups[ALICE[0]].jersey_number == 9
    assert db.get(Team, lineups[KEEPER[0]].team_id).external_id == str(AWAY[0])
    alice = _player(db, ALICE[0])
    assert (alice.nickname, alice.nationality) == ("Ali", "France")

    bob_stints = db.exec(
        select(LineupPosition)
        .where(LineupPosition.lineup_id == lineups[BOB[0]].id)
        .order_by(col(LineupPosition.from_seconds))
    ).all()
    assert [(s.from_seconds, s.to_seconds) for s in bob_stints] == [
        (0, 3600),
        # Open-ended: resolves to the match's last event (93:10).
        (3600, 93 * 60 + 10),
    ]


def test_an_open_stint_ends_in_the_period_of_the_last_event(db: Session) -> None:
    """StatsBomb leaves `to` and `to_period` out for a player still on at the
    final whistle: both come from the last event before any shootout. A
    `to_period` in the payload is kept."""
    match_id = store_and_transform(
        db,
        97030,
        matches=match_payload(97030),
        events=events_payload(
            event_payload(1, minute=100, period=3),
            event_payload(2, type_name="Half End", minute=120, period=4),
            event_payload(3, type_name="Shot", minute=125, period=5),
        ),
        lineups=lineups_payload(
            (
                HOME,
                [
                    lineup_player(*ALICE, positions=[stint()]),
                    lineup_player(
                        *BOB,
                        positions=[stint(end="30:00", to_period=1)],
                    ),
                ],
            )
        ),
    )
    stints = dict(
        db.execute(
            text(
                "SELECT l.statsbomb_player_id, (lp.from_period, lp.to_period,"
                " lp.to_seconds)::text FROM lineup_position lp"
                " JOIN lineup l ON l.id = lp.lineup_id WHERE l.match_id = :m"
            ),
            {"m": match_id},
        )
        .tuples()
        .all()
    )
    assert stints == {ALICE[0]: "(1,4,7200)", BOB[0]: "(1,1,1800)"}


def test_stints_wait_for_the_events(db: Session) -> None:
    """Without events the final whistle is unknown, so stints are written by
    the transform that runs once the events arrive."""
    payloads = _rich_match(97021)
    events = payloads.pop("events")
    match_id = store_and_transform(db, 97021, **payloads)
    stints = select(LineupPosition).join(Lineup).where(Lineup.match_id == match_id)
    assert db.exec(stints).all() == []
    assert len(db.exec(select(Lineup).where(Lineup.match_id == match_id)).all()) == 3

    store_and_transform(db, 97021, events=events)
    assert len(db.exec(stints).all()) == 4


def test_frames_link_to_their_events(db: Session) -> None:
    match_id = store_and_transform(db, 97022, **_rich_match(97022))
    frames = {
        f.event_statsbomb_id: f
        for f in db.exec(select(Frame360).where(Frame360.match_id == match_id)).all()
    }
    assert set(frames) == {"97022-ev-2", "unknown-event"}
    event = db.exec(select(Event).where(Event.statsbomb_id == "97022-ev-2")).one()
    assert frames["97022-ev-2"].event_id == event.id
    assert frames["97022-ev-2"].visible_area == [0, 0, 120, 80]
    assert frames["unknown-event"].event_id is None


# ── Kinds without a raw row ───────────────────────────────────────────────


def _forget_raw(db: Session, match_id: int, kind: str) -> None:
    """As if this payload had never been fetched."""
    db.execute(
        text("DELETE FROM raw_payload WHERE kind = :kind AND external_id = :id"),
        {"kind": kind, "id": str(match_id)},
    )
    db.commit()


def test_events_not_fetched_keeps_the_clean_events(db: Session) -> None:
    match_id = store_and_transform(db, 97060, **_rich_match(97060))
    before = _match_rows(db, match_id)
    _forget_raw(db, 97060, "events")
    transform_match(db, 97060)
    # Lineups and frames were replaced: the open-ended stint still ends at the
    # last clean event, and the new frame is linked to its kept event.
    assert _match_rows(db, match_id) == before


def test_lineups_not_fetched_keeps_the_clean_lineups(db: Session) -> None:
    match_id = store_and_transform(db, 97061, **_rich_match(97061))
    before = _match_rows(db, match_id)
    _forget_raw(db, 97061, "lineups")
    transform_match(db, 97061)
    assert _match_rows(db, match_id) == before


def test_frames_not_fetched_keeps_the_clean_frames(db: Session) -> None:
    match_id = store_and_transform(db, 97062, **_rich_match(97062))
    before = _match_rows(db, match_id)
    _forget_raw(db, 97062, "frames")
    # The events are deleted and re-inserted under the frames, which survive
    # and are linked again.
    transform_match(db, 97062)
    assert _match_rows(db, match_id) == before


def test_an_empty_payload_clears_its_rows(db: Session) -> None:
    match_id = store_and_transform(db, 97063, **_rich_match(97063))
    store_and_transform(db, 97063, events={}, lineups={}, frames=[])
    left = {table for table, rows in _match_rows(db, match_id).items() if rows}
    assert left == {"soccer_match"}


# ── Acceptance criteria ───────────────────────────────────────────────────


def test_transforming_twice_gives_identical_rows_including_ids(db: Session) -> None:
    match_id = store_and_transform(db, 97030, **_rich_match(97030))
    before = _match_rows(db, match_id)
    assert all(before.values()), "the fixture should fill every table"
    assert transform_match(db, 97030) == match_id
    assert _match_rows(db, match_id) == before


def test_ids_come_from_provider_ids_not_from_the_database(db: Session) -> None:
    """A rebuild into an empty database gives the same ids, so the ids can't
    depend on rows that already existed."""
    match_id = store_and_transform(db, 97031, **_rich_match(97031))
    before = _match_rows(db, match_id)
    db.execute(text("DELETE FROM soccer_match WHERE id = :m"), {"m": match_id})
    db.commit()
    assert transform_match(db, 97031) == match_id
    assert _match_rows(db, match_id) == before


def test_a_corrected_payload_changes_only_that_match(db: Session) -> None:
    first = store_and_transform(db, 97032, **_rich_match(97032))
    second = store_and_transform(db, 97033, **_rich_match(97033))
    first_before, second_before = _match_rows(db, first), _match_rows(db, second)

    corrected = _rich_match(97032)
    del corrected["events"]["97032-ev-3"]  # StatsBomb removed an event
    corrected["events"]["97032-ev-2"]["minute"] = 11
    store_and_transform(db, 97032, events=corrected["events"])

    first_after = _match_rows(db, first)
    assert len(first_after["event"]) == len(first_before["event"]) - 1
    assert first_after["event_relation"] == []  # the receipt was half of each edge
    pass_row = db.exec(select(Event).where(Event.statsbomb_id == "97032-ev-2")).one()
    assert pass_row.minute == 11
    assert _match_rows(db, second) == second_before


def test_the_stats_job_commits_with_the_rows(db: Session) -> None:
    _finish_jobs(db)
    store_raw(db, "97034", matches=match_payload(97034))
    service = TransformService(db, StatsBombAdapter())
    service.transform_match("97034")
    db.rollback()
    assert not db.exec(
        select(SoccerMatch).where(SoccerMatch.external_id == "97034")
    ).first()
    assert _todo(db, "stats") == []

    match_id = transform_match(db, 97034)
    assert _todo(db, "stats") == [f"stats:match:{match_id}"]


def _todo(db: Session, task_name: str) -> list[str]:
    return list(
        db.execute(
            text(
                "SELECT queueing_lock FROM procrastinate_jobs"
                " WHERE task_name = :task AND status = 'todo' ORDER BY id"
            ),
            {"task": task_name},
        ).scalars()
    )


def _fetch_job(db: Session, worker_id: int) -> int | None:
    """What a worker would claim next (procrastinate's own fetch)."""
    job_id = db.execute(
        text("SELECT id FROM procrastinate_fetch_job_v2(NULL, :worker)"),
        {"worker": worker_id},
    ).scalar()
    db.commit()
    return job_id


def test_two_transforms_of_a_match_run_one_after_the_other(db: Session) -> None:
    store_raw(db, "97040", **_rich_match(97040))
    _finish_jobs(db)
    worker_id = db.execute(
        text("INSERT INTO procrastinate_workers DEFAULT VALUES RETURNING id")
    ).scalar_one()
    db.commit()
    jobs = JobService(db)
    first = jobs.enqueue_transform("statsbomb", "match", "97040")
    db.commit()
    assert _fetch_job(db, worker_id) == first.id  # running now

    # Enqueued while the first runs: it waits for the first to finish.
    second = jobs.enqueue_transform("statsbomb", "match", "97040")
    db.commit()
    assert second.id != first.id
    assert _fetch_job(db, worker_id) is None
    match_id = transform_match(db, 97040)
    rows = _match_rows(db, match_id)

    db.execute(
        text("UPDATE procrastinate_jobs SET status = 'succeeded' WHERE id = :id"),
        {"id": first.id},
    )
    db.commit()
    assert _fetch_job(db, worker_id) == second.id
    transform_match(db, 97040)
    assert _match_rows(db, match_id) == rows
    _finish_jobs(db)


def _transform_holding_the_transaction(
    match_id: int, transformed: threading.Event, hold: float, finished: list[float]
) -> None:
    """Transform in its own session and keep the transaction (and its locks)
    open for `hold` seconds before committing."""
    with Session(engine) as session:
        TransformService(session, StatsBombAdapter()).transform_match(str(match_id))
        transformed.set()
        time.sleep(hold)
        session.commit()
        finished.append(time.monotonic())


def _transform_after(
    match_id: int, transformed: threading.Event, finished: list[float]
) -> None:
    transformed.wait(timeout=10)
    with Session(engine) as session:
        TransformService(session, StatsBombAdapter()).transform_match(str(match_id))
        session.commit()
        finished.append(time.monotonic())


def _run_concurrently(first_match: int, second_match: int) -> tuple[float, float]:
    """The second transform starts while the first's transaction is open."""
    transformed = threading.Event()
    first_done: list[float] = []
    second_done: list[float] = []
    threads = [
        threading.Thread(
            target=_transform_holding_the_transaction,
            args=(first_match, transformed, 0.5, first_done),
        ),
        threading.Thread(
            target=_transform_after, args=(second_match, transformed, second_done)
        ),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert first_done and second_done, "a transform failed (see the thread's traceback)"
    return first_done[0], second_done[0]


def test_concurrent_transforms_of_one_match_are_serialized(db: Session) -> None:
    """The advisory lock: even if two jobs for one match ran at once (a
    reclaimed job whose worker is still alive), the second waits."""
    store_raw(db, "97041", **_rich_match(97041))
    first_done, second_done = _run_concurrently(97041, 97041)
    assert second_done >= first_done
    match_id = _match(db, 97041).id
    rows = _match_rows(db, match_id)
    assert transform_match(db, 97041) == match_id
    assert _match_rows(db, match_id) == rows


def test_simultaneous_creation_of_a_shared_entity_creates_one_row(
    db: Session,
) -> None:
    """All sessions build the same uuid5 id, so an insert can hit the primary
    key before (source_id, external_id). That takes inserts within microseconds
    of each other: a barrier lines them up, over many rounds."""
    source_id = db.exec(select(DataSource.id)).one()
    sessions, rounds = 8, 150
    barrier = threading.Barrier(sessions)

    def create(_: int) -> list[uuid.UUID]:
        ids = []
        with engine.connect() as connection, Session(connection) as session:
            entities = EntityRepository(session, source_id, "statsbomb")
            for n in range(rounds):
                ref = EntityRef(f"race-{n}", "Racer")
                session.connection()
                barrier.wait(timeout=10)
                try:
                    ids.append(entities.resolve(Referee, [(ref, None)])[f"race-{n}"])
                except Exception:
                    barrier.abort()  # fail now, not after every timeout
                    raise
                session.commit()
        return ids

    with ThreadPoolExecutor(sessions) as pool:
        futures = [pool.submit(create, n) for n in range(sessions)]
    errors = [e for f in futures if (e := f.exception())]
    assert [e for e in errors if not isinstance(e, threading.BrokenBarrierError)] == []
    results = [f.result() for f in futures]
    assert all(ids == results[0] for ids in results)


def test_concurrent_transforms_sharing_a_new_player_create_one_player(
    db: Session,
) -> None:
    new_player = (98099, "Brand New")
    for match_id in (97042, 97043):
        store_raw(
            db,
            str(match_id),
            matches=match_payload(match_id),
            lineups=lineups_payload((HOME, [lineup_player(*new_player)])),
        )
    _run_concurrently(97042, 97043)

    players = db.exec(
        select(Player).where(Player.external_id == str(new_player[0]))
    ).all()
    assert len(players) == 1
    lineups = db.exec(
        select(Lineup.player_id).where(Lineup.statsbomb_player_id == new_player[0])
    ).all()
    assert lineups == [players[0].id, players[0].id]


# ── Tasks ─────────────────────────────────────────────────────────────────


def test_transform_task_rebuilds_a_match(db: Session) -> None:
    store_raw(db, "97050", **_rich_match(97050))
    match_id = transform("statsbomb", "match", "97050")
    assert match_id == str(_match(db, 97050).id)
    with pytest.raises(ValueError, match="Unknown transform entity"):
        transform("statsbomb", "player", "1")


def test_transform_all_enqueues_every_raw_match_and_competition_season(
    db: Session,
) -> None:
    _finish_jobs(db)
    store_raw(db, "97051", matches=match_payload(97051))
    counts = transform_all()
    raw_counts = dict(
        db.execute(
            text(
                "SELECT kind, count(*) FROM raw_payload"
                " WHERE kind IN ('matches', 'competitions') GROUP BY kind"
            )
        )
        .tuples()
        .all()
    )
    assert counts == {
        "competition_season": raw_counts.get("competitions", 0),
        "match": raw_counts["matches"],
    }
    assert "transform:match:statsbomb:97051" in _todo(db, "transform")
    _finish_jobs(db)


def test_normalize_flipped_360_frame_preserves_teammates(db: Session) -> None:
    events = events_payload(
        event_payload(
            277,
            event_id="97060-ev-carry",
            type_name="Carry",
            team=AWAY,
            possession=8,
            location=[93.6, 76.4],
            carry={"end_location": [97.1, 77.7]},
        ),
        event_payload(
            278,
            event_id="97060-ev-dribble",
            type_name="Dribble",
            team=AWAY,
            possession=8,
            location=[97.1, 77.7],
        ),
    )
    frames = [
        {
            "event_uuid": "97060-ev-carry",
            "visible_area": [68.6, 80.0, 64.0, 27.4, 85.1, 21.5, 113.0, 80.0],
            "freeze_frame": [
                {
                    "actor": True,
                    "keeper": False,
                    "location": [93.6, 76.4],
                    "teammate": True,
                },
                {
                    "actor": False,
                    "keeper": False,
                    "location": [95.0, 74.0],
                    "teammate": False,
                },
            ],
        },
        {
            "event_uuid": "97060-ev-dribble",
            "visible_area": [30.7, 55.7, 0.1, 0.0, 43.4, 0.0, 51.9, 48.5],
            "freeze_frame": [
                {
                    "actor": True,
                    "keeper": False,
                    "location": [23.4, 0.8],
                    "teammate": True,
                },
                {
                    "actor": False,
                    "keeper": False,
                    "location": [24.2, 4.1],
                    "teammate": False,
                },
            ],
        },
    ]

    store_and_transform(
        db, "97060", matches=match_payload(97060), events=events, frames=frames
    )
    stored = {
        row.event_statsbomb_id: row
        for row in db.exec(
            select(Frame360).where(Frame360.match_id == _match(db, 97060).id)
        ).all()
    }
    carry_frame = stored["97060-ev-carry"]
    dribble_frame = stored["97060-ev-dribble"]

    assert carry_frame.freeze_frame[0]["location"] == [93.6, 76.4]
    actor = next(p for p in dribble_frame.freeze_frame if p["actor"])
    defender = next(p for p in dribble_frame.freeze_frame if not p["actor"])
    assert actor["location"][0] == pytest.approx(96.6)
    assert actor["location"][1] == pytest.approx(79.2)
    assert actor["teammate"] is True
    assert defender["location"][0] == pytest.approx(95.8)
    assert defender["location"][1] == pytest.approx(75.9)
    assert defender["teammate"] is False
    assert dribble_frame.visible_area[0] == pytest.approx(89.3)
    assert dribble_frame.visible_area[1] == pytest.approx(24.3)


def test_normalize_near_center_360_frame_uses_previous_centroid(db: Session) -> None:
    events = events_payload(
        event_payload(
            10,
            event_id="97061-ev-prev",
            type_name="Pass",
            team=HOME,
            possession=3,
            location=[55.0, 40.0],
        ),
        event_payload(
            11,
            event_id="97061-ev-center",
            type_name="Duel",
            team=AWAY,
            possession=3,
            location=[60.0, 40.0],
        ),
    )
    frames = [
        {
            "event_uuid": "97061-ev-prev",
            "visible_area": [10.0, 10.0, 60.0, 10.0, 60.0, 70.0, 10.0, 70.0],
            "freeze_frame": [
                {
                    "actor": True,
                    "keeper": False,
                    "location": [55.0, 40.0],
                    "teammate": True,
                }
            ],
        },
        {
            "event_uuid": "97061-ev-center",
            "visible_area": [10.0, 10.0, 60.0, 10.0, 60.0, 70.0, 10.0, 70.0],
            "freeze_frame": [
                {
                    "actor": True,
                    "keeper": False,
                    "location": [60.0, 40.0],
                    "teammate": True,
                }
            ],
        },
    ]

    store_and_transform(
        db, "97061", matches=match_payload(97061), events=events, frames=frames
    )
    stored = db.exec(
        select(Frame360).where(Frame360.event_statsbomb_id == "97061-ev-center")
    ).one()
    xs = stored.visible_area[0::2]
    assert all(x >= 60.0 for x in xs)


def test_ball_location_normalized_for_off_ball_events(db: Session) -> None:
    events = events_payload(
        event_payload(
            1,
            event_id="97062-solo-press",
            type_name="Pressure",
            team=HOME,
            possession=1,
            location=[24.8, 4.2],
        ),
        event_payload(
            2,
            event_id="97062-pass",
            type_name="Pass",
            team=AWAY,
            possession=2,
            location=[72.7, 80.0],
            **{"pass": {"end_location": [93.6, 76.4]}},
        ),
        event_payload(
            3,
            event_id="97062-press",
            type_name="Pressure",
            team=HOME,
            possession=2,
            location=[10.0, 10.0],
        ),
        event_payload(
            4,
            event_id="97062-dribbled-past",
            type_name="Dribbled Past",
            team=HOME,
            possession=2,
            location=[12.0, 12.0],
        ),
        event_payload(
            5,
            event_id="97062-offside",
            type_name="Offside",
            team=AWAY,
            possession=2,
            location=[110.0, 20.0],
        ),
        event_payload(
            6,
            event_id="97062-shield",
            type_name="Shield",
            team=AWAY,
            possession=2,
            location=[118.0, 79.0],
        ),
        event_payload(
            7,
            event_id="97062-foul",
            type_name="Foul Committed",
            team=HOME,
            possession=2,
            location=[20.0, 30.0],
        ),
        event_payload(
            8,
            event_id="97062-shot",
            type_name="Shot",
            team=AWAY,
            possession=2,
            location=[105.0, 40.0],
            shot={"end_location": [120.0, 41.0]},
        ),
        event_payload(
            9,
            event_id="97062-gk-faced",
            type_name="Goal Keeper",
            team=HOME,
            possession=2,
            location=[6.0, 40.0],
            goalkeeper={"type": {"id": 30, "name": "Shot Faced"}},
        ),
        event_payload(
            10,
            event_id="97062-gk-conceded",
            type_name="Goal Keeper",
            team=HOME,
            possession=2,
            location=[5.0, 38.0],
            goalkeeper={"type": {"id": 26, "name": "Goal Conceded"}},
        ),
        event_payload(
            11,
            event_id="97062-gk-saved",
            type_name="Goal Keeper",
            team=HOME,
            possession=2,
            location=[4.0, 37.0],
            goalkeeper={"type": {"id": 31, "name": "Shot Saved"}},
        ),
    )

    store_and_transform(db, "97062", matches=match_payload(97062), events=events)
    rows = {
        e.statsbomb_id: e
        for e in db.exec(
            select(Event).where(Event.match_id == _match(db, 97062).id)
        ).all()
    }

    solo = rows["97062-solo-press"]
    assert (solo.ball_location_x, solo.ball_location_y) == (24.8, 4.2)

    for sid in ("97062-press", "97062-dribbled-past", "97062-foul"):
        ev = rows[sid]
        assert ev.ball_location_x == pytest.approx(26.4)
        assert ev.ball_location_y == pytest.approx(3.6)
        assert ev.location_x != ev.ball_location_x

    for sid in ("97062-offside", "97062-shield"):
        ev = rows[sid]
        assert ev.ball_location_x == pytest.approx(93.6)
        assert ev.ball_location_y == pytest.approx(76.4)

    for sid in ("97062-gk-faced", "97062-gk-conceded"):
        ev = rows[sid]
        assert ev.ball_location_x == pytest.approx(0.0)
        assert ev.ball_location_y == pytest.approx(39.0)

    saved = rows["97062-gk-saved"]
    assert (saved.ball_location_x, saved.ball_location_y) == (4.0, 37.0)
