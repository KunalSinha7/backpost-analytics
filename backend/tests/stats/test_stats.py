"""The calculated layer (#131, #132): per-match player and team rows, and the
season and career rollups that propagate a match's changes.

Match, player, team and competition ids 94001-94999 are reserved for this file.
"""

import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any
from unittest.mock import patch

import pytest
from sqlalchemy import text
from sqlmodel import Session, col, select

from app.core.db import engine
from app.core.event_fields import (
    EVENT_FLAGS,
    EVENT_QUALIFIERS,
    PROMOTED_EVENT_FIELDS,
)
from app.core.models.competition import Competition, CompetitionSeason
from app.core.models.player import Player
from app.core.models.player_stats import (
    PlayerCareerStats,
    PlayerCompetitionSeasonStats,
    PlayerMatchStats,
)
from app.core.models.team import Team
from app.core.models.team_stats import (
    TeamCareerStats,
    TeamCompetitionSeasonStats,
    TeamMatchStats,
)
from app.core.queue import procrastinate_app
from app.core.services.job import JobService
from app.stats.calculators.event_counts import COUNT_RULES
from app.stats.calculators.event_counts import totals as event_count_totals
from app.stats.services.stats import StatsService
from app.stats.tasks import rollup, rollup_career, stats, stats_all
from app.transform.tasks import transform, transform_all
from tests.utils.soccer import create_team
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

HOME = (94900, "Stats FC")
AWAY = (94901, "Visitors FC")

# The last event is at 92:30, so an open-ended stint lasts 92.5 minutes.
FINAL = {"minute": 92, "second": 30}

SUB_ON = {"start_reason": "Substitution - On"}

PLAYER_TABLES = [
    "player_match_stats",
    "player_match_event_count",
    "player_competition_season_stats",
    "player_competition_season_event_count",
    "player_career_stats",
    "player_career_event_count",
    "player_match_stat_value",
    "player_competition_season_stat_value",
    "player_career_stat_value",
]
TEAM_TABLES = [table.replace("player", "team") for table in PLAYER_TABLES]
STATS_TABLES = PLAYER_TABLES + TEAM_TABLES


@pytest.fixture(scope="module", autouse=True)
def open_procrastinate() -> Iterator[None]:
    with procrastinate_app.open():
        yield


@pytest.fixture(autouse=True)
def no_waiting_jobs(db: Session) -> Iterator[None]:
    """Each test runs only the jobs its own transforms enqueue."""
    _finish_jobs(db)
    yield
    _finish_jobs(db)


def _finish_jobs(db: Session) -> None:
    db.execute(text("UPDATE procrastinate_jobs SET status = 'succeeded'"))
    db.commit()


def _player(n: int) -> tuple[int, str]:
    return (94000 + n, f"Stats Player {n}")


def _store_match(
    db: Session,
    match_id: int,
    lineup: list[dict[str, Any]],
    events: list[dict[str, Any]],
    *,
    competition_id: int = 94001,
    season_id: int = 94001,
    final: bool = True,
    home: tuple[int, str] = HOME,
    away: tuple[int, str] = AWAY,
    **match_fields: Any,
) -> uuid.UUID:
    """Store a match's raw rows and transform it, which enqueues its stats
    job. `events` get indexes in order, and are the home team's unless they
    say otherwise; a final whistle at 92:30 is added unless `final` is
    False."""
    indexed = [
        event_payload(i + 1, **{"team": home, **event})
        for i, event in enumerate(events)
    ]
    if final:
        indexed.append(
            event_payload(len(events) + 1, type_name="Half End", team=home, **FINAL)
        )
    return store_and_transform(
        db,
        match_id,
        matches=match_payload(
            match_id,
            competition_id=competition_id,
            season_id=season_id,
            home=home,
            away=away,
            **match_fields,
        ),
        events=events_payload(*indexed),
        lineups=lineups_payload((home, lineup)),
    )


def _passes(player: tuple[int, str], n: int) -> list[dict[str, Any]]:
    return [{"player": player} for _ in range(n)]


def _player_id(db: Session, player: tuple[int, str]) -> uuid.UUID:
    return db.exec(select(Player.id).where(Player.statsbomb_id == player[0])).one()


def _team(n: int) -> tuple[int, str]:
    return (94900 + n, f"Stats Team {n}")


def _team_id(db: Session, team: tuple[int, str]) -> uuid.UUID:
    return db.exec(select(Team.id).where(Team.external_id == str(team[0]))).one()


def _competition_season_id(db: Session, competition_id: int) -> uuid.UUID:
    return db.exec(
        select(CompetitionSeason.id)
        .join(Competition, col(Competition.id) == col(CompetitionSeason.competition_id))
        .where(Competition.external_id == str(competition_id))
    ).one()


def _match_counts(db: Session, match_id: uuid.UUID) -> dict[uuid.UUID, dict]:
    rows = db.execute(
        text(
            "SELECT player_id, type_name, count FROM player_match_event_count"
            " WHERE match_id = :m AND qualifier = ''"
        ),
        {"m": match_id},
    ).all()
    counts: dict[uuid.UUID, dict] = {}
    for player_id, type_name, count in rows:
        counts.setdefault(player_id, {})[type_name] = count
    return counts


_TEAM_TOTALS = "matches_played, wins, draws, losses, goals_for, goals_against"
_TEAM_XG = "round(xg_for::numeric, 6), round(xg_against::numeric, 6)"


def _assert_sums(db: Session) -> None:
    """Season rows are exactly the sums of their match rows, and career rows
    the sums of their season rows, counts and key stats included."""
    checks = {
        "season rows": (
            "SELECT player_id, competition_season_id, appearances,"
            " round(minutes_played::numeric, 6), round(xg::numeric, 6)"
            " FROM player_competition_season_stats",
            "SELECT player_id, competition_season_id,"
            " count(*) FILTER (WHERE appeared), round(sum(minutes_played)::numeric, 6),"
            " round(sum(xg)::numeric, 6) FROM player_match_stats GROUP BY 1, 2",
        ),
        "season keeper rows": (
            "SELECT player_id, competition_season_id,"
            " round(minutes_in_goal::numeric, 6), goals_conceded, clean_sheets,"
            " round(xg_faced::numeric, 6) FROM player_competition_season_stats",
            "SELECT player_id, competition_season_id,"
            " round(sum(minutes_in_goal)::numeric, 6), sum(goals_conceded),"
            " count(*) FILTER (WHERE clean_sheet), round(sum(xg_faced)::numeric, 6)"
            " FROM player_match_stats GROUP BY 1, 2",
        ),
        "career keeper rows": (
            "SELECT player_id, round(minutes_in_goal::numeric, 6), goals_conceded,"
            " clean_sheets, round(xg_faced::numeric, 6) FROM player_career_stats",
            "SELECT player_id, round(sum(minutes_in_goal)::numeric, 6),"
            " sum(goals_conceded), sum(clean_sheets), round(sum(xg_faced)::numeric, 6)"
            " FROM player_competition_season_stats GROUP BY 1",
        ),
        "team season clean sheets": (
            "SELECT team_id, competition_season_id, clean_sheets"
            " FROM team_competition_season_stats",
            "SELECT team_id, competition_season_id,"
            " count(*) FILTER (WHERE clean_sheet) FROM team_match_stats GROUP BY 1, 2",
        ),
        "team career clean sheets": (
            "SELECT team_id, clean_sheets FROM team_career_stats",
            "SELECT team_id, sum(clean_sheets) FROM team_competition_season_stats"
            " GROUP BY 1",
        ),
        "season counts": (
            "SELECT player_id, competition_season_id, type_name, qualifier, value,"
            " count FROM player_competition_season_event_count",
            "SELECT s.player_id, s.competition_season_id, c.type_name, c.qualifier,"
            " c.value, sum(c.count)"
            " FROM player_match_stats s JOIN player_match_event_count c"
            " USING (player_id, match_id) GROUP BY 1, 2, 3, 4, 5",
        ),
        "career rows": (
            "SELECT player_id, appearances, round(minutes_played::numeric, 6),"
            " round(xg::numeric, 6) FROM player_career_stats",
            "SELECT player_id, sum(appearances), round(sum(minutes_played)::numeric, 6),"
            " round(sum(xg)::numeric, 6) FROM player_competition_season_stats"
            " GROUP BY 1",
        ),
        "career counts": (
            "SELECT player_id, type_name, qualifier, value, count"
            " FROM player_career_event_count",
            "SELECT player_id, type_name, qualifier, value, sum(count)"
            " FROM player_competition_season_event_count GROUP BY 1, 2, 3, 4",
        ),
        "team season rows": (
            f"SELECT team_id, competition_season_id, {_TEAM_TOTALS}, {_TEAM_XG}"
            " FROM team_competition_season_stats",
            "SELECT team_id, competition_season_id, count(*),"
            " count(*) FILTER (WHERE result = 'W'),"
            " count(*) FILTER (WHERE result = 'D'),"
            " count(*) FILTER (WHERE result = 'L'),"
            " coalesce(sum(goals_for), 0), coalesce(sum(goals_against), 0),"
            " round(sum(xg_for)::numeric, 6), round(sum(xg_against)::numeric, 6)"
            " FROM team_match_stats GROUP BY 1, 2",
        ),
        "team season counts": (
            "SELECT team_id, competition_season_id, type_name, qualifier, value,"
            " count FROM team_competition_season_event_count",
            "SELECT s.team_id, s.competition_season_id, c.type_name, c.qualifier,"
            " c.value, sum(c.count)"
            " FROM team_match_stats s JOIN team_match_event_count c"
            " USING (team_id, match_id) GROUP BY 1, 2, 3, 4, 5",
        ),
        "team career rows": (
            f"SELECT team_id, {_TEAM_TOTALS}, {_TEAM_XG} FROM team_career_stats",
            "SELECT team_id, sum(matches_played), sum(wins), sum(draws),"
            " sum(losses), sum(goals_for), sum(goals_against),"
            " round(sum(xg_for)::numeric, 6), round(sum(xg_against)::numeric, 6)"
            " FROM team_competition_season_stats GROUP BY 1",
        ),
        "team career counts": (
            "SELECT team_id, type_name, qualifier, value, count"
            " FROM team_career_event_count",
            "SELECT team_id, type_name, qualifier, value, sum(count)"
            " FROM team_competition_season_event_count GROUP BY 1, 2, 3, 4",
        ),
        "season stat values": (
            "SELECT player_id, competition_season_id, stat_key,"
            " round(total::numeric, 6) FROM player_competition_season_stat_value",
            "SELECT s.player_id, s.competition_season_id, sv.stat_key,"
            " round(sum(sv.total)::numeric, 6)"
            " FROM player_match_stats s JOIN player_match_stat_value sv"
            " USING (player_id, match_id) GROUP BY 1, 2, 3",
        ),
        "career stat values": (
            "SELECT player_id, stat_key, round(total::numeric, 6)"
            " FROM player_career_stat_value",
            "SELECT player_id, stat_key, round(sum(total)::numeric, 6)"
            " FROM player_competition_season_stat_value GROUP BY 1, 2",
        ),
        "team season stat values": (
            "SELECT team_id, competition_season_id, stat_key,"
            " round(total::numeric, 6) FROM team_competition_season_stat_value",
            "SELECT s.team_id, s.competition_season_id, sv.stat_key,"
            " round(sum(sv.total)::numeric, 6)"
            " FROM team_match_stats s JOIN team_match_stat_value sv"
            " USING (team_id, match_id) GROUP BY 1, 2, 3",
        ),
        "team career stat values": (
            "SELECT team_id, stat_key, round(total::numeric, 6)"
            " FROM team_career_stat_value",
            "SELECT team_id, stat_key, round(sum(total)::numeric, 6)"
            " FROM team_competition_season_stat_value GROUP BY 1, 2",
        ),
    }
    for name, (stored, expected) in checks.items():
        assert set(db.execute(text(stored)).tuples()) == set(
            db.execute(text(expected)).tuples()
        ), name
    event_count_keys = [rule.stat_key for rule in COUNT_RULES]
    for entity in ("player", "team"):
        counts: dict[tuple, list] = {}
        for entity_id, match_id, *row in db.execute(
            text(
                f"SELECT {entity}_id, match_id, type_name, qualifier, value, count"
                f" FROM {entity}_match_event_count"
            )
        ).tuples():
            counts.setdefault((entity_id, match_id), []).append(tuple(row))
        expected_totals = {
            (*key, stat_key, float(total))
            for key, rows in counts.items()
            for stat_key, total in event_count_totals(
                rows, team=entity == "team"
            ).items()
            if total
        }
        stored_totals = set(
            db.execute(
                text(
                    f"SELECT {entity}_id, match_id, stat_key, total"
                    f" FROM {entity}_match_stat_value"
                    " WHERE stat_key = ANY(:keys)"
                ),
                {"keys": event_count_keys},
            ).tuples()
        )
        assert stored_totals == expected_totals, f"{entity} match event count stats"


def _snapshot(db: Session) -> dict[str, set[tuple[Any, ...]]]:
    """Every stats row with its xmin, the transaction that last wrote it."""
    return {
        table: set(db.execute(text(f"SELECT xmin::text, * FROM {table}")).tuples())
        for table in STATS_TABLES
    }


def _rows(
    db: Session, player_ids: set[uuid.UUID], team_ids: set[uuid.UUID]
) -> dict[str, set[tuple[Any, ...]]]:
    """Stats rows of these players and teams, without xmin, floats rounded."""
    result = {}
    for table in STATS_TABLES:
        key, ids = (
            ("player_id", player_ids) if "player" in table else ("team_id", team_ids)
        )
        rows = db.execute(
            text(f"SELECT * FROM {table} WHERE {key} = ANY(:ids)"),
            {"ids": list(ids)},
        ).tuples()
        result[table] = {
            tuple(round(v, 6) if isinstance(v, float) else v for v in row)
            for row in rows
        }
    return result


# ── Per-match rows ──────────────────────────────────────────────────────────


def test_match_rows_for_a_starter_a_substitute_and_an_unused_substitute(
    db: Session,
) -> None:
    starter, sub, unused = _player(1), _player(2), _player(3)
    match_id = _store_match(
        db,
        94001,
        [
            lineup_player(*starter, jersey_number=9),
            lineup_player(*sub, positions=[stint(start="60:00", **SUB_ON)]),
            lineup_player(*unused, positions=[]),
        ],
        [
            *_passes(starter, 3),
            {"player": starter, "type_name": "Shot"},
            {"player": sub},
            # StatsBomb records bench cards as Bad Behaviour.
            {"player": unused, "type_name": "Bad Behaviour"},
        ],
    )
    run_stats_jobs(db)

    rows = {
        row.player_id: row
        for row in db.exec(
            select(PlayerMatchStats).where(PlayerMatchStats.match_id == match_id)
        ).all()
    }
    ids = {p: _player_id(db, p) for p in (starter, sub, unused)}
    assert {
        p: (rows[i].started, rows[i].appeared, rows[i].minutes_played)
        + (rows[i].jersey_number,)
        for p, i in ids.items()
    } == {
        starter: (True, True, 92.5, 9),
        sub: (False, True, 32.5, 10),
        unused: (False, False, 0.0, 10),
    }
    assert _match_counts(db, match_id) == {
        ids[starter]: {"Pass": 3, "Shot": 1},
        ids[sub]: {"Pass": 1},
        ids[unused]: {"Bad Behaviour": 1},
    }
    competition_season_id = _competition_season_id(db, 94001)
    assert {r.competition_season_id for r in rows.values()} == {competition_season_id}
    _assert_sums(db)


