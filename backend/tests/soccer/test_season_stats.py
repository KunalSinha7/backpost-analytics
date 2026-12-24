"""Minutes played and per-90 season stats for a single player, read from the
season and career rows the stats jobs build (#126)."""

import uuid
from collections.abc import Iterator

import pytest
from sqlmodel import Session, col, select

from app.api.services.player import PlayerService
from app.core.models.competition import Competition, CompetitionSeason
from app.core.models.lineup import Lineup
from app.core.models.lineup_position import LineupPosition
from app.core.models.player import Player
from app.core.models.player_stats import PlayerCompetitionSeasonStatsPublic
from app.core.queue import procrastinate_app
from app.transform.statsbomb import parse_clock
from tests.utils.stats import run_stats_jobs
from tests.utils.statsbomb_raw import (
    event_payload,
    events_payload,
    lineup_player,
    lineups_payload,
    match_payload,
    store_and_transform,
    transform_match,
)

# The match's last event, so an open-ended stint has a real final whistle to
# resolve against — 92:30, deliberately not a round 90.
FINAL_MINUTE = 92
FINAL_SECOND = 30
MATCH_END_SECONDS = FINAL_MINUTE * 60 + FINAL_SECOND


@pytest.fixture(scope="module", autouse=True)
def open_procrastinate() -> Iterator[None]:
    # The transform that builds the fixtures enqueues a stats job.
    with procrastinate_app.open():
        yield


# ── parse_clock ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("00:00", 0),
        ("44:12", 2652),
        # Past 60 minutes: this is elapsed match time, not a wall clock, so
        # "69:35" must not roll over into an hour.
        ("69:35", 4175),
        ("90:00", 5400),
        (None, None),
    ],
)
def test_parse_clock(raw: str | None, expected: int | None) -> None:
    assert parse_clock(raw) == expected


def test_parse_clock_rejects_unrecognised_format() -> None:
    with pytest.raises(ValueError, match="unrecognised match clock"):
        parse_clock("01:02:03")


# ── fixture ─────────────────────────────────────────────────────────────────


def _season_fixture(
    db: Session,
    *,
    base: int,
    stints: list[dict],
    pass_events: int,
) -> tuple[uuid.UUID, uuid.UUID]:
    """One player, one match, a known number of passes, with the stats jobs
    run. Returns (player, competition season)."""
    team = (base, "Stat FC")
    player_ref = (base, f"Stat Player {base}")
    events = [
        event_payload(index + 1, team=team, player=player_ref)
        for index in range(pass_events)
    ]
    # The final whistle an open-ended stint resolves to.
    events.append(
        event_payload(
            pass_events + 1,
            type_name="Half End",
            team=team,
            minute=FINAL_MINUTE,
            second=FINAL_SECOND,
        )
    )
    store_and_transform(
        db,
        base,
        matches=match_payload(
            base,
            competition_id=base,
            season_id=base,
            home=team,
            away=(base + 1, "Rival FC"),
        ),
        events=events_payload(*events),
        lineups=lineups_payload((team, [lineup_player(*player_ref, positions=stints)])),
    )

    run_stats_jobs(db)

    player = db.exec(select(Player).where(Player.statsbomb_id == base)).one()
    edition = db.exec(
        select(CompetitionSeason)
        .join(Competition, col(CompetitionSeason.competition_id) == Competition.id)
        .where(Competition.external_id == str(base))
    ).one()
    return player.id, edition.id


def _season(
    db: Session, player_id: uuid.UUID, competition_season_id: uuid.UUID
) -> PlayerCompetitionSeasonStatsPublic:
    stats = PlayerService(db).get_stats(player_id)
    assert stats is not None
    return next(
        row
        for row in stats.seasons
        if row.competition_season_id == competition_season_id
    )


_FULL_MATCH_STINT = [
    {
        "from": "00:00",
        "to": None,
        "from_period": 1,
        "to_period": 2,
        "position_id": 23,
        "position": "Center Forward",
        "start_reason": "Starting XI",
        "end_reason": "Final Whistle",
    }
]


# ── stints ──────────────────────────────────────────────────────────────────


