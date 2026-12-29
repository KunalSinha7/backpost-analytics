import uuid
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.alembic.stat_helpers import (
    ensure_stat_group,
    place_stats,
    remove_stat_definitions,
    remove_stat_placements,
    upsert_stat_definitions,
)
from app.core.db import engine

_BACKEND_DIR = Path(__file__).resolve().parents[2]
_PREVIOUS_REVISION = "d4e5f6a1b2c3"
_LEGACY_TABLES = (
    "player_match_key_stat",
    "player_competition_season_key_stat",
    "player_career_key_stat",
    "team_match_key_stat",
    "team_competition_season_key_stat",
    "team_career_key_stat",
    "player_match_metric",
    "player_competition_season_metric",
    "player_career_metric",
    "team_match_metric",
    "team_competition_season_metric",
    "team_career_metric",
)
_UNIFIED_TABLES = (
    "player_match_stat_value",
    "player_competition_season_stat_value",
    "player_career_stat_value",
    "team_match_stat_value",
    "team_competition_season_stat_value",
    "team_career_stat_value",
)


def _alembic_config() -> Config:
    config = Config(str(_BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(_BACKEND_DIR / "app" / "alembic"))
    return config


def _insert_parent_fixtures(conn, ids: dict[str, uuid.UUID]) -> None:
    conn.execute(
        text(
            "INSERT INTO data_source (id, key, name)"
            " VALUES (:id, :key, 'Migration Test Source')"
        ),
        {"id": ids["source_id"], "key": f"mig_test_{ids['source_id'].hex[:8]}"},
    )
    conn.execute(
        text(
            "INSERT INTO season (id, source_id, external_id, name)"
            " VALUES (:id, :source_id, :ext, '2026/27')"
        ),
        {
            "id": ids["season_id"],
            "source_id": ids["source_id"],
            "ext": f"s_{ids['season_id'].hex[:8]}",
        },
    )
    conn.execute(
        text(
            "INSERT INTO competition"
            " (id, source_id, external_id, name, country_name, gender, is_youth, is_international)"
            " VALUES (:id, :source_id, :ext, 'Test League', 'Testland', 'male', false, false)"
        ),
        {
            "id": ids["competition_id"],
            "source_id": ids["source_id"],
            "ext": f"c_{ids['competition_id'].hex[:8]}",
        },
    )
    conn.execute(
        text(
            "INSERT INTO competition_season (id, competition_id, season_id)"
            " VALUES (:id, :competition_id, :season_id)"
        ),
        {
            "id": ids["competition_season_id"],
            "competition_id": ids["competition_id"],
            "season_id": ids["season_id"],
        },
    )
    for key in ("team_id", "opponent_id"):
        conn.execute(
            text(
                "INSERT INTO team (id, source_id, external_id, name)"
                " VALUES (:id, :source_id, :ext, :name)"
            ),
            {
                "id": ids[key],
                "source_id": ids["source_id"],
                "ext": f"t_{ids[key].hex[:8]}",
                "name": f"Team {ids[key].hex[:6]}",
            },
        )
    conn.execute(
        text(
            "INSERT INTO player (id, statsbomb_id, name)"
            " VALUES (:id, :sb_id, 'Test Player')"
        ),
        {
            "id": ids["player_id"],
            "sb_id": 900_000_000 + (ids["player_id"].int % 100_000),
        },
    )
    conn.execute(
        text(
            "INSERT INTO soccer_match"
            " (id, statsbomb_id, source_id, external_id, competition_season_id,"
            "  match_date, home_team_id, away_team_id)"
            " VALUES (:id, :sb_id, :source_id, :ext, :cs_id, '2026-12-28', :home, :away)"
        ),
        {
            "id": ids["match_id"],
            "sb_id": 900_000_000 + (ids["match_id"].int % 100_000),
            "source_id": ids["source_id"],
            "ext": f"m_{ids['match_id'].hex[:8]}",
            "cs_id": ids["competition_season_id"],
            "home": ids["team_id"],
            "away": ids["opponent_id"],
        },
    )
    conn.execute(
        text(
            "INSERT INTO player_match_stats"
            " (player_id, match_id, competition_season_id, team_id,"
            "  started, jersey_number, appeared, minutes_played)"
            " VALUES (:player_id, :match_id, :cs_id, :team_id, true, 9, true, 90.0)"
        ),
        {
            "player_id": ids["player_id"],
            "match_id": ids["match_id"],
            "cs_id": ids["competition_season_id"],
            "team_id": ids["team_id"],
        },
    )
    conn.execute(
        text(
            "INSERT INTO team_career_stats"
            " (team_id, matches_played, wins, draws, losses, goals_for, goals_against)"
            " VALUES (:team_id, 1, 1, 0, 0, 2, 1)"
        ),
        {"team_id": ids["team_id"]},
    )
    conn.execute(
        text("INSERT INTO stat_group (id, name, position) VALUES (:id, :name, 999)"),
        {
            "id": ids["group_id"],
            "name": f"Migration Test Section {ids['group_id'].hex[:8]}",
        },
    )


def _delete_parent_fixtures(conn, ids: dict[str, uuid.UUID]) -> None:
    conn.execute(
        text("DELETE FROM stat_group WHERE id = :id"),
        {"id": ids["group_id"]},
    )
    conn.execute(
        text(
            "DELETE FROM player_match_stats"
            " WHERE player_id = :player_id AND match_id = :match_id"
        ),
        {"player_id": ids["player_id"], "match_id": ids["match_id"]},
    )
    conn.execute(
        text("DELETE FROM team_career_stats WHERE team_id = :team_id"),
        {"team_id": ids["team_id"]},
    )
    conn.execute(
        text("DELETE FROM soccer_match WHERE id = :id"),
        {"id": ids["match_id"]},
    )
    conn.execute(
        text("DELETE FROM player WHERE id = :id"),
        {"id": ids["player_id"]},
    )
    conn.execute(
        text("DELETE FROM team WHERE id IN (:t1, :t2)"),
        {"t1": ids["team_id"], "t2": ids["opponent_id"]},
    )
    conn.execute(
        text("DELETE FROM competition_season WHERE id = :id"),
        {"id": ids["competition_season_id"]},
    )
    conn.execute(
        text("DELETE FROM competition WHERE id = :id"),
        {"id": ids["competition_id"]},
    )
    conn.execute(
        text("DELETE FROM season WHERE id = :id"),
        {"id": ids["season_id"]},
    )
    conn.execute(
        text("DELETE FROM data_source WHERE id = :id"),
        {"id": ids["source_id"]},
    )


def _new_fixture_ids() -> dict[str, uuid.UUID]:
    return {
        name: uuid.uuid4()
        for name in (
            "source_id",
            "season_id",
            "competition_id",
            "competition_season_id",
            "team_id",
            "opponent_id",
            "player_id",
            "match_id",
            "group_id",
        )
    }


def test_stat_definition_catalog_counts_and_flags() -> None:
    with engine.connect() as conn:
        rows = (
            conn.execute(
                text(
                    "SELECT key, display_name, kind, scope, decimal, ratio,"
                    " keeper_only, rated_of_key, is_hidden, is_active, sort_order"
                    " FROM stat_definition ORDER BY sort_order"
                )
            )
            .mappings()
            .all()
        )

    assert len(rows) == 135
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["kind"]] = counts.get(row["kind"], 0) + 1
    assert counts == {
        "event_count": 40,
        "calculated": 48,
        "column": 5,
        "formula": 20,
        "component": 22,
    }
    assert all(row["is_active"] for row in rows)
    assert [row["sort_order"] for row in rows] == list(range(135))
    for row in rows:
        if row["kind"] == "component":
            assert row["is_hidden"] is True
            assert row["decimal"] is True
            assert row["ratio"] is False
            assert row["keeper_only"] is False
            assert row["display_name"] == row["key"]
            assert row["key"].startswith("_")
        else:
            assert row["is_hidden"] is False