def _minutes(db: Session, player: tuple[int, str], match_id: uuid.UUID) -> float:
    row = db.get(PlayerMatchStats, (_player_id(db, player), match_id))
    assert row is not None
    return row.minutes_played


def test_chained_partial_overlaps_merge_into_one_interval(db: Session) -> None:
    """[0, 50], [40, 70] and [65, 80] overlap pairwise: their union is 80
    minutes, where their sum would be 120."""
    player = _player(5)
    match_id = _store_match(
        db,
        94005,
        [
            lineup_player(
                *player,
                positions=[
                    stint(start="00:00", end="50:00"),
                    stint(start="40:00", end="70:00"),
                    stint(start="65:00", end="80:00"),
                ],
            )
        ],
        [],
    )
    run_stats_jobs(db)
    assert _minutes(db, player, match_id) == 80.0


def test_a_penalty_shootout_is_not_playing_time(db: Session) -> None:
    """Shootout events (period 5) carry clock minutes past extra time. An
    open-ended stint ends at the last event before them, 120:00 here."""
    player = _player(6)
    match_id = _store_match(
        db,
        94006,
        [lineup_player(*player)],
        [
            {"player": player, "minute": 119, "second": 0, "period": 4},
            {"type_name": "Half End", "minute": 120, "second": 0, "period": 4},
            *(
                {"player": player, "type_name": "Shot", "minute": m, "period": 5}
                for m in (121, 125, 128)
            ),
        ],
        # No final whistle after the shootout: it would be the last event.
        final=False,
    )
    run_stats_jobs(db)
    assert _minutes(db, player, match_id) == 120.0
    stints = db.execute(
        text(
            "SELECT lp.to_seconds FROM lineup_position lp"
            " JOIN lineup l ON l.id = lp.lineup_id WHERE l.match_id = :m"
        ),
        {"m": match_id},
    ).scalars()
    assert list(stints) == [7200]


def test_shootout_events_are_not_counted_for_players(db: Session) -> None:
    """Penalty shootout kicks (period 5) are left out of the counts, at every
    level, as they are out of minutes and goals."""
    player = _player(8)
    match_id = _store_match(
        db,
        94008,
        [lineup_player(*player)],
        [
            {"player": player, "type_name": "Shot", "minute": 100, "period": 3},
            {"type_name": "Half End", "minute": 120, "period": 4},
            *(
                {"player": player, "type_name": "Shot", "minute": m, "period": 5}
                for m in (121, 125)
            ),
        ],
        competition_id=94008,
        final=False,
    )
    run_stats_jobs(db)
    player_id = _player_id(db, player)
    assert _match_counts(db, match_id)[player_id] == {"Shot": 1}
    for table in (
        "player_competition_season_event_count",
        "player_career_event_count",
    ):
        shots = db.execute(
            text(
                f"SELECT count FROM {table} WHERE player_id = :p"
                " AND type_name = 'Shot' AND qualifier = ''"
            ),
            {"p": player_id},
        ).scalar_one()
        assert shots == 1, table
    _assert_sums(db)


def test_a_stint_ending_inside_the_shootout_is_cut_at_extra_time(
    db: Session,
) -> None:
    """Some stints carry an explicit end inside the shootout (125:14 on dev,
    in a match whose last non-shootout event is at 122:05). Minutes stop at
    the last event before the shootout."""
    player = _player(7)
    match_id = _store_match(
        db,
        94007,
        [lineup_player(*player, positions=[stint(end="125:14")])],
        [
            {"player": player, "minute": 119, "period": 4},
            {"type_name": "Half End", "minute": 120, "period": 4},
            *({"type_name": "Shot", "minute": m, "period": 5} for m in (121, 128)),
        ],
        final=False,
    )
    run_stats_jobs(db)
    assert _minutes(db, player, match_id) == 120.0


def test_season_and_career_rows_are_sums_of_the_rows_below(db: Session) -> None:
    player = _player(10)
    for match_id, competition_id, passes in (
        (94010, 94010, 2),
        (94011, 94010, 5),
        (94012, 94011, 7),
    ):
        _store_match(
            db,
            match_id,
            [lineup_player(*player)],
            _passes(player, passes),
            competition_id=competition_id,
            season_id=94010,
        )
    run_stats_jobs(db)

    player_id = _player_id(db, player)
    seasons = {
        row.competition_season_id: (row.appearances, row.minutes_played)
        for row in db.exec(
            select(PlayerCompetitionSeasonStats).where(
                PlayerCompetitionSeasonStats.player_id == player_id
            )
        ).all()
    }
    assert seasons == {
        _competition_season_id(db, 94010): (2, 185.0),
        _competition_season_id(db, 94011): (1, 92.5),
    }
    career = db.get(PlayerCareerStats, player_id)
    assert career is not None
    assert (career.appearances, career.minutes_played) == (3, 277.5)
    _assert_sums(db)


def test_a_new_match_rewrites_only_the_rows_it_affects(db: Session) -> None:
    a, b, c = _player(20), _player(21), _player(22)
    _store_match(db, 94020, [lineup_player(*a), lineup_player(*b)], _passes(a, 1))
    _store_match(db, 94021, [lineup_player(*c)], _passes(c, 1))
    # The same player in another competition season.
    _store_match(db, 94022, [lineup_player(*a)], _passes(a, 2), competition_id=94021)
    run_stats_jobs(db)
    before = _snapshot(db)

    new_player = _player(23)
    new_match = _store_match(
        db, 94023, [lineup_player(*a), lineup_player(*new_player)], _passes(a, 4)
    )
    ran = run_stats_jobs(db)
    # Two players and the match's two teams.
    assert ran.count("stats") == 1
    assert ran.count("rollup") == 4
    assert ran.count("rollup_career") == 4
    after = _snapshot(db)

    ids = {p: _player_id(db, p) for p in (a, b, c, new_player)}
    season_1 = _competition_season_id(db, 94001)

    def changed(table: str) -> set[tuple[Any, ...]]:
        return {row[1:] for row in after[table] - before[table]}

    def removed(table: str) -> set[tuple[Any, ...]]:
        return before[table] - after[table]

    # Match rows: only the new match's were written.
    assert {row[1] for row in changed("player_match_stats")} == {new_match}
    assert {row[1] for row in changed("player_match_event_count")} == {new_match}
    assert removed("player_match_stats") == set()
    # Season rows: a and the new player in this competition season only.
    assert {row[:2] for row in changed("player_competition_season_stats")} == {
        (ids[a], season_1),
        (ids[new_player], season_1),
    }
    assert {row[:2] for row in changed("player_competition_season_event_count")} == {
        (ids[a], season_1)
    }
    # Career rows: a and the new player only.
    assert {row[0] for row in changed("player_career_stats")} == {
        ids[a],
        ids[new_player],
    }
    # Team rows: the match's two teams in this competition season only.
    teams = {_team_id(db, HOME), _team_id(db, AWAY)}
    assert {row[:2] for row in changed("team_competition_season_stats")} == {
        (team, season_1) for team in teams
    }
    assert {row[0] for row in changed("team_career_stats")} == teams
    # b and c have no rows that were written or removed, in any table.
    for table in PLAYER_TABLES:
        assert {row[1] for row in after[table] ^ before[table]}.isdisjoint(
            {ids[b], ids[c]}
        ), table
    _assert_sums(db)


# ── Removals ────────────────────────────────────────────────────────────────


def test_removing_a_substitute_drops_their_minutes_from_the_season_row(
    db: Session,
) -> None:
    starter, sub = _player(30), _player(31)
    lineup = [
        lineup_player(*starter),
        lineup_player(*sub, positions=[stint(start="60:00", **SUB_ON)]),
    ]
    _store_match(db, 94030, lineup, _passes(sub, 1))
    # The substitute's other match in the same competition season.
    _store_match(db, 94031, [lineup_player(*sub)], [])
    run_stats_jobs(db)
    sub_id = _player_id(db, sub)
    season_id = _competition_season_id(db, 94001)
    season = db.get(PlayerCompetitionSeasonStats, (sub_id, season_id))
    assert season is not None
    assert (season.appearances, season.minutes_played) == (2, 32.5 + 92.5)

    _store_match(db, 94030, lineup[:1], [])
    run_stats_jobs(db)
    db.expire_all()
    season = db.get(PlayerCompetitionSeasonStats, (sub_id, season_id))
    assert season is not None
    assert (season.appearances, season.minutes_played) == (1, 92.5)
    career = db.get(PlayerCareerStats, sub_id)
    assert career is not None
    assert career.minutes_played == 92.5
    _assert_sums(db)


def test_rollups_with_nothing_left_delete_their_rows(db: Session) -> None:
    starter, sub = _player(40), _player(41)
    lineup = [lineup_player(*starter), lineup_player(*sub)]
    match_id = _store_match(db, 94040, lineup, _passes(sub, 2))
    run_stats_jobs(db)
    sub_id = _player_id(db, sub)
    assert db.get(PlayerCareerStats, sub_id) is not None

    _store_match(db, 94040, lineup[:1], [])
    run_stats_jobs(db)
    db.expire_all()
    assert db.get(PlayerMatchStats, (sub_id, match_id)) is None
    assert not db.exec(
        select(PlayerCompetitionSeasonStats).where(
            PlayerCompetitionSeasonStats.player_id == sub_id
        )
    ).all()
    assert db.get(PlayerCareerStats, sub_id) is None
    for table in PLAYER_TABLES:
        assert not db.execute(
            text(f"SELECT 1 FROM {table} WHERE player_id = :p"), {"p": sub_id}
        ).first(), table
    _assert_sums(db)


def test_a_match_moved_to_another_competition_season_rolls_up_both(
    db: Session,
) -> None:
    player = _player(50)
    match_id = _store_match(db, 94050, [lineup_player(*player)], _passes(player, 3))
    run_stats_jobs(db)
    player_id = _player_id(db, player)
    old_season = _competition_season_id(db, 94001)

    _store_match(
        db, 94050, [lineup_player(*player)], _passes(player, 3), competition_id=94050
    )
    ran = run_stats_jobs(db)
    # The player and both teams, in the season left and the one joined.
    assert ran.count("rollup") == 6
    new_season = _competition_season_id(db, 94050)
    db.expire_all()
    seasons = db.exec(
        select(PlayerCompetitionSeasonStats.competition_season_id).where(
            PlayerCompetitionSeasonStats.player_id == player_id
        )
    ).all()
    assert old_season not in seasons
    assert new_season in seasons
    team_rows = db.exec(
        select(TeamMatchStats.competition_season_id).where(
            TeamMatchStats.match_id == match_id
        )
    ).all()
    assert team_rows == [new_season, new_season]
    _assert_sums(db)


def test_stats_for_a_match_not_in_the_clean_layer_does_nothing() -> None:
    assert stats(str(uuid.uuid4())) == 0


def test_an_unknown_entity_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown stats entity"):
        rollup("referee", str(uuid.uuid4()), str(uuid.uuid4()))
    with pytest.raises(ValueError, match="Unknown stats entity"):
        rollup_career("referee", str(uuid.uuid4()))


# ── Teams (#132) ──────────────────────────────────────────────────────────


def _team_counts(db: Session, match_id: uuid.UUID) -> dict[uuid.UUID, dict]:
    rows = db.execute(
        text(
            "SELECT team_id, type_name, count FROM team_match_event_count"
            " WHERE match_id = :m AND qualifier = ''"
        ),
        {"m": match_id},
    ).all()
    counts: dict[uuid.UUID, dict] = {}
    for team_id, type_name, count in rows:
        counts.setdefault(team_id, {})[type_name] = count
    return counts


def _team_rows(db: Session, match_id: uuid.UUID) -> dict[uuid.UUID, tuple]:
    return {
        row.team_id: (
            row.opponent_id,
            row.is_home,
            row.goals_for,
            row.goals_against,
            row.result,
        )
        for row in db.exec(
            select(TeamMatchStats).where(TeamMatchStats.match_id == match_id)
        ).all()
    }


def test_team_match_rows_from_both_sides(db: Session) -> None:
    """Goals from the score, events by team: the away side's too, and those
    of players who aren't in a lineup."""
    home, away = _team(100), _team(101)
    player = _player(100)
    match_id = _store_match(
        db,
        94100,
        [lineup_player(*player)],
        [
            *_passes(player, 2),
            {"type_name": "Pass", "team": home, "player": (94199, "No Lineup")},
            {"type_name": "Shot", "team": away},
            {"type_name": "Clearance", "team": away},
            {"type_name": "Clearance", "team": away},
        ],
        home=home,
        away=away,
        home_score=1,
        away_score=3,
    )
    run_stats_jobs(db)
    home_id, away_id = _team_id(db, home), _team_id(db, away)
    assert _team_rows(db, match_id) == {
        home_id: (away_id, True, 1, 3, "L"),
        away_id: (home_id, False, 3, 1, "W"),
    }
    assert _team_counts(db, match_id) == {
        # The final whistle is the home team's.
        home_id: {"Pass": 3, "Half End": 1},
        away_id: {"Shot": 1, "Clearance": 2},
    }
    row = db.get(TeamMatchStats, (home_id, match_id))
    assert row is not None
    assert row.competition_season_id == _competition_season_id(db, 94001)
    _assert_sums(db)


def test_a_shootout_does_not_add_goals(db: Session) -> None:
    """StatsBomb's score leaves out shootout goals: a 1-1 decided on
    penalties is a draw, whatever the period 5 shots. Shootout kicks aren't
    counted as events either, at any level."""
    home, away = _team(102), _team(103)
    match_id = _store_match(
        db,
        94102,
        [],
        [
            {"type_name": "Shot", "minute": 100, "period": 3},
            {"type_name": "Half End", "minute": 120, "period": 4},
            *(
                {"type_name": "Shot", "minute": m, "period": 5, "team": t}
                for m, t in ((121, home), (122, away), (123, home))
            ),
        ],
        final=False,
        home=home,
        away=away,
        home_score=1,
        away_score=1,
    )
    run_stats_jobs(db)
    home_id = _team_id(db, home)
    assert _team_rows(db, match_id)[home_id][2:] == (1, 1, "D")
    counts = _team_counts(db, match_id)
    assert counts[home_id] == {"Shot": 1, "Half End": 1}
    assert _team_id(db, away) not in counts
    for table in ("team_competition_season_event_count", "team_career_event_count"):
        shots = db.execute(
            text(
                f"SELECT count FROM {table} WHERE team_id = :t"
                " AND type_name = 'Shot' AND qualifier = ''"
            ),
            {"t": home_id},
        ).scalar_one()
        assert shots == 1, table