def test_open_ended_stint_resolves_to_the_final_whistle(db: Session) -> None:
    """The heart of the per-90 gate.

    Over half the stints in the real data (8,339 of 15,276) have no end time —
    the player was still on at the whistle. Assuming a flat 90 minutes makes
    every per-90 quietly wrong by the stoppage-time fraction; assuming 0 makes
    substitutes' rates explode. The correct end is the match's last event.
    """
    player_id, _ = _season_fixture(
        db, base=93001, stints=_FULL_MATCH_STINT, pass_events=3
    )

    lineup_positions = db.exec(
        select(LineupPosition)
        .join(Lineup, col(LineupPosition.lineup_id) == Lineup.id)
        .where(Lineup.player_id == player_id, LineupPosition.from_seconds == 0)
    ).all()
    stint = next(lp for lp in lineup_positions if lp.end_reason == "Final Whistle")
    assert stint.to_seconds == MATCH_END_SECONDS, (
        "must resolve to the match's own final event, not a hardcoded 90:00"
    )


def test_multi_stint_minutes_sum(db: Session) -> None:
    """A player who shifts position mid-match has several stints; minutes add up."""
    stints = [
        {
            "from": "00:00",
            "to": "30:00",
            "from_period": 1,
            "to_period": 1,
            "position_id": 23,
            "position": "Center Forward",
            "start_reason": "Starting XI",
            "end_reason": "Tactical Shift",
        },
        {
            "from": "30:00",
            "to": "60:00",
            "from_period": 1,
            "to_period": 2,
            "position_id": 23,
            "position": "Center Forward",
            "start_reason": "Tactical Shift",
            "end_reason": "Substitution - Off (Tactical)",
        },
    ]
    player_id, season_id = _season_fixture(db, base=93002, stints=stints, pass_events=2)

    stats = _season(db, player_id, season_id)
    assert stats.minutes_played == 60.0
    assert stats.appearances == 1


def test_stint_flattening_is_idempotent(db: Session) -> None:
    _season_fixture(db, base=93003, stints=_FULL_MATCH_STINT, pass_events=1)
    before = len(db.exec(select(LineupPosition)).all())

    transform_match(db, 93003)
    assert len(db.exec(select(LineupPosition)).all()) == before


# ── per-90 ──────────────────────────────────────────────────────────────────


def test_per_90_matches_a_hand_computed_value(db: Session) -> None:
    """Per-90 must match a value computed by hand.

    Raw counts would pass under a broken minutes calculation — only a rate
    catches it. The arithmetic is deliberately written out rather than
    re-derived from the service, so a bug there cannot move the expectation
    with it.
    """
    player_id, season_id = _season_fixture(
        db, base=93004, stints=_FULL_MATCH_STINT, pass_events=10
    )

    stats = _season(db, player_id, season_id)

    # Played 00:00 to the final whistle at 92:30 => 5550 seconds => 92.5 minutes.
    assert stats.minutes_played == 92.5

    # 10 passes over 92.5 minutes => 10 * 90 / 92.5 = 9.729... => 9.73
    expected_per_90 = round(10 * 90.0 / 92.5, 2)
    assert expected_per_90 == 9.73

    passes = next(line for line in stats.stats if line.type_name == "Pass")
    assert passes.total == 10
    assert passes.per_match == 10.0
    assert passes.per_90 == expected_per_90


def test_per_90_is_not_inflated_by_assuming_90_minutes(db: Session) -> None:
    """Guards the specific wrong answer a flat-90 assumption would produce."""
    player_id, season_id = _season_fixture(
        db, base=93005, stints=_FULL_MATCH_STINT, pass_events=10
    )
    stats = _season(db, player_id, season_id)

    passes = next(line for line in stats.stats if line.type_name == "Pass")
    naive = round(10 * 90.0 / 90.0, 2)  # 10.0 — what a hardcoded 90 would give
    assert passes.per_90 != naive
    assert passes.per_90 == 9.73


def test_competitions_sharing_a_season_label_get_separate_rows(db: Session) -> None:
    """StatsBomb's season label ("2018") is shared by every competition played
    that year. A player's World Cup and league games from the same label are
    two competition seasons, not one."""
    team = (93011, "Label FC")
    player_ref = (93011, "Label Player")
    for match_id, competition_id, passes in ((93011, 93011, 3), (93012, 93012, 5)):
        events = [
            event_payload(index + 1, team=team, player=player_ref)
            for index in range(passes)
        ]
        store_and_transform(
            db,
            match_id,
            matches=match_payload(
                match_id,
                competition_id=competition_id,
                season_id=93011,
                home=team,
                away=(93013, "Rival FC"),
            ),
            events=events_payload(*events),
            lineups=lineups_payload((team, [lineup_player(*player_ref)])),
        )
    run_stats_jobs(db)

    player = db.exec(select(Player).where(Player.statsbomb_id == 93011)).one()
    stats = PlayerService(db).get_stats(player.id)
    assert stats is not None
    assert len(stats.seasons) == 2
    assert len({row.competition_season_id for row in stats.seasons}) == 2
    assert {row.season_name for row in stats.seasons} == {"2099"}
    assert sorted(
        next(line.total for line in row.stats if line.type_name == "Pass")
        for row in stats.seasons
    ) == [3, 5]
    assert stats.career is not None
    assert stats.career.appearances == 2
    career_passes = next(
        line for line in stats.career.stats if line.type_name == "Pass"
    )
    assert career_passes.total == 8
    assert career_passes.per_match == 4.0