def test_stat_key_foreign_keys_and_partial_unique_index() -> None:
    ids = _new_fixture_ids()
    with engine.connect() as conn:
        outer = conn.begin()
        try:
            _insert_parent_fixtures(conn, ids)

            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    conn.execute(
                        text(
                            "INSERT INTO player_match_stat_value"
                            " (player_id, match_id, stat_key, total)"
                            " VALUES (:player_id, :match_id, 'does_not_exist', 1.0)"
                        ),
                        {"player_id": ids["player_id"], "match_id": ids["match_id"]},
                    )

            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    conn.execute(
                        text(
                            "INSERT INTO stat_group_member (stat_key, group_id, position)"
                            " VALUES ('does_not_exist', :group_id, 0)"
                        ),
                        {"group_id": ids["group_id"]},
                    )

            with pytest.raises(IntegrityError):
                with conn.begin_nested():
                    conn.execute(
                        text(
                            "INSERT INTO stat_definition"
                            " (key, display_name, kind, scope, decimal, ratio,"
                            "  keeper_only, rated_of_key, is_hidden, is_active, sort_order)"
                            " VALUES ('dup_goals', 'Goals', 'calculated', 'both',"
                            "  false, false, false, NULL, false, true, 999)"
                        )
                    )

            with conn.begin_nested():
                conn.execute(
                    text(
                        "INSERT INTO stat_definition"
                        " (key, display_name, kind, scope, decimal, ratio,"
                        "  keeper_only, rated_of_key, is_hidden, is_active, sort_order)"
                        " VALUES ('_hidden_goals', 'Goals', 'component', 'both',"
                        "  true, false, false, NULL, true, true, 1000)"
                    )
                )
        finally:
            outer.rollback()