def test_a_match_without_a_score_has_no_result(db: Session) -> None:
    """It counts as played, with no goals and no result."""
    home, away = _team(104), _team(107)
    match_id = _store_match(
        db,
        94104,
        [],
        [],
        competition_id=94104,
        home=home,
        away=away,
        home_score=None,
        away_score=None,
    )
    run_stats_jobs(db)
    home_id = _team_id(db, home)
    assert _team_rows(db, match_id)[home_id][2:] == (None, None, None)
    season = db.get(
        TeamCompetitionSeasonStats, (home_id, _competition_season_id(db, 94104))
    )
    assert season is not None
    assert (
        season.matches_played,
        season.wins,
        season.draws,
        season.losses,
        season.goals_for,
        season.goals_against,
    ) == (1, 0, 0, 0, 0, 0)
    _assert_sums(db)


def test_a_match_with_one_team_on_both_sides_gets_one_row(db: Session) -> None:
    """Bad source data must not fail the stats job on the primary key."""
    team = _team(108)
    match_id = _store_match(db, 94108, [], [_shot(None, 0.3)], home=team, away=team)
    ran = run_stats_jobs(db)
    assert ran.count("rollup_career") == 1
    team_id = _team_id(db, team)
    assert _team_rows(db, match_id) == {team_id: (team_id, True, 2, 1, "W")}
    assert _team_counts(db, match_id) == {team_id: {"Shot": 1, "Half End": 1}}
    row = db.get(TeamMatchStats, (team_id, match_id))
    assert row is not None
    assert (row.xg_for, row.xg_against) == (0.3, 0.3)
    _assert_sums(db)


def test_team_season_and_career_rows_are_sums_of_the_rows_below(
    db: Session,
) -> None:
    team, rival = _team(105), _team(106)
    for match_id, competition_id, scores, as_home in (
        (94105, 94105, (2, 0), True),
        (94106, 94105, (1, 1), False),
        (94107, 94106, (3, 1), False),
    ):
        _store_match(
            db,
            match_id,
            [],
            [{"type_name": "Shot", "team": team}] * (match_id - 94104),
            competition_id=competition_id,
            home=team if as_home else rival,
            away=rival if as_home else team,
            home_score=scores[0],
            away_score=scores[1],
        )
    run_stats_jobs(db)
    team_id = _team_id(db, team)
    seasons = {
        row.competition_season_id: (
            row.matches_played,
            row.wins,
            row.draws,
            row.losses,
            row.goals_for,
            row.goals_against,
        )
        for row in db.exec(
            select(TeamCompetitionSeasonStats).where(
                TeamCompetitionSeasonStats.team_id == team_id
            )
        ).all()
    }
    league, cup = (_competition_season_id(db, c) for c in (94105, 94106))
    # Away in 94107: the 3-1 home win is a loss.
    assert seasons == {league: (2, 1, 1, 0, 3, 1), cup: (1, 0, 0, 1, 1, 3)}
    career = db.get(TeamCareerStats, team_id)
    assert career is not None
    assert (
        career.matches_played,
        career.wins,
        career.draws,
        career.losses,
        career.goals_for,
        career.goals_against,
    ) == (3, 1, 1, 1, 4, 4)
    career_shots = db.execute(
        text(
            "SELECT count FROM team_career_event_count"
            " WHERE team_id = :t AND type_name = 'Shot' AND qualifier = ''"
        ),
        {"t": team_id},
    ).scalar_one()
    assert career_shots == 1 + 2 + 3
    _assert_sums(db)


def test_a_new_match_rewrites_only_its_two_teams_rows(db: Session) -> None:
    a, b, c, d, e = (_team(n) for n in range(110, 115))
    _store_match(db, 94110, [], [], home=a, away=b)
    _store_match(db, 94111, [], [], home=c, away=d)
    # a and e in another competition season.
    _store_match(db, 94112, [], [], home=a, away=e, competition_id=94111)
    run_stats_jobs(db)
    before = _snapshot(db)

    new_match = _store_match(
        db, 94113, [], [{"type_name": "Shot", "team": e}], home=e, away=a
    )
    ran = run_stats_jobs(db)
    assert ran.count("stats") == 1
    assert ran.count("rollup") == 2
    assert ran.count("rollup_career") == 2
    after = _snapshot(db)

    ids = {t: _team_id(db, t) for t in (a, b, c, d, e)}
    season_1 = _competition_season_id(db, 94001)

    def changed(table: str) -> set[tuple[Any, ...]]:
        return {row[1:] for row in after[table] - before[table]}

    assert {row[1] for row in changed("team_match_stats")} == {new_match}
    assert {row[1] for row in changed("team_match_event_count")} == {new_match}
    assert before["team_match_stats"] <= after["team_match_stats"]
    assert {row[:2] for row in changed("team_competition_season_stats")} == {
        (ids[a], season_1),
        (ids[e], season_1),
    }
    assert {row[0] for row in changed("team_career_stats")} == {ids[a], ids[e]}
    # b, c and d have no rows that were written or removed, in any table;
    # nor does a's other competition season.
    for table in TEAM_TABLES:
        assert {row[1] for row in after[table] ^ before[table]}.isdisjoint(
            {ids[b], ids[c], ids[d]}
        ), table
    other_season = _competition_season_id(db, 94111)
    assert not {
        row
        for row in after["team_competition_season_stats"]
        ^ before["team_competition_season_stats"]
        if row[2] == other_season
    }
    _assert_sums(db)


def test_a_corrected_team_moves_the_match_to_the_new_team(db: Session) -> None:
    """The source fixes a match's away team. The wrong team loses its match
    row, and with nothing left below them its season and career rows; the
    right team gets them."""
    home, wrong, right = _team(120), _team(121), _team(122)
    events: list[dict[str, Any]] = [{"type_name": "Shot", "team": wrong}]
    match_id = _store_match(db, 94120, [], events, home=home, away=wrong)
    run_stats_jobs(db)
    wrong_id = _team_id(db, wrong)
    assert db.get(TeamCareerStats, wrong_id) is not None

    _store_match(
        db, 94120, [], [{"type_name": "Shot", "team": right}], home=home, away=right
    )
    ran = run_stats_jobs(db)
    # home, wrong and right in the match's competition season.
    assert ran.count("rollup") == 3
    db.expire_all()
    right_id, home_id = _team_id(db, right), _team_id(db, home)
    assert set(_team_rows(db, match_id)) == {home_id, right_id}
    assert _team_rows(db, match_id)[home_id][0] == right_id
    assert _team_counts(db, match_id)[right_id] == {"Shot": 1}
    for table in TEAM_TABLES:
        assert not db.execute(
            text(f"SELECT 1 FROM {table} WHERE team_id = :t"), {"t": wrong_id}
        ).first(), table
    career = db.get(TeamCareerStats, right_id)
    assert career is not None
    assert career.matches_played == 1
    _assert_sums(db)


# ── xG (#133) ───────────────────────────────────────────────────────────────


def _shot(player: tuple[int, str] | None, xg: float, **fields: Any) -> dict[str, Any]:
    shot = {"type_name": "Shot", "shot": {"statsbomb_xg": xg}, **fields}
    return shot if player is None else {**shot, "player": player}


def _xg(db: Session, match_id: uuid.UUID) -> dict[uuid.UUID, float]:
    rows = db.execute(
        text("SELECT player_id, xg FROM player_match_stats WHERE match_id = :m"),
        {"m": match_id},
    ).tuples()
    return dict(rows.all())


def _team_xg(db: Session, match_id: uuid.UUID) -> dict[uuid.UUID, tuple]:
    rows = db.execute(
        text(
            "SELECT team_id, xg_for, xg_against FROM team_match_stats"
            " WHERE match_id = :m"
        ),
        {"m": match_id},
    ).all()
    return {team_id: (xg_for, xg_against) for team_id, xg_for, xg_against in rows}


