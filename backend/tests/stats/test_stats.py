"""The calculated layer (#131): per-match player rows, and the season and
career rollups that propagate a match's changes.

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
from app.core.models.competition import Competition, CompetitionSeason
from app.core.models.player import Player
from app.core.models.player_stats import (
    PlayerCareerStats,
    PlayerCompetitionSeasonStats,
    PlayerMatchStats,
)
from app.core.queue import procrastinate_app
from app.core.services.job import JobService
from app.stats.services.stats import StatsService
from app.stats.tasks import rollup, rollup_career, stats, stats_all
from app.transform.tasks import transform, transform_all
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

STATS_TABLES = [
    "player_match_stats",
    "player_match_event_count",
    "player_competition_season_stats",
    "player_competition_season_event_count",
    "player_career_stats",
    "player_career_event_count",
]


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
    **match_fields: Any,
) -> uuid.UUID:
    """Store a match's raw rows and transform it, which enqueues its stats
    job. `events` get indexes in order; a final whistle at 92:30 is added
    unless `final` is False."""
    indexed = [
        event_payload(i + 1, team=HOME, **event) for i, event in enumerate(events)
    ]
    if final:
        indexed.append(
            event_payload(len(events) + 1, type_name="Half End", team=HOME, **FINAL)
        )
    return store_and_transform(
        db,
        match_id,
        matches=match_payload(
            match_id,
            competition_id=competition_id,
            season_id=season_id,
            home=HOME,
            away=AWAY,
            **match_fields,
        ),
        events=events_payload(*indexed),
        lineups=lineups_payload((HOME, lineup)),
    )


def _passes(player: tuple[int, str], n: int) -> list[dict[str, Any]]:
    return [{"player": player} for _ in range(n)]


def _player_id(db: Session, player: tuple[int, str]) -> uuid.UUID:
    return db.exec(select(Player.id).where(Player.statsbomb_id == player[0])).one()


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
            " WHERE match_id = :m"
        ),
        {"m": match_id},
    ).all()
    counts: dict[uuid.UUID, dict] = {}
    for player_id, type_name, count in rows:
        counts.setdefault(player_id, {})[type_name] = count
    return counts


def _assert_sums(db: Session) -> None:
    """Season rows are exactly the sums of their match rows, and career rows
    the sums of their season rows, counts included."""
    checks = {
        "season rows": (
            "SELECT player_id, competition_season_id, appearances,"
            " round(minutes_played::numeric, 6) FROM player_competition_season_stats",
            "SELECT player_id, competition_season_id,"
            " count(*) FILTER (WHERE appeared), round(sum(minutes_played)::numeric, 6)"
            " FROM player_match_stats GROUP BY 1, 2",
        ),
        "season counts": (
            "SELECT player_id, competition_season_id, type_name, count"
            " FROM player_competition_season_event_count",
            "SELECT s.player_id, s.competition_season_id, c.type_name, sum(c.count)"
            " FROM player_match_stats s JOIN player_match_event_count c"
            " USING (player_id, match_id) GROUP BY 1, 2, 3",
        ),
        "career rows": (
            "SELECT player_id, appearances, round(minutes_played::numeric, 6)"
            " FROM player_career_stats",
            "SELECT player_id, sum(appearances), round(sum(minutes_played)::numeric, 6)"
            " FROM player_competition_season_stats GROUP BY 1",
        ),
        "career counts": (
            "SELECT player_id, type_name, count FROM player_career_event_count",
            "SELECT player_id, type_name, sum(count)"
            " FROM player_competition_season_event_count GROUP BY 1, 2",
        ),
    }
    for name, (stored, expected) in checks.items():
        assert set(db.execute(text(stored)).tuples()) == set(
            db.execute(text(expected)).tuples()
        ), name


def _snapshot(db: Session) -> dict[str, set[tuple[Any, ...]]]:
    """Every stats row with its xmin, the transaction that last wrote it."""
    return {
        table: set(db.execute(text(f"SELECT xmin::text, * FROM {table}")).tuples())
        for table in STATS_TABLES
    }


def _rows(db: Session, player_ids: set[uuid.UUID]) -> dict[str, set[tuple[Any, ...]]]:
    """Stats rows of these players, without xmin, floats rounded."""
    result = {}
    for table in STATS_TABLES:
        rows = db.execute(
            text(f"SELECT * FROM {table} WHERE player_id = ANY(:ids)"),
            {"ids": list(player_ids)},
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
    # Shootout kicks still count as events.
    assert _match_counts(db, match_id)[_player_id(db, player)]["Shot"] == 3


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
    assert ran.count("stats") == 1
    assert ran.count("rollup") == 2
    assert ran.count("rollup_career") == 2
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
    # b and c have no rows that were written or removed, in any table.
    for table in STATS_TABLES:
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
    for table in STATS_TABLES:
        assert not db.execute(
            text(f"SELECT 1 FROM {table} WHERE player_id = :p"), {"p": sub_id}
        ).first(), table
    _assert_sums(db)


def test_a_match_moved_to_another_competition_season_rolls_up_both(
    db: Session,
) -> None:
    player = _player(50)
    _store_match(db, 94050, [lineup_player(*player)], _passes(player, 3))
    run_stats_jobs(db)
    player_id = _player_id(db, player)
    old_season = _competition_season_id(db, 94001)

    _store_match(
        db, 94050, [lineup_player(*player)], _passes(player, 3), competition_id=94050
    )
    ran = run_stats_jobs(db)
    assert ran.count("rollup") == 2
    new_season = _competition_season_id(db, 94050)
    db.expire_all()
    seasons = db.exec(
        select(PlayerCompetitionSeasonStats.competition_season_id).where(
            PlayerCompetitionSeasonStats.player_id == player_id
        )
    ).all()
    assert old_season not in seasons
    assert new_season in seasons
    _assert_sums(db)


def test_stats_for_a_match_not_in_the_clean_layer_does_nothing() -> None:
    assert stats(str(uuid.uuid4())) == 0


def test_an_unknown_entity_is_rejected() -> None:
    with pytest.raises(ValueError, match="Unknown stats entity"):
        rollup("referee", str(uuid.uuid4()), str(uuid.uuid4()))
    with pytest.raises(ValueError, match="Unknown stats entity"):
        rollup_career("referee", str(uuid.uuid4()))


# ── Full rebuild ────────────────────────────────────────────────────────────


def _rebuild_fixture(db: Session) -> tuple[set[uuid.UUID], list[int]]:
    """Matches built incrementally, with corrections: a player removed, a
    match moved. Returns the players and the match ids."""
    players = [_player(n) for n in range(60, 64)]
    p0, p1, p2, p3 = players
    _store_match(db, 94060, [lineup_player(*p) for p in players], _passes(p0, 3))
    _store_match(
        db,
        94061,
        [lineup_player(*p0), lineup_player(*p1, positions=[])],
        [*_passes(p0, 2), {"player": p1, "type_name": "Bad Behaviour"}],
        competition_id=94060,
    )
    run_stats_jobs(db)
    _store_match(db, 94060, [lineup_player(*p) for p in (p0, p1, p2)], _passes(p2, 1))
    _store_match(
        db,
        94061,
        [lineup_player(*p0), lineup_player(*p1, positions=[])],
        _passes(p0, 2),
        competition_id=94061,
    )
    _store_match(db, 94062, [lineup_player(*p3)], _passes(p3, 1))
    run_stats_jobs(db)
    return {_player_id(db, p) for p in players}, [94060, 94061, 94062]


def _delete_rows(db: Session, player_ids: set[uuid.UUID]) -> None:
    """These players' stats rows only; event counts cascade."""
    for table in (
        "player_career_stats",
        "player_competition_season_stats",
        "player_match_stats",
    ):
        db.execute(
            text(f"DELETE FROM {table} WHERE player_id = ANY(:ids)"),
            {"ids": list(player_ids)},
        )
    db.commit()