def test_in_place_migration_preserves_rows_and_downgrades() -> None:
    config = _alembic_config()
    ids = _new_fixture_ids()
    original_members: list[tuple[str, uuid.UUID, int]] = []
    seeded = False

    try:
        with engine.connect() as conn:
            key_by_display = dict(
                conn.execute(
                    text(
                        "SELECT display_name, key FROM stat_definition"
                        " WHERE NOT is_hidden"
                    )
                ).all()
            )
            original_members = [
                (row[0], row[1], row[2])
                for row in conn.execute(
                    text(
                        "SELECT stat_key, group_id, position FROM stat_group_member"
                        " ORDER BY group_id, position"
                    )
                ).all()
            ]
        display_by_key = {key: name for name, key in key_by_display.items()}

        command.downgrade(config, _PREVIOUS_REVISION)
        downgraded_tables = set(inspect(engine).get_table_names())
        assert "stat_definition" not in downgraded_tables
        for table in _UNIFIED_TABLES:
            assert table not in downgraded_tables
        for table in _LEGACY_TABLES:
            assert table in downgraded_tables

        with engine.begin() as conn:
            _insert_parent_fixtures(conn, ids)
            seeded = True
            conn.execute(
                text(
                    "INSERT INTO player_match_key_stat (player_id, match_id, name, total)"
                    " VALUES (:p, :m, 'Goals', 2), (:p, :m, 'Shots on target', 3)"
                ),
                {"p": ids["player_id"], "m": ids["match_id"]},
            )
            conn.execute(
                text(
                    "INSERT INTO player_match_metric (player_id, match_id, name, total)"
                    " VALUES (:p, :m, 'npxG', 1.45), (:p, :m, '_np_shots', 4.0)"
                ),
                {"p": ids["player_id"], "m": ids["match_id"]},
            )
            conn.execute(
                text(
                    "INSERT INTO team_career_key_stat (team_id, name, total)"
                    " VALUES (:t, 'Tackles won', 12)"
                ),
                {"t": ids["team_id"]},
            )
            conn.execute(
                text(
                    "INSERT INTO team_career_metric (team_id, name, total)"
                    " VALUES (:t, 'Progressive passes', 27.0),"
                    "        (:t, '_ppda_opp_passes', 142.5)"
                ),
                {"t": ids["team_id"]},
            )
            conn.execute(
                text(
                    "INSERT INTO stat_group_member (stat_name, group_id, position)"
                    " VALUES ('Shots on target', :g, 0), ('npxG', :g, 1)"
                ),
                {"g": ids["group_id"]},
            )

        command.upgrade(config, "heads")
        upgraded_tables = set(inspect(engine).get_table_names())
        assert "stat_definition" in upgraded_tables
        for table in _UNIFIED_TABLES:
            assert table in upgraded_tables
        for table in _LEGACY_TABLES:
            assert table not in upgraded_tables

        with engine.connect() as conn:
            player_values = dict(
                conn.execute(
                    text(
                        "SELECT stat_key, total FROM player_match_stat_value"
                        " WHERE player_id = :p AND match_id = :m"
                    ),
                    {"p": ids["player_id"], "m": ids["match_id"]},
                ).all()
            )
            assert player_values == {
                "goals": 2.0,
                "shots_on_target": 3.0,
                "npxg": 1.45,
                "_np_shots": 4.0,
            }

            team_values = dict(
                conn.execute(
                    text(
                        "SELECT stat_key, total FROM team_career_stat_value"
                        " WHERE team_id = :t"
                    ),
                    {"t": ids["team_id"]},
                ).all()
            )
            assert team_values == {
                "tackles_won": 12.0,
                "progressive_passes": 27.0,
                "_ppda_opp_passes": 142.5,
            }

            seeded_members = conn.execute(
                text(
                    "SELECT stat_key, position FROM stat_group_member"
                    " WHERE group_id = :g ORDER BY position"
                ),
                {"g": ids["group_id"]},
            ).all()
            assert seeded_members == [("shots_on_target", 0), ("npxg", 1)]

            migrated_members = conn.execute(
                text(
                    "SELECT stat_key, group_id, position FROM stat_group_member"
                    " WHERE group_id != :g ORDER BY group_id, position"
                ),
                {"g": ids["group_id"]},
            ).all()
            assert [(r[0], r[1], r[2]) for r in migrated_members] == original_members

        command.downgrade(config, _PREVIOUS_REVISION)
        with engine.connect() as conn:
            pm_ks = dict(
                conn.execute(
                    text(
                        "SELECT name, total FROM player_match_key_stat"
                        " WHERE player_id = :p AND match_id = :m"
                    ),
                    {"p": ids["player_id"], "m": ids["match_id"]},
                ).all()
            )
            assert pm_ks == {"Goals": 2, "Shots on target": 3}

            pm_legacy = dict(
                conn.execute(
                    text(
                        "SELECT name, total FROM player_match_metric"
                        " WHERE player_id = :p AND match_id = :m"
                    ),
                    {"p": ids["player_id"], "m": ids["match_id"]},
                ).all()
            )
            assert pm_legacy == {"npxG": 1.45, "_np_shots": 4.0}

            tc_ks = dict(
                conn.execute(
                    text(
                        "SELECT name, total FROM team_career_key_stat"
                        " WHERE team_id = :t"
                    ),
                    {"t": ids["team_id"]},
                ).all()
            )
            assert tc_ks == {"Tackles won": 12}

            tc_legacy = dict(
                conn.execute(
                    text(
                        "SELECT name, total FROM team_career_metric WHERE team_id = :t"
                    ),
                    {"t": ids["team_id"]},
                ).all()
            )
            assert tc_legacy == {
                "Progressive passes": 27.0,
                "_ppda_opp_passes": 142.5,
            }

            restored_seeded = conn.execute(
                text(
                    "SELECT stat_name, position FROM stat_group_member"
                    " WHERE group_id = :g ORDER BY position"
                ),
                {"g": ids["group_id"]},
            ).all()
            assert restored_seeded == [("Shots on target", 0), ("npxG", 1)]

            restored_members = conn.execute(
                text(
                    "SELECT stat_name, group_id, position FROM stat_group_member"
                    " WHERE group_id != :g ORDER BY group_id, position"
                ),
                {"g": ids["group_id"]},
            ).all()
            assert [(r[0], r[1], r[2]) for r in restored_members] == [
                (display_by_key[key], gid, pos) for key, gid, pos in original_members
            ]
    finally:
        if seeded:
            with engine.begin() as conn:
                _delete_parent_fixtures(conn, ids)
        command.upgrade(config, "heads")