def test_match_xg_for_players_and_teams(db: Session) -> None:
    """A player's xG is the sum over their shots; a team's over its shots,
    players outside the lineups included. Shootout kicks (period 5) count for
    no one."""
    home, away = _team(130), _team(131)
    shooter, quiet = _player(130), _player(131)
    no_lineup = (94198, "No Lineup Shooter")
    match_id = _store_match(
        db,
        94130,
        [lineup_player(*shooter), lineup_player(*quiet)],
        [
            _shot(shooter, 0.1),
            {"player": shooter},
            _shot(shooter, 0.25, period=2),
            _shot(shooter, 0.7, period=5),
            {"player": quiet},
            _shot(no_lineup, 0.05),
            _shot(None, 0.3, team=away),
            _shot(None, 0.8, team=away, period=5),
        ],
        competition_id=94130,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    assert _xg(db, match_id) == {
        _player_id(db, shooter): pytest.approx(0.35),
        _player_id(db, quiet): 0.0,
    }
    home_id, away_id = _team_id(db, home), _team_id(db, away)
    assert _team_xg(db, match_id) == {
        home_id: (pytest.approx(0.4), pytest.approx(0.3)),
        away_id: (pytest.approx(0.3), pytest.approx(0.4)),
    }
    _assert_sums(db)


GOALKEEPER = (1, "Goalkeeper")


def _goal(player: tuple[int, str] | None, xg: float, **fields: Any) -> dict[str, Any]:
    shot = _shot(player, xg, **fields)
    return {**shot, "shot": {**shot["shot"], "outcome": {"id": 97, "name": "Goal"}}}


def _keeping(db: Session, match_id: uuid.UUID) -> dict[uuid.UUID, tuple]:
    rows = db.execute(
        text(
            "SELECT player_id, minutes_in_goal, goals_conceded, clean_sheet,"
            " xg_faced FROM player_match_stats WHERE match_id = :m"
        ),
        {"m": match_id},
    ).all()
    return {player_id: tuple(rest) for player_id, *rest in rows}


def _clean_sheets(db: Session, match_id: uuid.UUID) -> dict[uuid.UUID, bool]:
    rows = db.execute(
        text("SELECT team_id, clean_sheet FROM team_match_stats WHERE match_id = :m"),
        {"m": match_id},
    ).tuples()
    return dict(rows.all())


def test_goalkeeping_is_timed_inside_the_stints_in_goal(db: Session) -> None:
    """Minutes in goal are the Goalkeeper stints'. Goals conceded and xG faced
    are the opponent's shots inside them, plus own goals by the keeper's
    team; the team's own shots aren't faced. A keeper replaced after 70
    minutes and one on for the last 22.5 are both under 60, so neither has a
    clean sheet."""
    home, away = _team(170), _team(171)
    keeper, sub_keeper, striker = _player(170), _player(171), _player(172)
    match_id = _store_match(
        db,
        94170,
        [
            lineup_player(
                *keeper,
                positions=[
                    stint(GOALKEEPER, end="70:00", end_reason="Substitution - Off")
                ],
            ),
            lineup_player(
                *sub_keeper,
                positions=[stint(GOALKEEPER, start="70:00", from_period=2, **SUB_ON)],
            ),
            lineup_player(*striker),
        ],
        [
            _goal(None, 0.3, team=away, minute=10),
            _shot(striker, 0.5, minute=30),
            _shot(None, 0.2, team=away, minute=50, period=2),
            {
                "type_name": "Own Goal Against",
                "player": striker,
                "minute": 60,
                "period": 2,
            },
            {"type_name": "Own Goal For", "team": away, "minute": 60, "period": 2},
            _shot(None, 0.4, team=away, minute=80, period=2),
        ],
        competition_id=94170,
        home=home,
        away=away,
        home_score=0,
        away_score=2,
    )
    run_stats_jobs(db)

    assert _keeping(db, match_id) == {
        _player_id(db, keeper): (70.0, 2, False, pytest.approx(0.5)),
        _player_id(db, sub_keeper): (22.5, 0, False, pytest.approx(0.4)),
        _player_id(db, striker): (0.0, 0, False, 0.0),
    }
    # A team's clean sheet is the match score's: home scored none.
    assert _clean_sheets(db, match_id) == {
        _team_id(db, home): False,
        _team_id(db, away): True,
    }
    _assert_sums(db)


def test_a_clean_sheet_is_60_minutes_in_goal_conceding_none(db: Session) -> None:
    """A full match without conceding is a clean sheet for the keeper and the
    team; the opponent, who conceded, has none."""
    home, away = _team(172), _team(173)
    keeper = _player(173)
    match_id = _store_match(
        db,
        94171,
        [lineup_player(*keeper, positions=[stint(GOALKEEPER)])],
        [_shot(None, 0.2, team=away, minute=20)],
        competition_id=94171,
        home=home,
        away=away,
        home_score=1,
        away_score=0,
    )
    run_stats_jobs(db)

    assert _keeping(db, match_id) == {
        _player_id(db, keeper): (92.5, 0, True, pytest.approx(0.2)),
    }
    assert _clean_sheets(db, match_id) == {
        _team_id(db, home): True,
        _team_id(db, away): False,
    }
    _assert_sums(db)


def test_goals_go_to_the_keeper_in_goal_by_period_and_clock(db: Session) -> None:
    """The clock restarts each period, so a goal in first-half stoppage time
    (46:30, period 1) is the first keeper's though the second came on at
    45:00 of period 2. A goal at the second of the change is the incoming
    keeper's alone. Shootout kicks (period 5) are faced by no one."""
    home, away = _team(174), _team(175)
    first, second = _player(174), _player(175)
    saved = {"outcome": {"id": 100, "name": "Saved"}}
    match_id = _store_match(
        db,
        94172,
        [
            lineup_player(
                *first,
                positions=[
                    stint(GOALKEEPER, end="45:00", end_reason="Substitution - Off")
                ],
            ),
            lineup_player(
                *second,
                positions=[stint(GOALKEEPER, start="45:00", from_period=2, **SUB_ON)],
            ),
        ],
        [
            _goal(None, 0.2, team=away, minute=46, second=30),
            _goal(None, 0.3, team=away, minute=45, period=2),
            _shot(
                None,
                0.1,
                team=away,
                minute=60,
                period=2,
                shot={"statsbomb_xg": 0.1, **saved},
            ),
            _goal(None, 0.76, team=away, minute=121, period=5),
            {"type_name": "Half End", "minute": 92, "second": 30, "period": 2},
        ],
        final=False,
        competition_id=94172,
        home=home,
        away=away,
        home_score=0,
        away_score=2,
    )
    run_stats_jobs(db)

    assert _keeping(db, match_id) == {
        _player_id(db, first): (45.0, 1, False, pytest.approx(0.2)),
        _player_id(db, second): (47.5, 1, False, pytest.approx(0.4)),
    }
    _assert_sums(db)


def test_a_match_without_shots_has_no_xg(db: Session) -> None:
    home, away = _team(132), _team(133)
    player = _player(132)
    match_id = _store_match(
        db,
        94131,
        [lineup_player(*player)],
        # A shot without an xG adds nothing either.
        [*_passes(player, 2), {"player": player, "type_name": "Shot"}],
        competition_id=94131,
        home=home,
        away=away,
    )
    run_stats_jobs(db)
    assert _xg(db, match_id) == {_player_id(db, player): 0.0}
    assert set(_team_xg(db, match_id).values()) == {(0.0, 0.0)}


def test_season_and_career_xg_are_sums_of_the_rows_below(db: Session) -> None:
    home, away = _team(134), _team(135)
    player = _player(134)
    for match_id, competition_id, xgs in (
        (94132, 94132, (0.1, 0.2)),
        (94133, 94132, (0.4,)),
        (94134, 94133, (0.05,)),
    ):
        _store_match(
            db,
            match_id,
            [lineup_player(*player)],
            [*(_shot(player, xg) for xg in xgs), _shot(None, 0.5, team=away)],
            competition_id=competition_id,
            season_id=94132,
            home=home,
            away=away,
        )
    run_stats_jobs(db)

    player_id = _player_id(db, player)
    league, cup = (_competition_season_id(db, c) for c in (94132, 94133))
    season_xg = {
        row.competition_season_id: row.xg
        for row in db.exec(
            select(PlayerCompetitionSeasonStats).where(
                PlayerCompetitionSeasonStats.player_id == player_id
            )
        ).all()
    }
    assert season_xg == {league: pytest.approx(0.7), cup: pytest.approx(0.05)}
    career = db.get(PlayerCareerStats, player_id)
    assert career is not None
    assert career.xg == pytest.approx(0.75)

    home_id = _team_id(db, home)
    team_season = db.get(TeamCompetitionSeasonStats, (home_id, league))
    assert team_season is not None
    assert (team_season.xg_for, team_season.xg_against) == (
        pytest.approx(0.7),
        pytest.approx(1.0),
    )
    team_career = db.get(TeamCareerStats, home_id)
    assert team_career is not None
    assert (team_career.xg_for, team_career.xg_against) == (
        pytest.approx(0.75),
        pytest.approx(1.5),
    )
    _assert_sums(db)


# ── Full rebuild ────────────────────────────────────────────────────────────


def _rebuild_fixture(
    db: Session,
) -> tuple[set[uuid.UUID], set[uuid.UUID], list[int]]:
    """Matches of their own teams, built incrementally, with corrections: a
    player removed, a match moved, a team replaced. Returns the players, the
    teams and the match ids."""
    players = [_player(n) for n in range(60, 64)]
    p0, p1, p2, p3 = players
    home, away, corrected_away = _team(60), _team(61), _team(62)
    teams = {"home": home, "away": away}
    _store_match(
        db, 94060, [lineup_player(*p) for p in players], _passes(p0, 3), **teams
    )
    _store_match(
        db,
        94061,
        [lineup_player(*p0), lineup_player(*p1, positions=[])],
        [
            *_passes(p0, 2),
            {"player": p1, "type_name": "Bad Behaviour"},
            {"team": away, "type_name": "Clearance"},
        ],
        competition_id=94060,
        **teams,
    )
    run_stats_jobs(db)
    _store_match(
        db,
        94060,
        [lineup_player(*p) for p in (p0, p1, p2)],
        [*_passes(p2, 1), {"team": corrected_away, "type_name": "Clearance"}],
        home=home,
        away=corrected_away,
        home_score=0,
        away_score=0,
    )
    _store_match(
        db,
        94061,
        [lineup_player(*p0), lineup_player(*p1, positions=[])],
        _passes(p0, 2),
        competition_id=94061,
        **teams,
    )
    _store_match(
        db,
        94062,
        [lineup_player(*p3)],
        [*_passes(p3, 1), _shot(p3, 0.2), {**_shot(None, 0.1), "team": away}],
        **teams,
    )
    run_stats_jobs(db)
    return (
        {_player_id(db, p) for p in players},
        {_team_id(db, t) for t in (home, away, corrected_away)},
        [94060, 94061, 94062],
    )


def _delete_rows(
    db: Session, player_ids: set[uuid.UUID], team_ids: set[uuid.UUID]
) -> None:
    """These players' and teams' stats rows only; event counts cascade."""
    for entity, ids in (("player", player_ids), ("team", team_ids)):
        for level in ("career", "competition_season", "match"):
            db.execute(
                text(
                    f"DELETE FROM {entity}_{level}_stats WHERE {entity}_id = ANY(:ids)"
                ),
                {"ids": list(ids)},
            )
    db.commit()


def test_a_full_rebuild_produces_the_same_tables_as_the_incremental_path(
    db: Session,
) -> None:
    player_ids, team_ids, _ = _rebuild_fixture(db)
    incremental = _rows(db, player_ids, team_ids)
    assert incremental["player_match_stats"]
    assert incremental["team_match_stats"]
    assert incremental["team_career_event_count"]

    _delete_rows(db, player_ids, team_ids)
    match_count = db.execute(text("SELECT count(*) FROM soccer_match")).scalar_one()
    assert stats_all()["stats"] == match_count
    run_stats_jobs(db)

    assert _rows(db, player_ids, team_ids) == incremental
    _assert_sums(db)


def test_transform_all_then_stats_produces_the_same_tables(db: Session) -> None:
    """The whole chain again from the raw layer: transform_all, the
    transforms, then the stats jobs they enqueue."""
    player_ids, team_ids, match_ids = _rebuild_fixture(db)
    incremental = _rows(db, player_ids, team_ids)
    _delete_rows(db, player_ids, team_ids)

    transform_all()
    ours = {f"transform:match:statsbomb:{m}" for m in match_ids}
    jobs = db.execute(
        text(
            "SELECT id, queueing_lock, args FROM procrastinate_jobs"
            " WHERE status = 'todo' AND task_name = 'transform'"
        )
    ).all()
    assert ours <= {job.queueing_lock for job in jobs}
    # Other files' raw rows are theirs to transform.
    _finish_jobs(db)
    for job in jobs:
        if job.queueing_lock in ours:
            transform(**job.args)
    run_stats_jobs(db)

    assert _rows(db, player_ids, team_ids) == incremental
    _assert_sums(db)


def test_stats_all_enqueues_a_stats_job_per_match(db: Session) -> None:
    match_id = _store_match(db, 94070, [lineup_player(*_player(70))], [])
    _finish_jobs(db)
    stats_all()
    locks = db.execute(
        text(
            "SELECT queueing_lock FROM procrastinate_jobs"
            " WHERE status = 'todo' AND task_name = 'stats'"
        )
    ).scalars()
    assert f"stats:match:{match_id}" in set(locks)


def test_stats_all_deletes_orphaned_season_and_career_rows(db: Session) -> None:
    """Season and career rows with nothing below them, as a bug or a manual
    delete could leave: stats_all rolls them up too, which deletes them."""
    player = Player(statsbomb_id=94075, name="Orphan")
    db.add(player)
    db.commit()
    season_id = _competition_season_id(db, 94001)
    params = {"p": player.id, "cs": season_id}
    db.execute(
        text("INSERT INTO player_competition_season_stats VALUES (:p, :cs, 3, 270)"),
        params,
    )
    db.execute(
        text(
            "INSERT INTO player_competition_season_event_count"
            " VALUES (:p, :cs, 'Pass', 9)"
        ),
        params,
    )
    db.execute(text("INSERT INTO player_career_stats VALUES (:p, 3, 270)"), params)
    team = create_team(db, "Orphan Team", 94975)
    team_params = {"t": team.id, "cs": season_id}
    db.execute(
        text(
            f"INSERT INTO team_competition_season_stats (team_id,"
            f" competition_season_id, {_TEAM_TOTALS}) VALUES (:t, :cs, 3, 1, 1, 1, 4, 4)"
        ),
        team_params,
    )
    db.execute(
        text(
            "INSERT INTO team_competition_season_event_count"
            " VALUES (:t, :cs, 'Pass', 900)"
        ),
        team_params,
    )
    db.execute(
        text(
            f"INSERT INTO team_career_stats (team_id, {_TEAM_TOTALS})"
            " VALUES (:t, 3, 1, 1, 1, 4, 4)"
        ),
        team_params,
    )
    db.execute(
        text("INSERT INTO team_career_event_count VALUES (:t, 'Pass', 900)"),
        team_params,
    )
    db.commit()

    counts = stats_all()
    assert counts["rollup"] >= 2
    assert counts["rollup_career"] >= 2
    run_stats_jobs(db)
    for table in PLAYER_TABLES:
        assert not db.execute(
            text(f"SELECT 1 FROM {table} WHERE player_id = :p"), params
        ).first(), table
    for table in TEAM_TABLES:
        assert not db.execute(
            text(f"SELECT 1 FROM {table} WHERE team_id = :t"), team_params
        ).first(), table
    _assert_sums(db)


# ── Concurrency ─────────────────────────────────────────────────────────────


def _in_thread(target: Any, *args: Any) -> tuple[threading.Thread, list]:
    errors: list[BaseException] = []

    def run() -> None:
        try:
            target(*args)
        except BaseException as exc:
            errors.append(exc)

    thread = threading.Thread(target=run)
    thread.start()
    return thread, errors


def _join(threads: list[tuple[threading.Thread, list]]) -> None:
    for thread, _ in threads:
        thread.join(timeout=30)
        assert not thread.is_alive(), "a thread is stuck (deadlock?)"
    assert [e for _, errors in threads for e in errors] == []


def _wait_until_blocked_on_an_advisory_lock(db: Session) -> None:
    """Fails unless some session is waiting for an advisory lock within 2 s:
    proof that a job really blocked, rather than ran early or late."""
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        waiting = db.execute(
            text(
                "SELECT count(*) FROM pg_locks"
                " WHERE locktype = 'advisory' AND NOT granted"
            )
        ).scalar_one()
        db.commit()
        if waiting:
            return
        time.sleep(0.02)
    raise AssertionError("nothing waited for an advisory lock")


def test_two_stats_jobs_for_one_team_at_once(db: Session) -> None:
    """Both matches' players and teams overlap. Rollups for their shared
    season keys, a player's and a team's, start while the first stats job is
    uncommitted: they must wait for it, and neither job's rows may be lost
    from the season sums."""
    players = [_player(80), _player(81)]
    home, away = _team(80), _team(81)
    match_ids = [
        _store_match(
            db,
            n,
            [lineup_player(*p) for p in players],
            _passes(players[0], k),
            home=home,
            away=away,
            home_score=k,
            away_score=0,
        )
        for n, k in ((94080, 1), (94081, 2))
    ]
    _finish_jobs(db)
    player_id = _player_id(db, players[0])
    team_id = _team_id(db, home)
    season_id = _competition_season_id(db, 94001)

    first_rebuilt = threading.Event()
    first_committed = threading.Event()

    def first() -> None:
        with Session(engine) as session:
            StatsService(session).rebuild_match(match_ids[0])
            first_rebuilt.set()
            time.sleep(1)  # the others start now, before this commits
            first_committed.set()
            session.commit()

    def second() -> None:
        first_rebuilt.wait(timeout=10)
        stats(str(match_ids[1]))

    def shared_key_rollup(entity: str, entity_id: uuid.UUID) -> None:
        first_rebuilt.wait(timeout=10)
        rollup(entity, str(entity_id), str(season_id))
        assert first_committed.is_set(), f"the {entity} rollup ran before the stats job"

    threads = [
        _in_thread(first),
        _in_thread(second),
        _in_thread(shared_key_rollup, "player", player_id),
        _in_thread(shared_key_rollup, "team", team_id),
    ]
    first_rebuilt.wait(timeout=10)
    _wait_until_blocked_on_an_advisory_lock(db)
    _join(threads)

    run_stats_jobs(db)
    season = db.get(PlayerCompetitionSeasonStats, (player_id, season_id))
    assert season is not None
    assert (season.appearances, season.minutes_played) == (2, 185.0)
    team_season = db.get(TeamCompetitionSeasonStats, (team_id, season_id))
    assert team_season is not None
    assert (team_season.matches_played, team_season.wins, team_season.goals_for) == (
        2,
        2,
        3,
    )
    _assert_sums(db)


@pytest.mark.parametrize("entity", ["player", "team"])
def test_a_waiting_rollup_waits_for_the_stats_job_that_enqueued_it(
    db: Session, entity: str
) -> None:
    """A stats job's enqueue can collapse into a rollup that's already
    waiting. If that rollup starts before the stats job commits, it must wait
    for the commit rather than sum without the new match row."""
    n = 85 if entity == "player" else 87
    player, home = _player(n), _team(n)
    _store_match(db, 94000 + n, [lineup_player(*player)], _passes(player, 1), home=home)
    run_stats_jobs(db)
    entity_id = _player_id(db, player) if entity == "player" else _team_id(db, home)
    season_id = _competition_season_id(db, 94001)
    new_match = _store_match(
        db, 94001 + n, [lineup_player(*player)], _passes(player, 2), home=home
    )
    _finish_jobs(db)
    waiting = JobService(db).enqueue_rollup(entity, entity_id, season_id)
    db.commit()

    enqueued = threading.Event()
    enqueue = JobService.enqueue_rollup
    collapsed: list[bool] = []

    def enqueue_then_hold(self: JobService, *args: Any) -> Any:
        job = enqueue(self, *args)
        collapsed.append(job.id == waiting.id)
        if job.id == waiting.id:
            enqueued.set()
            time.sleep(1)  # the rollup starts now, before the commit
        return job

    with patch.object(JobService, "enqueue_rollup", enqueue_then_hold):
        stats_thread = _in_thread(stats, str(new_match))
        assert enqueued.wait(timeout=10)
        rollup_thread = _in_thread(rollup, entity, str(entity_id), str(season_id))
        _wait_until_blocked_on_an_advisory_lock(db)
        assert rollup_thread[0].is_alive()
        _join([stats_thread, rollup_thread])
    # One player and two teams; only ours collapsed into the waiting job.
    assert sorted(collapsed) == [False, False, True]

    db.expire_all()
    if entity == "player":
        season = db.get(PlayerCompetitionSeasonStats, (entity_id, season_id))
        assert season is not None
        assert season.appearances == 2
    else:
        team_season = db.get(TeamCompetitionSeasonStats, (entity_id, season_id))
        assert team_season is not None
        assert team_season.matches_played == 2
    run_stats_jobs(db)
    _assert_sums(db)


@pytest.mark.parametrize("entity", ["player", "team"])
def test_two_rollups_for_one_entity_in_different_competition_seasons(
    db: Session, entity: str
) -> None:
    """Both rollups enqueue the entity's career rollup. One that starts while
    they're still in flight waits for both, and sums both season rows."""
    n = 90 if entity == "player" else 92
    player, home = _player(n), _team(n)
    _store_match(db, 94000 + n, [lineup_player(*player)], _passes(player, 1), home=home)
    _store_match(
        db,
        94001 + n,
        [lineup_player(*player)],
        _passes(player, 2),
        competition_id=94001 + n,
        home=home,
    )
    # Per-match rows only: run the stats jobs, not the rollups.
    match_ids = (
        db.execute(
            text(
                "SELECT args->>'match_id' FROM procrastinate_jobs"
                " WHERE status = 'todo' AND task_name = 'stats'"
            )
        )
        .scalars()
        .all()
    )
    for match_id in match_ids:
        stats(match_id)
    _finish_jobs(db)
    entity_id = _player_id(db, player) if entity == "player" else _team_id(db, home)
    seasons = [_competition_season_id(db, c) for c in (94001, 94001 + n)]

    # Both season rows written, neither committed. (Held before the enqueue:
    # the second enqueue waits for the first's commit.)
    written = threading.Barrier(3)
    enqueue = JobService.enqueue_rollup_career

    def hold_then_enqueue(self: JobService, *args: Any) -> Any:
        written.wait(timeout=10)
        time.sleep(1)  # the career rollup starts now, before the commits
        return enqueue(self, *args)

    with patch.object(JobService, "enqueue_rollup_career", hold_then_enqueue):
        threads = [
            _in_thread(rollup, entity, str(entity_id), str(season))
            for season in seasons
        ]
        written.wait(timeout=10)
        career_thread = _in_thread(rollup_career, entity, str(entity_id))
        _wait_until_blocked_on_an_advisory_lock(db)
        _join([*threads, career_thread])

    db.expire_all()
    if entity == "player":
        career = db.get(PlayerCareerStats, entity_id)
        assert career is not None
        assert (career.appearances, career.minutes_played) == (2, 185.0)
    else:
        team_career = db.get(TeamCareerStats, entity_id)
        assert team_career is not None
        assert (team_career.matches_played, team_career.goals_for) == (2, 4)
    # The other entity kind's rollups were skipped above: enqueue them again.
    for match_id in match_ids:
        stats(match_id)
    run_stats_jobs(db)
    _assert_sums(db)


def test_two_copies_of_one_stats_job_at_once_give_the_same_rows(
    db: Session,
) -> None:
    """A reclaimed job whose worker is still alive: the match lock makes the
    second copy wait, and it writes the same rows."""
    players = [_player(95), _player(96)]
    teams = (_team(95), _team(96))
    match_id = _store_match(
        db,
        94095,
        [lineup_player(*p) for p in players],
        _passes(players[0], 3),
        home=teams[0],
        away=teams[1],
    )
    run_stats_jobs(db)
    player_ids = {_player_id(db, p) for p in players}
    team_ids = {_team_id(db, t) for t in teams}
    expected = _rows(db, player_ids, team_ids)
    assert expected["team_match_event_count"]

    first_rebuilt = threading.Event()
    release_first = threading.Event()

    def first() -> None:
        with Session(engine) as session:
            StatsService(session).rebuild_match(match_id)
            first_rebuilt.set()
            release_first.wait(timeout=10)
            session.commit()

    first_thread = _in_thread(first)
    assert first_rebuilt.wait(timeout=10)
    second_thread = _in_thread(stats, str(match_id))
    # The second copy waits on the match lock while the first is uncommitted.
    _wait_until_blocked_on_an_advisory_lock(db)
    assert second_thread[0].is_alive()
    release_first.set()
    _join([first_thread, second_thread])

    run_stats_jobs(db)
    assert _rows(db, player_ids, team_ids) == expected
    _assert_sums(db)


# ── Qualifier breakdowns (#166) ─────────────────────────────────────────────


def _breakdown(db: Session, table: str, key: str, entity_id: uuid.UUID) -> dict:
    rows = db.execute(
        text(
            f"SELECT type_name, qualifier, value, count FROM {table}"
            f" WHERE {key} = :e AND qualifier <> ''"
        ),
        {"e": entity_id},
    ).all()
    return {(t, q, v): n for t, q, v, n in rows}


def test_counts_by_qualifier_value_for_players_and_teams(db: Session) -> None:
    """Each qualifier value set on an event is counted under its type, flags
    only when true; season and career rows sum them like the type totals."""
    home = _team(160)
    player = _player(160)
    incomplete = {"outcome": {"id": 9, "name": "Incomplete"}}
    match_id = _store_match(
        db,
        94160,
        [lineup_player(*player)],
        [
            {"player": player, "pass": {**incomplete, "cross": True}},
            {"player": player, "pass": incomplete, "under_pressure": True},
            {"player": player, "pass": {"cross": False}},
            {
                "player": player,
                "type_name": "Shot",
                "shot": {"outcome": {"id": 97, "name": "Goal"}},
            },
            # A shootout kick isn't counted, its qualifiers neither.
            {
                "player": player,
                "type_name": "Shot",
                "period": 5,
                "shot": {"outcome": {"id": 97, "name": "Goal"}},
            },
        ],
        competition_id=94160,
        home=home,
    )
    run_stats_jobs(db)

    expected = {
        ("Pass", "pass_outcome", "Incomplete"): 2,
        ("Pass", "pass_cross", "true"): 1,
        ("Pass", "under_pressure", "true"): 1,
        ("Shot", "shot_outcome", "Goal"): 1,
    }
    player_id = _player_id(db, player)
    assert (
        _breakdown(db, "player_match_event_count", "player_id", player_id) == expected
    )
    assert _match_counts(db, match_id) == {player_id: {"Pass": 3, "Shot": 1}}
    assert (
        _breakdown(db, "player_career_event_count", "player_id", player_id) == expected
    )
    team_id = _team_id(db, home)
    assert _breakdown(db, "team_career_event_count", "team_id", team_id) == expected

    expected_stats = {
        "passes": 3,
        "passes_completed": 1,
        "crosses": 1,
        "shots": 1,
        "shots_on_target": 1,
        "goals": 1,
    }
    event_count_keys = [rule.stat_key for rule in COUNT_RULES]
    for table, key, entity_id in (
        ("player_match_stat_value", "player_id", player_id),
        ("team_career_stat_value", "team_id", team_id),
    ):
        stored = dict(
            db.execute(
                text(
                    f"SELECT stat_key, total FROM {table}"
                    f" WHERE {key} = :e AND stat_key = ANY(:keys)"
                ),
                {"e": entity_id, "keys": event_count_keys},
            ).all()
        )
        assert stored == expected_stats, table
    _assert_sums(db)


def test_every_promoted_event_qualifier_is_counted() -> None:
    """A qualifier column added to the transform is counted too, or the
    breakdowns silently miss it."""
    numeric = {"shot_statsbomb_xg", "pass_length", "pass_angle"}
    assert set(EVENT_QUALIFIERS) | set(EVENT_FLAGS) == (
        set(PROMOTED_EVENT_FIELDS) - numeric
    ) | {"under_pressure"}
    assert not set(EVENT_QUALIFIERS) & set(EVENT_FLAGS)


def test_aerial_duels_ball_recoveries_and_crosses_completed(db: Session) -> None:
    home = _team(165)
    player = _player(165)
    incomplete = {"outcome": {"id": 9, "name": "Incomplete"}}
    lineup = [lineup_player(*player)]
    events = [
        {"player": player, "pass": {"cross": True}},
        {"player": player, "pass": {"cross": True, **incomplete}},
        {"player": player, "pass": {"aerial_won": True}},
        {
            "player": player,
            "type_name": "Duel",
            "duel": {"type": {"id": 10, "name": "Aerial Lost"}},
        },
        {"player": player, "type_name": "Ball Recovery"},
        {
            "player": player,
            "type_name": "Ball Recovery",
            "ball_recovery": {"recovery_failure": True},
        },
        # Shootout cross must be excluded.
        {"player": player, "period": 5, "pass": {"cross": True}},
    ]
    _store_match(db, 94165, lineup, events, competition_id=94165, home=home)
    run_stats_jobs(db)

    player_id = _player_id(db, player)
    team_id = _team_id(db, home)
    for table, key, entity_id in (
        ("player_match_stat_value", "player_id", player_id),
        ("player_competition_season_stat_value", "player_id", player_id),
        ("player_career_stat_value", "player_id", player_id),
        ("team_match_stat_value", "team_id", team_id),
        ("team_competition_season_stat_value", "team_id", team_id),
        ("team_career_stat_value", "team_id", team_id),
    ):
        stored = _stat_map(db, table, key, entity_id)
        assert stored["crosses"] == 2, table
        assert stored["aerial_duels"] == 2, table
        assert stored["aerial_duels_won"] == 1, table
        assert stored["ball_recoveries"] == 1, table
        assert stored["crosses_completed"] == 1.0, table
    _assert_sums(db)

    _store_match(db, 94165, [], [], competition_id=94165, home=home)
    run_stats_jobs(db)
    for table in (
        "player_match_stat_value",
        "player_competition_season_stat_value",
        "player_career_stat_value",
    ):
        assert not db.execute(
            text(f"SELECT 1 FROM {table} WHERE player_id = :p"), {"p": player_id}
        ).first(), table
    _assert_sums(db)


def _stat_map(
    db: Session, table: str, key: str, entity_id: uuid.UUID
) -> dict[str, float]:
    return dict(
        db.execute(
            text(f"SELECT stat_key, total FROM {table} WHERE {key} = :e"),
            {"e": entity_id},
        ).all()
    )


def test_pass_progression_entries_deep_completions_and_received(db: Session) -> None:
    home = _team(170)
    passer, receiver = _player(170), _player(171)
    incomplete = {"outcome": {"id": 9, "name": "Incomplete"}}
    events = [
        # Progressive open-play pass into final third: (60,40) -> (85,40), d_start=60, d_end=35 (+25)
        {
            "player": passer,
            "location": [60.0, 40.0],
            "pass": {
                "end_location": [85.0, 40.0],
                "recipient": {"id": receiver[0], "name": receiver[1]},
            },
        },
        # Pass into penalty area from outside, <10 yds closer (100,40)->(105,40), deep completion (+5)
        {
            "player": passer,
            "location": [100.0, 40.0],
            "pass": {
                "end_location": [105.0, 40.0],
                "recipient": {"id": receiver[0], "name": receiver[1]},
            },
        },
        # Cross into box: progressive & box entry, NOT a deep completion (100,10)->(110,40)
        {
            "player": passer,
            "location": [100.0, 10.0],
            "pass": {
                "end_location": [110.0, 40.0],
                "cross": True,
                "recipient": {"id": receiver[0], "name": receiver[1]},
            },
        },
        # Defensive 40% pass (x=40 -> 60): adds progressive pass distance (+20), NOT progressive pass
        {
            "player": passer,
            "location": [40.0, 40.0],
            "pass": {
                "end_location": [60.0, 40.0],
                "recipient": {"id": receiver[0], "name": receiver[1]},
            },
        },
        # Backward pass (70,40)->(55,40): adds 0 to progressive pass distance
        {
            "player": passer,
            "location": [70.0, 40.0],
            "pass": {
                "end_location": [55.0, 40.0],
                "recipient": {"id": receiver[0], "name": receiver[1]},
            },
        },
        # Set piece corner into box: excluded from progressive/entries/deep/received, adds pass distance
        {
            "player": passer,
            "location": [120.0, 0.0],
            "pass": {
                "end_location": [110.0, 40.0],
                "type": {"id": 61, "name": "Corner"},
                "recipient": {"id": receiver[0], "name": receiver[1]},
            },
        },
        # Incomplete pass: excluded from everything
        {
            "player": passer,
            "location": [60.0, 40.0],
            "pass": {"end_location": [110.0, 40.0], **incomplete},
        },
        # Period 5 shootout pass: excluded
        {
            "player": passer,
            "period": 5,
            "location": [60.0, 40.0],
            "pass": {
                "end_location": [110.0, 40.0],
                "recipient": {"id": receiver[0], "name": receiver[1]},
            },
        },
    ]
    _store_match(
        db,
        94170,
        [lineup_player(*passer), lineup_player(*receiver)],
        events,
        competition_id=94170,
        home=home,
    )
    run_stats_jobs(db)

    passer_id = _player_id(db, passer)
    receiver_id = _player_id(db, receiver)
    team_id = _team_id(db, home)

    pm = _stat_map(db, "player_match_stat_value", "player_id", passer_id)
    assert pm["progressive_passes"] == 3.0
    assert pm["passes_into_final_third"] == 1.0
    assert pm["passes_into_penalty_area"] == 2.0
    assert pm["deep_completions"] == 1.0
    expected_dist = (
        25.0 + 5.0 + ((20.0**2 + 30.0**2) ** 0.5 - 10.0) + 20.0 + 0.0 + (40.0 - 10.0)
    )
    assert pm["progressive_pass_distance"] == pytest.approx(expected_dist, abs=1e-4)
    assert "progressive_passes_received" not in pm

    rm = _stat_map(db, "player_match_stat_value", "player_id", receiver_id)
    assert rm["progressive_passes_received"] == 3.0

    tm = _stat_map(db, "team_match_stat_value", "team_id", team_id)
    assert tm["progressive_passes"] == 3.0
    assert "progressive_passes_received" not in tm
    _assert_sums(db)


def test_carry_progression_and_entries(db: Session) -> None:
    home = _team(172)
    carrier = _player(172)
    events = [
        # Progressive carry into final third: (65,40)->(85,40), +20
        {
            "player": carrier,
            "type_name": "Carry",
            "location": [65.0, 40.0],
            "carry": {"end_location": [85.0, 40.0]},
        },
        # Carry into box from outside (<10 yds closer): (100,40)->(105,40), +5
        {
            "player": carrier,
            "type_name": "Carry",
            "location": [100.0, 40.0],
            "carry": {"end_location": [105.0, 40.0]},
        },
        # Carry staying inside box: (104,40)->(115,40), +11 (progressive, NOT a box entry)
        {
            "player": carrier,
            "type_name": "Carry",
            "location": [104.0, 40.0],
            "carry": {"end_location": [115.0, 40.0]},
        },
        # Backward carry: (80,40)->(65,40), adds 0 distance
        {
            "player": carrier,
            "type_name": "Carry",
            "location": [80.0, 40.0],
            "carry": {"end_location": [65.0, 40.0]},
        },
    ]
    _store_match(
        db, 94172, [lineup_player(*carrier)], events, competition_id=94172, home=home
    )
    run_stats_jobs(db)

    pm = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, carrier))
    assert pm["progressive_carries"] == 3.0
    assert pm["progressive_carry_distance"] == pytest.approx(36.0, abs=1e-4)
    assert pm["carries_into_final_third"] == 1.0
    assert pm["carries_into_penalty_area"] == 1.0
    _assert_sums(db)