def test_a_full_rebuild_produces_the_same_tables_as_the_incremental_path(
    db: Session,
) -> None:
    player_ids, _ = _rebuild_fixture(db)
    incremental = _rows(db, player_ids)
    assert incremental["player_match_stats"]

    _delete_rows(db, player_ids)
    match_count = db.execute(text("SELECT count(*) FROM soccer_match")).scalar_one()
    assert stats_all()["stats"] == match_count
    run_stats_jobs(db)

    assert _rows(db, player_ids) == incremental
    _assert_sums(db)


def test_transform_all_then_stats_produces_the_same_tables(db: Session) -> None:
    """The whole chain again from the raw layer: transform_all, the
    transforms, then the stats jobs they enqueue."""
    player_ids, match_ids = _rebuild_fixture(db)
    incremental = _rows(db, player_ids)
    _delete_rows(db, player_ids)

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

    assert _rows(db, player_ids) == incremental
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
    db.commit()

    counts = stats_all()
    assert counts["rollup"] >= 1
    assert counts["rollup_career"] >= 1
    run_stats_jobs(db)
    for table in STATS_TABLES:
        assert not db.execute(
            text(f"SELECT 1 FROM {table} WHERE player_id = :p"), params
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
    """Both matches' players overlap. A rollup for their shared season key
    starts while the first stats job is uncommitted: it must wait for it, and
    neither job's rows may be lost from the season sums."""
    players = [_player(80), _player(81)]
    match_ids = [
        _store_match(
            db, n, [lineup_player(*p) for p in players], _passes(players[0], k)
        )
        for n, k in ((94080, 1), (94081, 2))
    ]
    _finish_jobs(db)
    player_id = _player_id(db, players[0])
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

    def shared_key_rollup() -> None:
        first_rebuilt.wait(timeout=10)
        rollup("player", str(player_id), str(season_id))
        assert first_committed.is_set(), "the rollup ran before the stats job"

    threads = [_in_thread(first), _in_thread(second), _in_thread(shared_key_rollup)]
    first_rebuilt.wait(timeout=10)
    _wait_until_blocked_on_an_advisory_lock(db)
    _join(threads)

    run_stats_jobs(db)
    season = db.get(PlayerCompetitionSeasonStats, (player_id, season_id))
    assert season is not None
    assert (season.appearances, season.minutes_played) == (2, 185.0)
    _assert_sums(db)


def test_a_waiting_rollup_waits_for_the_stats_job_that_enqueued_it(
    db: Session,
) -> None:
    """A stats job's enqueue can collapse into a rollup that's already
    waiting. If that rollup starts before the stats job commits, it must wait
    for the commit rather than sum without the new match row."""
    player = _player(85)
    _store_match(db, 94085, [lineup_player(*player)], _passes(player, 1))
    run_stats_jobs(db)
    player_id = _player_id(db, player)
    season_id = _competition_season_id(db, 94001)
    new_match = _store_match(db, 94086, [lineup_player(*player)], _passes(player, 2))
    _finish_jobs(db)
    waiting = JobService(db).enqueue_rollup("player", player_id, season_id)
    db.commit()

    enqueued = threading.Event()
    enqueue = JobService.enqueue_rollup
    collapsed: list[bool] = []

    def enqueue_then_hold(self: JobService, *args: Any) -> Any:
        job = enqueue(self, *args)
        collapsed.append(job.id == waiting.id)
        enqueued.set()
        time.sleep(1)  # the rollup starts now, before the commit
        return job

    with patch.object(JobService, "enqueue_rollup", enqueue_then_hold):
        stats_thread = _in_thread(stats, str(new_match))
        assert enqueued.wait(timeout=10)
        rollup_thread = _in_thread(rollup, "player", str(player_id), str(season_id))
        _wait_until_blocked_on_an_advisory_lock(db)
        assert rollup_thread[0].is_alive()
        _join([stats_thread, rollup_thread])
    assert collapsed == [True]

    db.expire_all()
    season = db.get(PlayerCompetitionSeasonStats, (player_id, season_id))
    assert season is not None
    assert season.appearances == 2
    run_stats_jobs(db)
    _assert_sums(db)


def test_two_rollups_for_one_player_in_different_competition_seasons(
    db: Session,
) -> None:
    """Both rollups enqueue the player's career rollup. One that starts while
    they're still in flight waits for both, and sums both season rows."""
    player = _player(90)
    _store_match(db, 94090, [lineup_player(*player)], _passes(player, 1))
    _store_match(
        db, 94091, [lineup_player(*player)], _passes(player, 2), competition_id=94091
    )
    # Per-match rows only: run the stats jobs, not the rollups.
    for (match_id,) in db.execute(
        text(
            "SELECT args->>'match_id' FROM procrastinate_jobs"
            " WHERE status = 'todo' AND task_name = 'stats'"
        )
    ).tuples():
        stats(match_id)
    _finish_jobs(db)
    player_id = _player_id(db, player)
    seasons = [_competition_season_id(db, c) for c in (94001, 94091)]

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
            _in_thread(rollup, "player", str(player_id), str(season))
            for season in seasons
        ]
        written.wait(timeout=10)
        career_thread = _in_thread(rollup_career, "player", str(player_id))
        _wait_until_blocked_on_an_advisory_lock(db)
        _join([*threads, career_thread])

    db.expire_all()
    career = db.get(PlayerCareerStats, player_id)
    assert career is not None
    assert (career.appearances, career.minutes_played) == (2, 185.0)
    run_stats_jobs(db)
    _assert_sums(db)


def test_two_copies_of_one_stats_job_at_once_give_the_same_rows(
    db: Session,
) -> None:
    """A reclaimed job whose worker is still alive: the match lock makes the
    second copy wait, and it writes the same rows."""
    players = [_player(95), _player(96)]
    match_id = _store_match(
        db, 94095, [lineup_player(*p) for p in players], _passes(players[0], 3)
    )
    run_stats_jobs(db)
    player_ids = {_player_id(db, p) for p in players}
    expected = _rows(db, player_ids)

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
    assert _rows(db, player_ids) == expected
    _assert_sums(db)