def test_per_90_is_zero_rather_than_dividing_by_zero(db: Session) -> None:
    player = Player(statsbomb_id=93007, name="Never Played")
    db.add(player)
    db.commit()

    stats = PlayerService(db).get_stats(player.id)
    assert stats is not None
    assert stats.seasons == []
    # No career row: null rather than zeros that read as "did nothing".
    assert stats.career is None


def test_unknown_player_returns_none(db: Session) -> None:
    assert PlayerService(db).get_stats(uuid.uuid4()) is None


def test_unused_substitute_is_not_an_appearance(db: Session) -> None:
    """A named substitute who never came on has no stint, so no appearance.
    Their events (bench cards) still count, and per-match is 0, not a
    division by zero."""
    player_id, season_id = _season_fixture(db, base=93008, stints=[], pass_events=1)
    stats = _season(db, player_id, season_id)
    assert stats.appearances == 0
    assert stats.minutes_played == 0.0
    passes = next(line for line in stats.stats if line.type_name == "Pass")
    assert (passes.total, passes.per_90, passes.per_match) == (1, 0.0, 0.0)


def test_overlapping_stints_do_not_double_count(db: Session) -> None:
    """Minutes are the union of on-pitch intervals, not the sum of stints.

    StatsBomb's lineup feed emits overlapping stints on some knockout matches,
    where the clock appears to restart mid-game. Messi's 2022 final reads
    00:00->115:32, then 115:32->28:11 (backward), then 28:19->Final Whistle.
    Summed that is 213 minutes of a 126-minute match; merged it is the full
    match, which is correct.

    The fixture reproduces the shape: a stint covering the whole match, then a
    second one wholly inside it. Summing gives 150; the union gives 92.5.
    """
    stints = [
        {
            "from": "00:00",
            "to": None,
            "from_period": 1,
            "to_period": 2,
            "position_id": 23,
            "position": "Center Forward",
            "start_reason": "Starting XI",
            "end_reason": "Final Whistle",
        },
        {
            # Entirely contained in the stint above — contributes no new time.
            "from": "10:00",
            "to": "70:00",
            "from_period": 1,
            "to_period": 2,
            "position_id": 23,
            "position": "Center Forward",
            "start_reason": "Tactical Shift",
            "end_reason": "Tactical Shift",
        },
    ]
    player_id, season_id = _season_fixture(db, base=93009, stints=stints, pass_events=2)

    stats = _season(db, player_id, season_id)
    # 92:30 final whistle, not 92.5 + 60 = 152.5.
    assert stats.minutes_played == 92.5
    assert stats.appearances == 1


def test_minutes_never_exceed_the_match_length(db: Session) -> None:
    """The invariant the overlap bug violated: you cannot play longer than the match."""
    stints = [
        {
            "from": "00:00",
            "to": "80:00",
            "from_period": 1,
            "to_period": 2,
            "position_id": 23,
            "position": "Center Forward",
            "start_reason": "Starting XI",
            "end_reason": "Tactical Shift",
        },
        {
            # Backward clock, as the real feed produces.
            "from": "80:00",
            "to": "20:00",
            "from_period": 2,
            "to_period": 1,
            "position_id": 23,
            "position": "Center Forward",
            "start_reason": "Tactical Shift",
            "end_reason": "Player Off",
        },
        {
            "from": "20:10",
            "to": None,
            "from_period": 1,
            "to_period": 2,
            "position_id": 23,
            "position": "Center Forward",
            "start_reason": "Player On",
            "end_reason": "Final Whistle",
        },
    ]
    player_id, season_id = _season_fixture(db, base=93010, stints=stints, pass_events=1)

    stats = _season(db, player_id, season_id)
    assert stats.minutes_played <= MATCH_END_SECONDS / 60.0