def test_touches_collapse_consecutive_same_player_zone_events(db: Session) -> None:
    home, away = _team(173), _team(174)
    p1, opp = _player(173), _player(174)
    events = [
        # Ball Receipt* -> Pressure (opp, ignored) -> Carry -> Shot in box = 1 Att 3rd, 1 Att Pen
        {
            "player": p1,
            "type_name": "Ball Receipt*",
            "possession": 1,
            "location": [108.0, 40.0],
        },
        {
            "player": opp,
            "team": away,
            "type_name": "Pressure",
            "possession": 1,
            "location": [109.0, 41.0],
        },
        {
            "player": p1,
            "type_name": "Carry",
            "possession": 1,
            "location": [108.0, 40.0],
            "carry": {"end_location": [110.0, 40.0]},
        },
        {
            "player": p1,
            "type_name": "Shot",
            "possession": 1,
            "location": [110.0, 40.0],
        },
        # Receive in Mid 3rd then Pass in Att 3rd = +1 Mid 3rd, +1 Att 3rd
        {
            "player": p1,
            "type_name": "Ball Receipt*",
            "possession": 2,
            "location": [70.0, 40.0],
        },
        {
            "player": p1,
            "type_name": "Pass",
            "possession": 2,
            "location": [85.0, 40.0],
            "pass": {"end_location": [95.0, 40.0]},
        },
        # Def 3rd clearance = +1 Def 3rd
        {
            "player": p1,
            "type_name": "Clearance",
            "possession": 3,
            "location": [20.0, 40.0],
        },
        # Incomplete receipt & failed ball recovery excluded
        {
            "player": p1,
            "type_name": "Ball Receipt*",
            "possession": 4,
            "location": [15.0, 40.0],
            "ball_receipt": {"outcome": {"id": 9, "name": "Incomplete"}},
        },
        {
            "player": p1,
            "type_name": "Ball Recovery",
            "possession": 4,
            "location": [15.0, 40.0],
            "ball_recovery": {"recovery_failure": True},
        },
    ]
    _store_match(
        db,
        94173,
        [lineup_player(*p1)],
        events,
        competition_id=94173,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    pm = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, p1))
    assert pm["touches_def_3rd"] == 1.0
    assert pm["touches_mid_3rd"] == 1.0
    assert pm["touches_att_3rd"] == 2.0
    assert pm["touches_att_pen"] == 1.0
    _assert_sums(db)