def test_stat_helpers_lifecycle() -> None:
    suffix = uuid.uuid4().hex[:8]
    g_mid = f"helper_mid_{suffix}"
    g_before = f"helper_before_{suffix}"
    g_after = f"helper_after_{suffix}"
    k_base = f"helper_base_{suffix}"
    k_rated = f"helper_rated_{suffix}"
    k_extra = f"helper_extra_{suffix}"

    with engine.connect() as conn:
        trans = conn.begin()
        try:
            upsert_stat_definitions(conn, [])
            remove_stat_definitions(conn, [])
            remove_stat_placements(conn, [])

            with pytest.raises(ValueError, match="at most one"):
                ensure_stat_group(conn, g_mid, before="Overview", after="Attacking")

            mid_id = ensure_stat_group(conn, g_mid)
            assert ensure_stat_group(conn, g_mid) == mid_id
            before_id = ensure_stat_group(conn, g_before, before=g_mid)
            after_id = ensure_stat_group(conn, g_after, after=g_mid)

            positions = dict(
                conn.execute(
                    text(
                        "SELECT name, position FROM stat_group WHERE id IN (:b, :m, :a)"
                    ),
                    {"b": before_id, "m": mid_id, "a": after_id},
                ).all()
            )
            assert positions[g_before] < positions[g_mid] < positions[g_after]

            upsert_stat_definitions(
                conn,
                [
                    {
                        "key": k_base,
                        "display_name": f"Helper Base {suffix}",
                        "kind": "calculated",
                        "scope": "both",
                        "sort_order": 900,
                    },
                    {
                        "key": k_rated,
                        "display_name": f"Helper Rated {suffix}",
                        "kind": "calculated",
                        "scope": "both",
                        "rated_of_key": k_base,
                        "sort_order": 901,
                    },
                    {
                        "key": k_extra,
                        "display_name": f"Helper Extra {suffix}",
                        "kind": "calculated",
                        "scope": "both",
                        "sort_order": 902,
                    },
                ],
            )

            place_stats(
                conn,
                [
                    (k_base, "missing_group_name", None),
                    (k_base, g_mid, None),
                    (k_base, g_mid, None),
                    (k_extra, g_mid, None),
                    (k_rated, g_mid, k_base),
                    (k_extra, g_after, None),
                ],
            )
            ordered = conn.execute(
                text(
                    "SELECT stat_key, position FROM stat_group_member"
                    " WHERE group_id = :g ORDER BY position"
                ),
                {"g": mid_id},
            ).all()
            assert ordered == [(k_base, 0), (k_rated, 1), (k_extra, 2)]

            remove_stat_placements(conn, [k_rated], group_name="missing_group_name")
            remove_stat_placements(conn, [k_rated], group_name=g_mid)
            compacted = conn.execute(
                text(
                    "SELECT stat_key, position FROM stat_group_member"
                    " WHERE group_id = :g ORDER BY position"
                ),
                {"g": mid_id},
            ).all()
            assert compacted == [(k_base, 0), (k_extra, 1)]

            remove_stat_definitions(conn, [k_rated, k_base, k_extra])
            remaining = conn.execute(
                text("SELECT count(*) FROM stat_definition WHERE key IN (:b, :r, :e)"),
                {"b": k_base, "r": k_rated, "e": k_extra},
            ).scalar_one()
            assert remaining == 0
        finally:
            trans.rollback()