def test_field_tilt_sums_across_matches_including_zero_side(db: Session) -> None:
    home, away = _team(175), _team(176)
    p1 = _player(175)
    # Match 1: home has 3 final-third passes, away has 1
    _store_match(
        db,
        94175,
        [lineup_player(*p1)],
        [
            {"player": p1, "team": home, "location": [80.0, 40.0]},
            {"player": p1, "team": home, "location": [90.0, 40.0]},
            {"player": p1, "team": home, "location": [100.0, 40.0]},
            {"team": away, "location": [85.0, 40.0]},
            # Own-half pass ignored
            {"player": p1, "team": home, "location": [50.0, 40.0]},
        ],
        competition_id=94175,
        home=home,
        away=away,
    )
    # Match 2: home has 2 final-third passes, away has 0 (still gets denominator!)
    _store_match(
        db,
        94176,
        [lineup_player(*p1)],
        [
            {"player": p1, "team": home, "location": [82.0, 40.0]},
            {"player": p1, "team": home, "location": [92.0, 40.0]},
        ],
        competition_id=94175,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    home_id, away_id = _team_id(db, home), _team_id(db, away)
    hm = _stat_map(db, "team_career_stat_value", "team_id", home_id)
    am = _stat_map(db, "team_career_stat_value", "team_id", away_id)
    assert hm["final_third_passes"] == 5.0
    assert hm["_final_third_passes_total"] == 6.0
    assert am["final_third_passes"] == 1.0
    assert am["_final_third_passes_total"] == 6.0
    _assert_sums(db)


def test_opponents_bypassed_from_frame360(db: Session) -> None:
    home, away = _team(177), _team(178)
    passer = _player(177)
    events = [
        event_payload(
            1,
            event_id="94177-ev-1",
            type_name="Pass",
            team=home,
            player=passer,
            location=[50.0, 40.0],
            **{"pass": {"end_location": [80.0, 40.0]}},
        ),
        event_payload(
            2,
            event_id="94177-ev-2",
            type_name="Carry",
            team=home,
            player=passer,
            location=[80.0, 40.0],
            carry={"end_location": [95.0, 40.0]},
        ),
        # Backward pass: ignored
        event_payload(
            3,
            event_id="94177-ev-3",
            type_name="Pass",
            team=home,
            player=passer,
            location=[90.0, 40.0],
            **{"pass": {"end_location": [70.0, 40.0]}},
        ),
        # Incomplete pass: ignored
        event_payload(
            4,
            event_id="94177-ev-4",
            type_name="Pass",
            team=home,
            player=passer,
            location=[50.0, 40.0],
            **{
                "pass": {
                    "end_location": [80.0, 40.0],
                    "outcome": {"id": 9, "name": "Incomplete"},
                }
            },
        ),
        event_payload(5, type_name="Half End", team=home, **FINAL),
    ]
    frames = [
        {
            "event_uuid": "94177-ev-1",
            "visible_area": [],
            "freeze_frame": [
                {"teammate": False, "location": [60.0, 35.0]},  # bypassed
                {"teammate": False, "location": [80.0, 45.0]},  # bypassed (<= end_x)
                {"teammate": False, "location": [50.0, 40.0]},  # NOT (> start_x)
                {"teammate": False, "location": [85.0, 40.0]},  # NOT (ahead of end)
                {"teammate": True, "location": [65.0, 40.0]},  # teammate ignored
            ],
        },
        {
            "event_uuid": "94177-ev-2",
            "visible_area": [],
            "freeze_frame": [
                {"teammate": False, "location": [88.0, 40.0]},  # bypassed
            ],
        },
        {
            "event_uuid": "94177-ev-3",
            "visible_area": [],
            "freeze_frame": [{"teammate": False, "location": [80.0, 40.0]}],
        },
        {
            "event_uuid": "94177-ev-4",
            "visible_area": [],
            "freeze_frame": [{"teammate": False, "location": [65.0, 40.0]}],
        },
    ]
    store_and_transform(
        db,
        94177,
        matches=match_payload(
            94177, competition_id=94177, season_id=94177, home=home, away=away
        ),
        events=events_payload(*events),
        lineups=lineups_payload((home, [lineup_player(*passer)])),
        frames=frames,
    )
    run_stats_jobs(db)

    pm = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, passer))
    tm = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, home))
    assert pm["opponents_bypassed"] == 3.0
    assert tm["opponents_bypassed"] == 3.0
    _assert_sums(db)


def test_chance_creation_finishing_and_creative_passing(db: Session) -> None:
    home = _team(180)
    creator, scorer = _player(180), _player(181)
    events = [
        # Pass assisting open-play big chance goal (distance = 10)
        {
            "event_id": "94180-kp-1",
            "player": creator,
            "type_name": "Pass",
            "location": [95.0, 40.0],
            "pass": {
                "end_location": [110.0, 40.0],
                "through_ball": True,
                "cut_back": True,
                "switch": True,
                "assisted_shot_id": "94180-sh-1",
                "shot_assist": True,
            },
        },
        {
            "event_id": "94180-sh-1",
            "player": scorer,
            "type_name": "Shot",
            "location": [110.0, 40.0],
            "play_pattern": {"id": 1, "name": "Regular Play"},
            "shot": {
                "statsbomb_xg": 0.4,
                "type": {"id": 87, "name": "Open Play"},
                "outcome": {"id": 97, "name": "Goal"},
                "key_pass_id": "94180-kp-1",
            },
        },
        # Direct free-kick shot (set piece, not big chance, distance = 25)
        {
            "event_id": "94180-sh-2",
            "player": scorer,
            "type_name": "Shot",
            "location": [95.0, 40.0],
            "play_pattern": {"id": 1, "name": "Regular Play"},
            "shot": {
                "statsbomb_xg": 0.05,
                "type": {"id": 62, "name": "Free Kick"},
                "outcome": {"id": 98, "name": "Off T"},
            },
        },
        # Corner-pattern shot assisted by creator (one-on-one = big chance created, distance = 15)
        {
            "event_id": "94180-kp-2",
            "player": creator,
            "type_name": "Pass",
            "location": [120.0, 0.0],
            "pass": {
                "end_location": [105.0, 40.0],
                "assisted_shot_id": "94180-sh-3",
                "shot_assist": True,
            },
        },
        {
            "event_id": "94180-sh-3",
            "player": scorer,
            "type_name": "Shot",
            "location": [105.0, 40.0],
            "play_pattern": {"id": 2, "name": "From Corner"},
            "shot": {
                "statsbomb_xg": 0.15,
                "one_on_one": True,
                "type": {"id": 87, "name": "Open Play"},
                "outcome": {"id": 100, "name": "Saved"},
                "key_pass_id": "94180-kp-2",
            },
        },
        # Penalty scored & penalty missed (excluded from npG, npxG, _np_shots, distance, big chances)
        {
            "event_id": "94180-sh-4",
            "player": scorer,
            "type_name": "Shot",
            "location": [108.0, 40.0],
            "shot": {
                "statsbomb_xg": 0.78,
                "type": {"id": 88, "name": "Penalty"},
                "outcome": {"id": 97, "name": "Goal"},
            },
        },
        {
            "event_id": "94180-sh-5",
            "player": scorer,
            "type_name": "Shot",
            "location": [108.0, 40.0],
            "shot": {
                "statsbomb_xg": 0.78,
                "type": {"id": 88, "name": "Penalty"},
                "outcome": {"id": 98, "name": "Off T"},
            },
        },
        # Period 5 shootout shot: excluded
        {
            "event_id": "94180-sh-6",
            "player": scorer,
            "type_name": "Shot",
            "period": 5,
            "location": [108.0, 40.0],
            "shot": {
                "statsbomb_xg": 0.78,
                "type": {"id": 88, "name": "Penalty"},
                "outcome": {"id": 97, "name": "Goal"},
            },
        },
    ]
    _store_match(
        db,
        94180,
        [lineup_player(*creator), lineup_player(*scorer)],
        events,
        competition_id=94180,
        home=home,
    )
    run_stats_jobs(db)

    creator_id = _player_id(db, creator)
    scorer_id = _player_id(db, scorer)
    cm = _stat_map(db, "player_match_stat_value", "player_id", creator_id)
    sm = _stat_map(db, "player_match_stat_value", "player_id", scorer_id)
    assert cm["xag"] == pytest.approx(0.55, abs=1e-6)
    assert cm["big_chances_created"] == 2.0
    assert sm["non_penalty_goals"] == 1.0
    assert sm["npxg"] == pytest.approx(0.6, abs=1e-6)
    assert sm["_np_shots"] == 3.0
    assert sm["big_chances"] == 2.0
    assert sm["penalties"] == 2.0
    assert sm["penalties_scored"] == 1.0
    assert sm["open_play_shots"] == 1.0
    assert sm["open_play_xg"] == pytest.approx(0.4, abs=1e-6)
    assert sm["set_piece_shots"] == 2.0
    assert sm["set_piece_xg"] == pytest.approx(0.2, abs=1e-6)
    assert sm["_shot_distance_sum"] == pytest.approx(50.0, abs=1e-4)
    assert sm["_shot_distance_count"] == 3.0

    assert cm["through_balls"] == 1
    assert cm["cutbacks"] == 1
    assert cm["switches"] == 1
    _assert_sums(db)


def test_shot_and_goal_creating_actions(db: Session) -> None:
    home, away = _team(181), _team(182)
    p1, p2, p3, opp = _player(182), _player(183), _player(184), _player(185)
    events = [
        # Possession 1 (goal): Pass1 -> Receipt -> 1yd Carry (ignored) -> Pass2 -> 6yd Carry -> Shot (Goal)
        {"player": p1, "possession": 1, "type_name": "Pass"},
        {"player": p2, "possession": 1, "type_name": "Ball Receipt*"},
        {
            "player": p2,
            "possession": 1,
            "type_name": "Carry",
            "location": [80.0, 40.0],
            "carry": {"end_location": [81.0, 40.0]},
        },
        {"player": p2, "possession": 1, "type_name": "Pass"},
        {
            "player": p3,
            "possession": 1,
            "type_name": "Carry",
            "location": [90.0, 40.0],
            "carry": {"end_location": [96.0, 40.0]},
        },
        {
            "player": p3,
            "possession": 1,
            "type_name": "Shot",
            "shot": {"outcome": {"id": 97, "name": "Goal"}},
        },
        # Possession 2 (non-goal rebound shot): Foul Won -> Dribble Complete -> Shot1 -> opp event -> Shot2
        {"player": p1, "possession": 2, "type_name": "Foul Won"},
        {
            "player": p1,
            "possession": 2,
            "type_name": "Dribble",
            "dribble": {"outcome": {"id": 8, "name": "Complete"}},
        },
        {"player": p1, "possession": 2, "type_name": "Shot"},
        {"player": opp, "team": away, "possession": 2, "type_name": "Pass"},
        {"player": p2, "possession": 2, "type_name": "Shot"},
    ]
    _store_match(
        db,
        94181,
        [lineup_player(*p1), lineup_player(*p2), lineup_player(*p3)],
        events,
        competition_id=94181,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    m1 = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, p1))
    m2 = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, p2))
    m3 = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, p3))
    # p1: Foul Won (SCA for Shot1) + Dribble (SCA for Shot1 & Shot2) + Shot1 (rebound SCA for Shot2) = 4 SCA, 0 GCA
    assert m1["sca"] == 4.0
    assert "gca" not in m1
    # p2: Pass2 (SCA+GCA for Goal)
    assert m2["sca"] == 1.0
    assert m2["gca"] == 1.0
    # p3: 6yd Carry (SCA+GCA for Goal)
    assert m3["sca"] == 1.0
    assert m3["gca"] == 1.0
    _assert_sums(db)


def test_passing_profile_and_turnovers(db: Session) -> None:
    home, away = _team(185), _team(186)
    passer = _player(186)
    incomplete = {"outcome": {"id": 9, "name": "Incomplete"}}
    events = [
        {
            "player": passer,
            "type_name": "Pass",
            "under_pressure": True,
            "pass": {"length": 10.0},
        },
        {
            "player": passer,
            "type_name": "Pass",
            "pass": {"length": 14.9, **incomplete},
        },
        {
            "player": passer,
            "type_name": "Pass",
            "pass": {"length": 15.0},
        },
        {
            "player": passer,
            "type_name": "Pass",
            "under_pressure": True,
            "pass": {"length": 30.0},
        },
        {
            "player": passer,
            "type_name": "Pass",
            "under_pressure": True,
            "pass": {"length": 30.1, **incomplete},
        },
        {
            "player": passer,
            "type_name": "Pass",
            "pass": {},
        },
        {
            "player": passer,
            "type_name": "Pass",
            "period": 5,
            "under_pressure": True,
            "pass": {"length": 10.0},
        },
        {"player": passer, "type_name": "Dispossessed"},
        {"player": passer, "type_name": "Miscontrol"},
        {
            "player": passer,
            "type_name": "Dribble",
            "dribble": {"outcome": {"id": 9, "name": "Incomplete"}},
        },
        {
            "player": passer,
            "type_name": "Dribble",
            "dribble": {"outcome": {"id": 8, "name": "Complete"}},
        },
    ]
    _store_match(
        db,
        94185,
        [lineup_player(*passer)],
        events,
        competition_id=94185,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    passer_id = _player_id(db, passer)
    home_id = _team_id(db, home)
    for table, col_name, entity_id in (
        ("player_match_stat_value", "player_id", passer_id),
        ("team_match_stat_value", "team_id", home_id),
    ):
        stat_values = _stat_map(db, table, col_name, entity_id)
        assert stat_values["short_passes"] == 2.0
        assert stat_values["short_passes_completed"] == 1.0
        assert stat_values["medium_passes"] == 2.0
        assert stat_values["medium_passes_completed"] == 2.0
        assert stat_values["long_passes"] == 1.0
        assert "long_passes_completed" not in stat_values
        assert stat_values["passes_under_pressure"] == 3.0
        assert stat_values["passes_under_pressure_completed"] == 2.0

    player_stats = _stat_map(db, "player_match_stat_value", "player_id", passer_id)
    assert player_stats["dispossessed"] == 1
    assert player_stats["miscontrols"] == 1
    assert player_stats["turnovers"] == 3
    _assert_sums(db)


def test_possession_buildup_and_directness(db: Session) -> None:
    home, away = _team(187), _team(188)
    p1 = _player(187)
    home_ref = {"id": home[0], "name": home[1]}
    away_ref = {"id": away[0], "name": away[1]}

    match_1_id = _store_match(
        db,
        94186,
        [lineup_player(*p1)],
        [
            {
                "type_name": "Pressure",
                "team": away,
                "possession": 1,
                "possession_team": home_ref,
                "location": [99.0, 40.0],
                "minute": 0,
                "second": 0,
                "duration": 0.0,
            },
            {
                "player": p1,
                "type_name": "Pass",
                "team": home,
                "possession": 1,
                "possession_team": home_ref,
                "location": [20.0, 40.0],
                "pass": {"end_location": [40.0, 40.0]},
                "minute": 0,
                "second": 1,
                "duration": 2.0,
            },
            {
                "player": p1,
                "type_name": "Pass",
                "team": home,
                "possession": 1,
                "possession_team": home_ref,
                "location": [40.0, 40.0],
                "pass": {"end_location": [70.0, 40.0]},
                "minute": 0,
                "second": 5,
                "duration": 3.0,
            },
            {
                "type_name": "Pressure",
                "team": away,
                "possession": 1,
                "possession_team": home_ref,
                "location": [5.0, 40.0],
                "minute": 0,
                "second": 8,
                "duration": 2.0,
            },
            {
                "type_name": "Half End",
                "team": home,
                "possession": 1,
                "possession_team": home_ref,
                "minute": 45,
                "second": 0,
                "duration": 0.0,
            },
            {
                "type_name": "Pass",
                "team": away,
                "possession": 2,
                "possession_team": away_ref,
                "location": [80.0, 40.0],
                "pass": {"end_location": [60.0, 40.0]},
                "minute": 1,
                "second": 0,
                "duration": 5.0,
            },
            {
                "type_name": "Pressure",
                "team": away,
                "possession": 3,
                "possession_team": home_ref,
                "location": [50.0, 40.0],
                "minute": 2,
                "second": 0,
                "duration": 10.0,
            },
            {
                "type_name": "Pass",
                "team": home,
                "period": 5,
                "possession": 4,
                "possession_team": home_ref,
                "location": [20.0, 40.0],
                "pass": {"end_location": [100.0, 40.0]},
                "minute": 120,
                "second": 0,
                "duration": 10.0,
            },
        ],
        competition_id=94186,
        home=home,
        away=away,
        final=False,
    )
    match_2_id = _store_match(
        db,
        94187,
        [lineup_player(*p1)],
        [
            {
                "player": p1,
                "type_name": "Pass",
                "team": home,
                "possession": 1,
                "possession_team": home_ref,
                "location": [30.0, 40.0],
                "pass": {"end_location": [40.0, 40.0]},
                "minute": 0,
                "second": 0,
                "duration": 5.0,
            },
        ],
        competition_id=94186,
        home=home,
        away=away,
        final=False,
    )
    run_stats_jobs(db)

    home_id, away_id = _team_id(db, home), _team_id(db, away)

    def match_stat_values(team_id: uuid.UUID, m_id: uuid.UUID) -> dict[str, float]:
        return dict(
            db.execute(
                text(
                    "SELECT stat_key, total FROM team_match_stat_value"
                    " WHERE team_id = :t AND match_id = :m"
                ),
                {"t": team_id, "m": m_id},
            ).all()
        )

    hm1 = match_stat_values(home_id, match_1_id)
    assert hm1["_possession_seconds"] == pytest.approx(10.0)
    assert hm1["_match_possession_seconds"] == pytest.approx(15.0)
    assert hm1["_possessions"] == 1.0
    assert hm1["_possession_passes"] == 2.0
    assert hm1["_direct_forward_yards"] == pytest.approx(50.0)
    assert hm1["_direct_seconds"] == pytest.approx(10.0)

    am1 = match_stat_values(away_id, match_1_id)
    assert am1["_possession_seconds"] == pytest.approx(5.0)
    assert am1["_match_possession_seconds"] == pytest.approx(15.0)
    assert am1["_possessions"] == 1.0
    assert am1["_possession_passes"] == 1.0
    assert "_direct_forward_yards" not in am1
    assert am1["_direct_seconds"] == pytest.approx(5.0)

    am2 = match_stat_values(away_id, match_2_id)
    assert "_possession_seconds" not in am2
    assert am2["_match_possession_seconds"] == pytest.approx(5.0)
    assert "_possessions" not in am2

    h_career = _stat_map(db, "team_career_stat_value", "team_id", home_id)
    assert h_career["_possession_seconds"] == pytest.approx(15.0)
    assert h_career["_match_possession_seconds"] == pytest.approx(20.0)
    assert h_career["_possessions"] == 2.0
    assert h_career["_possession_passes"] == 3.0
    assert h_career["_direct_forward_yards"] == pytest.approx(60.0)
    assert h_career["_direct_seconds"] == pytest.approx(15.0)

    a_career = _stat_map(db, "team_career_stat_value", "team_id", away_id)
    assert a_career["_possession_seconds"] == pytest.approx(5.0)
    assert a_career["_match_possession_seconds"] == pytest.approx(20.0)
    assert a_career["_possessions"] == 1.0
    assert a_career["_possession_passes"] == 1.0
    _assert_sums(db)


def test_ppda_is_team_only_with_zone_and_action_filters(db: Session) -> None:
    home, away = _team(200), _team(201)
    p_home, p_away = _player(200), _player(201)
    events = [
        {"player": p_home, "team": home, "type_name": "Pass", "location": [30.0, 40.0]},
        {"player": p_home, "team": home, "type_name": "Pass", "location": [71.9, 40.0]},
        {"player": p_home, "team": home, "type_name": "Pass", "location": [72.0, 40.0]},
        {
            "player": p_home,
            "team": home,
            "type_name": "Pass",
            "location": [40.0, 40.0],
            "pass": {"outcome": {"id": 9, "name": "Incomplete"}},
        },
        {
            "player": p_away,
            "team": away,
            "type_name": "Duel",
            "location": [48.0, 40.0],
            "duel": {
                "type": {"id": 11, "name": "Tackle"},
                "outcome": {"id": 4, "name": "Won"},
            },
        },
        {
            "player": p_away,
            "team": away,
            "type_name": "Interception",
            "location": [60.0, 40.0],
            "interception": {"outcome": {"id": 4, "name": "Won"}},
        },
        {
            "player": p_away,
            "team": away,
            "type_name": "Foul Committed",
            "location": [50.0, 40.0],
        },
        {
            "player": p_away,
            "team": away,
            "type_name": "Dribbled Past",
            "location": [55.0, 40.0],
        },
        {
            "player": p_away,
            "team": away,
            "type_name": "Duel",
            "location": [47.9, 40.0],
            "duel": {
                "type": {"id": 11, "name": "Tackle"},
                "outcome": {"id": 4, "name": "Won"},
            },
        },
        {
            "player": p_away,
            "team": away,
            "type_name": "Duel",
            "location": [70.0, 40.0],
            "duel": {"type": {"id": 10, "name": "Aerial Lost"}},
        },
        {
            "player": p_away,
            "team": away,
            "type_name": "Pressure",
            "location": [80.0, 40.0],
        },
    ]
    _store_match(
        db,
        94200,
        [lineup_player(*p_home), lineup_player(*p_away)],
        events,
        competition_id=94200,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    away_stats = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, away))
    home_stats = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, home))
    player_stats = _stat_map(
        db, "player_match_stat_value", "player_id", _player_id(db, p_away)
    )
    assert away_stats["_ppda_opp_passes"] == 2.0
    assert away_stats["_ppda_def_actions"] == 4.0
    assert "_ppda_opp_passes" not in home_stats
    assert "_ppda_def_actions" not in home_stats
    assert "_ppda_opp_passes" not in player_stats
    assert "_ppda_def_actions" not in player_stats
    _assert_sums(db)


def test_pressure_and_counterpress_regains(db: Session) -> None:
    home, away = _team(202), _team(203)
    p1 = _player(202)
    events = [
        # Regained in 5s by play event (counterpress=True) -> both counts
        {
            "player": p1,
            "team": home,
            "type_name": "Pressure",
            "period": 1,
            "minute": 1,
            "second": 10,
            "counterpress": True,
            "possession_team": {"id": away[0], "name": away[1]},
        },
        {
            "player": p1,
            "team": home,
            "type_name": "Ball Recovery",
            "period": 1,
            "minute": 1,
            "second": 15,
            "possession_team": {"id": home[0], "name": home[1]},
        },
        # Regained in 6s -> excluded
        {
            "player": p1,
            "team": home,
            "type_name": "Pressure",
            "period": 1,
            "minute": 2,
            "second": 0,
            "possession_team": {"id": away[0], "name": away[1]},
        },
        {
            "player": p1,
            "team": home,
            "type_name": "Pass",
            "period": 1,
            "minute": 2,
            "second": 6,
            "possession_team": {"id": home[0], "name": home[1]},
        },
        # Only non-play event within 5s -> excluded
        {
            "player": p1,
            "team": home,
            "type_name": "Pressure",
            "period": 1,
            "minute": 3,
            "second": 0,
            "possession_team": {"id": away[0], "name": away[1]},
        },
        {
            "team": home,
            "type_name": "Substitution",
            "period": 1,
            "minute": 3,
            "second": 2,
            "possession_team": {"id": home[0], "name": home[1]},
        },
        # Non-counterpress regained in 2s -> Pressure regains only
        {
            "player": p1,
            "team": home,
            "type_name": "Pressure",
            "period": 1,
            "minute": 4,
            "second": 0,
            "possession_team": {"id": away[0], "name": away[1]},
        },
        {
            "player": p1,
            "team": home,
            "type_name": "Interception",
            "period": 1,
            "minute": 4,
            "second": 2,
            "possession_team": {"id": home[0], "name": home[1]},
        },
        # Next period within clock delta -> excluded
        {
            "player": p1,
            "team": home,
            "type_name": "Pressure",
            "period": 1,
            "minute": 45,
            "second": 0,
            "possession_team": {"id": away[0], "name": away[1]},
        },
        {
            "player": p1,
            "team": home,
            "type_name": "Pass",
            "period": 2,
            "minute": 45,
            "second": 1,
            "possession_team": {"id": home[0], "name": home[1]},
        },
    ]
    _store_match(
        db,
        94201,
        [lineup_player(*p1)],
        events,
        competition_id=94201,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    pm = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, p1))
    tm = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, home))
    assert pm["pressure_regains"] == 2.0
    assert pm["counterpress_regains"] == 1.0
    assert tm["pressure_regains"] == 2.0
    assert tm["counterpress_regains"] == 1.0
    _assert_sums(db)


def test_high_turnovers_and_shots(db: Session) -> None:
    home, away = _team(204), _team(205)
    p1 = _player(204)
    events = [
        # Ball Recovery >= 80 with shot in same possession -> both
        {
            "player": p1,
            "team": home,
            "possession": 1,
            "type_name": "Ball Recovery",
            "location": [80.0, 40.0],
        },
        {
            "player": p1,
            "team": home,
            "possession": 1,
            "type_name": "Shot",
            "location": [100.0, 40.0],
        },
        # Interception won >= 80, shot is in a later possession -> turnover only
        {
            "player": p1,
            "team": home,
            "possession": 2,
            "type_name": "Interception",
            "location": [90.0, 40.0],
            "interception": {"outcome": {"id": 4, "name": "Won"}},
        },
        {
            "player": p1,
            "team": home,
            "possession": 3,
            "type_name": "Shot",
            "location": [100.0, 40.0],
        },
        # Tackle won >= 80 -> turnover only
        {
            "player": p1,
            "team": home,
            "possession": 4,
            "type_name": "Duel",
            "location": [85.0, 40.0],
            "duel": {
                "type": {"id": 11, "name": "Tackle"},
                "outcome": {"id": 16, "name": "Success In Play"},
            },
        },
        # Recovery failure >= 80 -> excluded
        {
            "player": p1,
            "team": home,
            "possession": 5,
            "type_name": "Ball Recovery",
            "location": [95.0, 40.0],
            "ball_recovery": {"recovery_failure": True},
        },
        # Unsuccessful interception >= 80 -> excluded
        {
            "player": p1,
            "team": home,
            "possession": 6,
            "type_name": "Interception",
            "location": [95.0, 40.0],
            "interception": {"outcome": {"id": 13, "name": "Lost In Play"}},
        },
        # Unsuccessful tackle >= 80 -> excluded
        {
            "player": p1,
            "team": home,
            "possession": 7,
            "type_name": "Duel",
            "location": [95.0, 40.0],
            "duel": {
                "type": {"id": 11, "name": "Tackle"},
                "outcome": {"id": 14, "name": "Lost Out"},
            },
        },
        # Recovery < 80 -> excluded
        {
            "player": p1,
            "team": home,
            "possession": 8,
            "type_name": "Ball Recovery",
            "location": [79.9, 40.0],
        },
    ]
    _store_match(
        db,
        94202,
        [lineup_player(*p1)],
        events,
        competition_id=94202,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    pm = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, p1))
    tm = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, home))
    assert pm["high_turnovers"] == 3.0
    assert pm["high_turnovers_to_shot"] == 1.0
    assert tm["high_turnovers"] == 3.0
    assert tm["high_turnovers_to_shot"] == 1.0
    _assert_sums(db)


def test_defensive_action_height_and_padj_possession(db: Session) -> None:
    home, away = _team(206), _team(207)
    starter, bench = _player(206), _player(207)
    away_player = _player(208)
    events = [
        # Possession 1 (home): 0s..10s = 10s
        {
            "player": starter,
            "team": home,
            "possession": 1,
            "possession_team": {"id": home[0], "name": home[1]},
            "minute": 0,
            "second": 0,
            "duration": 2.0,
            "type_name": "Pass",
            "location": [40.0, 40.0],
        },
        {
            "player": starter,
            "team": home,
            "possession": 1,
            "possession_team": {"id": home[0], "name": home[1]},
            "minute": 0,
            "second": 8,
            "duration": 2.0,
            "type_name": "Interception",
            "location": [40.0, 40.0],
        },
        # Possession 2 (away): 10s..40s = 30s (home gets opp_poss=30, total=40)
        {
            "player": away_player,
            "team": away,
            "possession": 2,
            "possession_team": {"id": away[0], "name": away[1]},
            "minute": 0,
            "second": 10,
            "duration": 10.0,
            "type_name": "Pass",
            "location": [50.0, 40.0],
        },
        {
            "player": starter,
            "team": home,
            "possession": 2,
            "possession_team": {"id": away[0], "name": away[1]},
            "minute": 0,
            "second": 20,
            "duration": 0.0,
            "type_name": "Clearance",
            "location": [20.0, 40.0],
        },
        {
            "player": starter,
            "team": home,
            "possession": 2,
            "possession_team": {"id": away[0], "name": away[1]},
            "minute": 0,
            "second": 25,
            "duration": 0.0,
            "type_name": "Pressure",
            "location": [70.0, 40.0],
        },
        {
            "player": starter,
            "team": home,
            "possession": 2,
            "possession_team": {"id": away[0], "name": away[1]},
            "minute": 0,
            "second": 30,
            "duration": 0.0,
            "type_name": "Duel",
            "location": [50.0, 40.0],
            "duel": {"type": {"id": 11, "name": "Tackle"}},
        },
        # Non-height actions ignored
        {
            "player": starter,
            "team": home,
            "possession": 2,
            "possession_team": {"id": away[0], "name": away[1]},
            "minute": 0,
            "second": 32,
            "duration": 0.0,
            "type_name": "Foul Committed",
            "location": [99.0, 40.0],
        },
        {
            "player": away_player,
            "team": away,
            "possession": 2,
            "possession_team": {"id": away[0], "name": away[1]},
            "minute": 0,
            "second": 38,
            "duration": 2.0,
            "type_name": "Pass",
            "location": [60.0, 40.0],
        },
        # Possession 3 has no event by possession_team -> ignored
        {
            "player": starter,
            "team": home,
            "possession": 3,
            "possession_team": {"id": away[0], "name": away[1]},
            "minute": 1,
            "second": 0,
            "duration": 100.0,
            "type_name": "Dribbled Past",
            "location": [10.0, 40.0],
        },
    ]
    _store_match(
        db,
        94203,
        [
            lineup_player(*starter),
            lineup_player(*bench, positions=[]),
            lineup_player(*away_player),
        ],
        events,
        final=False,
        competition_id=94203,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    sm = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, starter))
    bm = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, bench))
    hm = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, home))
    am = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, away))

    assert sm["_def_action_x_sum"] == pytest.approx(180.0)
    assert sm["_def_action_count"] == 4.0
    assert hm["_def_action_x_sum"] == pytest.approx(180.0)
    assert hm["_def_action_count"] == 4.0

    assert sm["_padj_opp_poss_seconds"] == pytest.approx(30.0)
    assert sm["_padj_match_poss_seconds"] == pytest.approx(40.0)
    assert hm["_padj_opp_poss_seconds"] == pytest.approx(30.0)
    assert hm["_padj_match_poss_seconds"] == pytest.approx(40.0)
    assert am["_padj_opp_poss_seconds"] == pytest.approx(10.0)
    assert am["_padj_match_poss_seconds"] == pytest.approx(40.0)
    assert "_padj_opp_poss_seconds" not in bm
    assert "_padj_match_poss_seconds" not in bm
    _assert_sums(db)


def test_gk_crosses_distribution_and_sweeper_stats(db: Session) -> None:
    home, away = (94220, "GK Ext Home"), (94221, "GK Ext Away")
    gk1, gk2, outfield = _player(220), _player(221), _player(222)
    incomplete = {"outcome": {"id": 9, "name": "Incomplete"}}
    events = [
        # Period 1, before keeper swap (gk1 in goal)
        {
            "player": gk1,
            "minute": 10,
            "period": 1,
            "pass": {"length": 45.0},
        },
        {
            "player": gk1,
            "minute": 15,
            "period": 1,
            "pass": {"length": 40.0, **incomplete},
        },
        {
            "player": gk1,
            "minute": 20,
            "period": 1,
            "pass": {"length": 15.0},
        },
        # Outfield teammate pass during gk1 stint must not credit gk1 or team GK stats
        {
            "player": outfield,
            "minute": 25,
            "period": 1,
            "pass": {"length": 50.0},
        },
        {
            "team": away,
            "minute": 30,
            "period": 1,
            "pass": {"cross": True},
        },
        {
            "player": gk1,
            "type_name": "Goal Keeper",
            "minute": 35,
            "period": 1,
            "location": [18.0, 40.0],
            "goalkeeper": {"type": {"id": 32, "name": "Keeper Sweeper"}},
        },
        # Boundary: at 45:00 period 2, gk2 comes on (half-open stint)
        {
            "team": away,
            "minute": 45,
            "period": 2,
            "pass": {"cross": True},
        },
        {
            "player": gk2,
            "minute": 50,
            "period": 2,
            "pass": {"length": 42.0},
        },
        {
            "player": gk2,
            "type_name": "Goal Keeper",
            "minute": 55,
            "period": 2,
            "location": [24.0, 40.0],
            "goalkeeper": {"type": {"id": 32, "name": "Keeper Sweeper"}},
        },
        # Shootout cross/pass in period 5 must be excluded
        {
            "team": away,
            "minute": 121,
            "period": 5,
            "pass": {"cross": True},
        },
        {
            "player": gk2,
            "minute": 121,
            "period": 5,
            "pass": {"length": 50.0},
        },
        {"minute": 92, "second": 30, "period": 2, "type_name": "Half End"},
    ]
    _store_match(
        db,
        94220,
        [
            lineup_player(
                *gk1,
                positions=[
                    stint(GOALKEEPER, end="45:00", end_reason="Substitution - Off")
                ],
            ),
            lineup_player(
                *gk2,
                positions=[stint(GOALKEEPER, start="45:00", from_period=2, **SUB_ON)],
            ),
            lineup_player(*outfield),
        ],
        events,
        competition_id=94220,
        final=False,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    m_gk1 = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, gk1))
    m_gk2 = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, gk2))
    m_out = _stat_map(
        db, "player_match_stat_value", "player_id", _player_id(db, outfield)
    )
    m_team = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, home))

    assert m_gk1["_gk_crosses_faced"] == 1.0
    assert m_gk1["gk_launches"] == 2.0
    assert m_gk1["gk_launches_completed"] == 1.0
    assert m_gk1["_gk_passes_total"] == 3.0
    assert m_gk1["_gk_sweeper_x_sum"] == 18.0
    assert m_gk1["_gk_sweeper_count"] == 1.0

    assert m_gk2["_gk_crosses_faced"] == 1.0
    assert m_gk2["gk_launches"] == 1.0
    assert m_gk2["gk_launches_completed"] == 1.0
    assert m_gk2["_gk_passes_total"] == 1.0
    assert m_gk2["_gk_sweeper_x_sum"] == 24.0
    assert m_gk2["_gk_sweeper_count"] == 1.0

    assert "_gk_passes_total" not in m_out
    assert "gk_launches" not in m_out

    assert m_team["_gk_crosses_faced"] == 2.0
    assert m_team["gk_launches"] == 3.0
    assert m_team["gk_launches_completed"] == 2.0
    assert m_team["_gk_passes_total"] == 4.0
    assert m_team["_gk_sweeper_x_sum"] == 42.0
    assert m_team["_gk_sweeper_count"] == 2.0
    _assert_sums(db)


def test_on_pitch_plus_minus(db: Session) -> None:
    home, away = (94222, "PM Home"), (94223, "PM Away")
    starter, sub, overlapping = _player(223), _player(224), _player(225)
    events = [
        _goal(starter, 0.4, minute=10, period=1),
        _shot(None, 0.2, team=away, minute=20, period=1),
        {
            "type_name": "Own Goal Against",
            "team": away,
            "minute": 30,
            "period": 1,
        },
        # Boundary at 60:00 period 2: starter off, sub on
        _goal(None, 0.5, team=away, minute=60, period=2),
        {
            "type_name": "Own Goal Against",
            "player": sub,
            "team": home,
            "minute": 70,
            "period": 2,
        },
        _shot(sub, 0.3, minute=80, period=2),
        # Period 5 shootout goal excluded
        _goal(sub, 0.78, minute=121, period=5),
        {"minute": 92, "second": 30, "period": 2, "type_name": "Half End"},
    ]
    _store_match(
        db,
        94221,
        [
            lineup_player(
                *starter,
                positions=[
                    stint(end="60:00", to_period=2, end_reason="Substitution - Off")
                ],
            ),
            lineup_player(
                *sub,
                positions=[stint(start="60:00", from_period=2, **SUB_ON)],
            ),
            # Overlapping stints must still count each event once
            lineup_player(
                *overlapping,
                positions=[
                    stint(start="00:00", end="45:00", to_period=1),
                    stint(start="05:00", end=None, from_period=1),
                ],
            ),
        ],
        events,
        competition_id=94221,
        final=False,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    m_starter = _stat_map(
        db, "player_match_stat_value", "player_id", _player_id(db, starter)
    )
    m_sub = _stat_map(db, "player_match_stat_value", "player_id", _player_id(db, sub))
    m_overlap = _stat_map(
        db, "player_match_stat_value", "player_id", _player_id(db, overlapping)
    )
    m_team = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, home))

    assert m_starter["team_goals_on_pitch"] == 2.0
    assert "opp_goals_on_pitch" not in m_starter
    assert m_starter["team_xg_on_pitch"] == pytest.approx(0.4)
    assert m_starter["opp_xg_on_pitch"] == pytest.approx(0.2)

    assert "team_goals_on_pitch" not in m_sub
    assert m_sub["opp_goals_on_pitch"] == 2.0
    assert m_sub["team_xg_on_pitch"] == pytest.approx(0.3)
    assert m_sub["opp_xg_on_pitch"] == pytest.approx(0.5)

    assert m_overlap["team_goals_on_pitch"] == 2.0
    assert m_overlap["opp_goals_on_pitch"] == 2.0
    assert m_overlap["team_xg_on_pitch"] == pytest.approx(0.7)
    assert m_overlap["opp_xg_on_pitch"] == pytest.approx(0.7)

    assert "team_goals_on_pitch" not in m_team
    assert "opp_goals_on_pitch" not in m_team
    _assert_sums(db)


def test_shot_congestion_from_freeze_frames(db: Session) -> None:
    home, away = (94224, "Cong Home"), (94225, "Cong Away")
    shooter = _player(226)
    def_triangle, def_close, def_out, tm_inside = (
        _player(227),
        _player(228),
        _player(229),
        _player(230),
    )

    def ff_entry(
        player: tuple[int, str], loc: list[float], *, teammate: bool = False
    ) -> dict[str, Any]:
        return {
            "location": loc,
            "player": {"id": player[0], "name": player[1]},
            "position": {"id": 3, "name": "Right Center Back"},
            "teammate": teammate,
        }

    events = [
        # Shot 1: shooter at (100, 40); def_triangle inside triangle, def_close within 3 yds,
        # def_out outside both, tm_inside ignored -> congestion = 2
        {
            "player": shooter,
            "type_name": "Shot",
            "location": [100.0, 40.0],
            "shot": {
                "statsbomb_xg": 0.2,
                "freeze_frame": [
                    ff_entry(def_triangle, [110.0, 40.0]),
                    ff_entry(def_close, [98.0, 40.0]),
                    ff_entry(def_out, [110.0, 25.0]),
                    ff_entry(tm_inside, [105.0, 40.0], teammate=True),
                ],
            },
        },
        # Shot 2: has freeze frame, only outside defender -> congestion = 0, still counted
        {
            "player": shooter,
            "type_name": "Shot",
            "location": [100.0, 40.0],
            "shot": {
                "statsbomb_xg": 0.1,
                "freeze_frame": [ff_entry(def_out, [90.0, 10.0])],
            },
        },
        # Shot 3: NO freeze frame -> excluded from both sum and count
        {
            "player": shooter,
            "type_name": "Shot",
            "location": [100.0, 40.0],
            "shot": {"statsbomb_xg": 0.1},
        },
        # Shot 4: period 5 shootout shot with freeze frame -> excluded
        {
            "player": shooter,
            "type_name": "Shot",
            "period": 5,
            "location": [108.0, 40.0],
            "shot": {
                "statsbomb_xg": 0.78,
                "freeze_frame": [ff_entry(def_triangle, [115.0, 40.0])],
            },
        },
    ]
    _store_match(
        db,
        94222,
        [lineup_player(*shooter)],
        events,
        competition_id=94222,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    p_stats = _stat_map(
        db, "player_match_stat_value", "player_id", _player_id(db, shooter)
    )
    t_stats = _stat_map(db, "team_match_stat_value", "team_id", _team_id(db, home))
    for stat_values in (p_stats, t_stats):
        assert stat_values["_shot_congestion_sum"] == 2.0
        assert stat_values["_shot_congestion_count"] == 2.0
    _assert_sums(db)


def test_event_count_rules_match_active_definitions(db: Session) -> None:
    active_keys = set(
        db.execute(
            text(
                "SELECT key FROM stat_definition"
                " WHERE kind = 'event_count' AND is_active IS TRUE"
            )
        ).scalars()
    )
    assert {rule.stat_key for rule in COUNT_RULES} == active_keys


def test_inactive_stat_definition_does_not_break_stats_jobs(db: Session) -> None:
    player = _player(235)
    home, away = _team(235), _team(236)
    db.execute(
        text(
            "INSERT INTO stat_definition ("
            " key, display_name, kind, scope, decimal, ratio, keeper_only,"
            " is_hidden, is_active, sort_order"
            ") VALUES ("
            " 'future_stat', 'Future stat', 'calculated', 'both',"
            " false, false, false, false, false, 999"
            ")"
        )
    )
    db.commit()
    try:
        _store_match(
            db,
            94235,
            [lineup_player(*player)],
            _passes(player, 2),
            competition_id=94235,
            home=home,
            away=away,
        )
        run_stats_jobs(db)

        for table in (
            "player_match_stat_value",
            "player_competition_season_stat_value",
            "player_career_stat_value",
            "team_match_stat_value",
            "team_competition_season_stat_value",
            "team_career_stat_value",
        ):
            assert not db.execute(
                text(f"SELECT 1 FROM {table} WHERE stat_key = 'future_stat'")
            ).first(), table
        _assert_sums(db)
    finally:
        db.execute(text("DELETE FROM stat_definition WHERE key = 'future_stat'"))
        db.commit()


def test_stat_value_rows_cascade_on_parent_stats_delete(db: Session) -> None:
    player = _player(238)
    home, away = _team(238), _team(239)
    match_id = _store_match(
        db,
        94238,
        [lineup_player(*player)],
        _passes(player, 2),
        competition_id=94238,
        home=home,
        away=away,
    )
    run_stats_jobs(db)

    player_id = _player_id(db, player)
    home_id = _team_id(db, home)
    season_id = _competition_season_id(db, 94238)

    cases = (
        (
            "player_career_stats",
            "player_career_stat_value",
            "player_id = :e",
            {"e": player_id},
        ),
        (
            "player_competition_season_stats",
            "player_competition_season_stat_value",
            "player_id = :e AND competition_season_id = :cs",
            {"e": player_id, "cs": season_id},
        ),
        (
            "player_match_stats",
            "player_match_stat_value",
            "player_id = :e AND match_id = :m",
            {"e": player_id, "m": match_id},
        ),
        (
            "team_career_stats",
            "team_career_stat_value",
            "team_id = :e",
            {"e": home_id},
        ),
        (
            "team_competition_season_stats",
            "team_competition_season_stat_value",
            "team_id = :e AND competition_season_id = :cs",
            {"e": home_id, "cs": season_id},
        ),
        (
            "team_match_stats",
            "team_match_stat_value",
            "team_id = :e AND match_id = :m",
            {"e": home_id, "m": match_id},
        ),
    )
    for parent_table, child_table, where_clause, params in cases:
        assert db.execute(
            text(f"SELECT 1 FROM {child_table} WHERE {where_clause}"), params
        ).first(), child_table
        db.execute(text(f"DELETE FROM {parent_table} WHERE {where_clause}"), params)
        assert not db.execute(
            text(f"SELECT 1 FROM {child_table} WHERE {where_clause}"), params
        ).first(), child_table
    db.commit()
