"""Unified stat_definition catalog and *_stat_value tables.

Revision ID: e5f6a1b2c3d4
Revises: d4e5f6a1b2c3
Create Date: 2026-12-28 19:00:00.000000
"""

from typing import Any

import sqlalchemy as sa
from alembic import op

from app.alembic.stat_helpers import upsert_stat_definitions

revision = "e5f6a1b2c3d4"
down_revision = "d4e5f6a1b2c3"
branch_labels = None
depends_on = None


def _build_definitions() -> list[dict[str, Any]]:
    event_counts = (
        ("goals", "Goals", "both", False, None),
        ("shots", "Shots", "both", False, None),
        ("shots_on_target", "Shots on target", "both", False, "shots"),
        ("assists", "Assists", "both", False, None),
        ("key_passes", "Key passes", "both", False, None),
        ("passes", "Passes", "both", False, None),
        ("passes_completed", "Passes completed", "both", False, "passes"),
        ("crosses", "Crosses", "both", False, None),
        ("through_balls", "Through balls", "both", False, None),
        ("cutbacks", "Cutbacks", "both", False, None),
        ("switches", "Switches", "both", False, None),
        ("dribbles", "Dribbles", "both", False, None),
        ("dribbles_completed", "Dribbles completed", "both", False, "dribbles"),
        ("dispossessed", "Dispossessed", "both", False, None),
        ("miscontrols", "Miscontrols", "both", False, None),
        ("turnovers", "Turnovers", "both", False, None),
        ("tackles", "Tackles", "both", False, None),
        ("tackles_won", "Tackles won", "both", False, "tackles"),
        ("dribbled_past", "Dribbled past", "both", False, None),
        ("aerial_duels", "Aerial duels", "both", False, None),
        ("aerial_duels_won", "Aerial duels won", "both", False, "aerial_duels"),
        ("interceptions", "Interceptions", "both", False, None),
        ("interceptions_won", "Interceptions won", "both", False, "interceptions"),
        ("pressures", "Pressures", "both", False, None),
        ("ball_recoveries", "Ball recoveries", "both", False, None),
        ("clearances", "Clearances", "both", False, None),
        ("blocks", "Blocks", "both", False, None),
        ("fouls_committed", "Fouls committed", "both", False, None),
        ("fouls_won", "Fouls won", "both", False, None),
        ("yellow_cards", "Yellow cards", "both", False, None),
        ("red_cards", "Red cards", "both", False, None),
        ("shots_on_target_faced", "Shots on target faced", "both", True, None),
        ("saves", "Saves", "both", True, "shots_on_target_faced"),
        ("penalties_saved", "Penalties saved", "both", True, None),
        ("claims", "Claims", "both", True, None),
        ("punches", "Punches", "both", True, None),
        ("sweeper_actions", "Sweeper actions", "both", True, None),
        ("smothers", "Smothers", "both", True, None),
        ("own_goals", "Own goals", "both", False, None),
        ("opponent_own_goals", "Opponent own goals", "team", False, None),
    )

    calculated = (
        ("crosses_completed", "Crosses completed", "both", False, False, "crosses"),
        ("progressive_passes", "Progressive passes", "both", False, False, None),
        (
            "progressive_pass_distance",
            "Progressive pass distance",
            "both",
            True,
            False,
            None,
        ),
        (
            "progressive_passes_received",
            "Progressive passes received",
            "player",
            False,
            False,
            None,
        ),
        ("progressive_carries", "Progressive carries", "both", False, False, None),
        (
            "progressive_carry_distance",
            "Progressive carry distance",
            "both",
            True,
            False,
            None,
        ),
        (
            "passes_into_final_third",
            "Passes into final third",
            "both",
            False,
            False,
            None,
        ),
        (
            "carries_into_final_third",
            "Carries into final third",
            "both",
            False,
            False,
            None,
        ),
        (
            "passes_into_penalty_area",
            "Passes into penalty area",
            "both",
            False,
            False,
            None,
        ),
        (
            "carries_into_penalty_area",
            "Carries into penalty area",
            "both",
            False,
            False,
            None,
        ),
        ("deep_completions", "Deep completions", "both", False, False, None),
        ("opponents_bypassed", "Opponents bypassed", "both", False, False, None),
        (
            "final_third_passes",
            "Final third passes",
            "team",
            False,
            False,
            "_final_third_passes_total",
        ),
        ("touches_def_3rd", "Touches (Def 3rd)", "both", False, False, None),
        ("touches_mid_3rd", "Touches (Mid 3rd)", "both", False, False, None),
        ("touches_att_3rd", "Touches (Att 3rd)", "both", False, False, None),
        ("touches_att_pen", "Touches (Att Pen)", "both", False, False, None),
        ("xag", "xAG", "both", True, False, None),
        ("sca", "SCA", "both", False, False, None),
        ("gca", "GCA", "both", False, False, None),
        ("big_chances_created", "Big chances created", "both", False, False, None),
        ("non_penalty_goals", "Non-penalty goals", "both", False, False, None),
        ("npxg", "npxG", "both", True, False, None),
        ("big_chances", "Big chances", "both", False, False, None),
        ("penalties", "Penalties", "both", False, False, None),
        ("penalties_scored", "Penalties scored", "both", False, False, "penalties"),
        ("open_play_shots", "Open-play shots", "both", False, False, None),
        ("open_play_xg", "Open-play xG", "both", True, False, None),
        ("set_piece_shots", "Set-piece shots", "both", False, False, None),
        ("set_piece_xg", "Set-piece xG", "both", True, False, None),
        ("short_passes", "Short passes", "both", False, False, None),
        (
            "short_passes_completed",
            "Short passes completed",
            "both",
            False,
            False,
            "short_passes",
        ),
        ("medium_passes", "Medium passes", "both", False, False, None),
        (
            "medium_passes_completed",
            "Medium passes completed",
            "both",
            False,
            False,
            "medium_passes",
        ),
        ("long_passes", "Long passes", "both", False, False, None),
        (
            "long_passes_completed",
            "Long passes completed",
            "both",
            False,
            False,
            "long_passes",
        ),
        ("passes_under_pressure", "Passes under pressure", "both", False, False, None),
        (
            "passes_under_pressure_completed",
            "Passes under pressure completed",
            "both",
            False,
            False,
            "passes_under_pressure",
        ),
        ("pressure_regains", "Pressure regains", "both", False, False, None),
        ("counterpress_regains", "Counterpress regains", "both", False, False, None),
        ("high_turnovers", "High turnovers", "both", False, False, None),
        (
            "high_turnovers_to_shot",
            "High turnovers to shot",
            "both",
            False,
            False,
            None,
        ),
        ("gk_launches", "GK launches", "both", False, True, None),
        (
            "gk_launches_completed",
            "GK launches completed",
            "both",
            False,
            True,
            "gk_launches",
        ),
        ("team_goals_on_pitch", "Team goals on pitch", "player", False, False, None),
        ("opp_goals_on_pitch", "Opp goals on pitch", "player", False, False, None),
        ("team_xg_on_pitch", "Team xG on pitch", "player", True, False, None),
        ("opp_xg_on_pitch", "Opp xG on pitch", "player", True, False, None),
    )

    columns = (
        ("xg", "xG", "both", True, False),
        ("xga", "xGA", "team", True, False),
        ("clean_sheets", "Clean sheets", "both", False, True),
        ("goals_conceded", "Goals conceded", "both", False, True),
        ("xg_faced", "xG faced", "both", True, True),
    )

    formulas = (
        ("goals_prevented", "Goals prevented", "both", True, False, True),
        ("npg_minus_npxg", "npG - npxG", "both", True, False, False),
        ("npxg_per_shot", "npxG / shot", "both", True, True, False),
        ("avg_shot_distance", "Avg shot distance", "both", True, True, False),
        ("possession_pct", "Possession %", "team", True, True, False),
        ("passes_per_possession", "Passes / possession", "team", True, True, False),
        ("avg_possession_seconds", "Avg possession (s)", "team", True, True, False),
        ("direct_speed", "Direct speed (yd/s)", "team", True, True, False),
        ("challenge_win_pct", "Challenge win %", "both", True, True, False),
        ("avg_def_action_height", "Avg def action height", "both", True, True, False),
        ("ppda", "PPDA", "team", True, True, False),
        ("padj_tackles", "PAdj tackles", "both", True, False, False),
        ("padj_interceptions", "PAdj interceptions", "both", True, False, False),
        ("padj_pressures", "PAdj pressures", "both", True, False, False),
        ("crosses_stopped_pct", "Crosses stopped %", "both", True, True, True),
        ("gk_launch_pct", "GK launch %", "both", True, True, True),
        ("avg_sweeper_distance", "Avg sweeper distance", "both", True, True, True),
        ("avg_shot_congestion", "Avg shot congestion", "both", True, True, False),
        ("on_pitch_gd", "On-pitch GD", "player", False, False, False),
        ("on_pitch_xg_diff", "On-pitch xG diff", "player", True, False, False),
    )

    components = (
        ("_final_third_passes_total", "team"),
        ("_ppda_opp_passes", "team"),
        ("_ppda_def_actions", "team"),
        ("_possession_seconds", "team"),
        ("_match_possession_seconds", "team"),
        ("_possessions", "team"),
        ("_possession_passes", "team"),
        ("_direct_forward_yards", "team"),
        ("_direct_seconds", "team"),
        ("_np_shots", "both"),
        ("_shot_distance_sum", "both"),
        ("_shot_distance_count", "both"),
        ("_def_action_x_sum", "both"),
        ("_def_action_count", "both"),
        ("_padj_opp_poss_seconds", "both"),
        ("_padj_match_poss_seconds", "both"),
        ("_gk_crosses_faced", "both"),
        ("_gk_passes_total", "both"),
        ("_gk_sweeper_x_sum", "both"),
        ("_gk_sweeper_count", "both"),
        ("_shot_congestion_sum", "both"),
        ("_shot_congestion_count", "both"),
    )

    rows: list[dict[str, Any]] = []
    for key, display_name, scope, keeper_only, rated_of_key in event_counts:
        rows.append(
            {
                "key": key,
                "display_name": display_name,
                "kind": "event_count",
                "scope": scope,
                "decimal": False,
                "ratio": False,
                "keeper_only": keeper_only,
                "rated_of_key": rated_of_key,
                "is_hidden": False,
                "is_active": True,
                "sort_order": len(rows),
            }
        )
    for key, display_name, scope, decimal, keeper_only, rated_of_key in calculated:
        rows.append(
            {
                "key": key,
                "display_name": display_name,
                "kind": "calculated",
                "scope": scope,
                "decimal": decimal,
                "ratio": False,
                "keeper_only": keeper_only,
                "rated_of_key": rated_of_key,
                "is_hidden": False,
                "is_active": True,
                "sort_order": len(rows),
            }
        )
    for key, display_name, scope, decimal, keeper_only in columns:
        rows.append(
            {
                "key": key,
                "display_name": display_name,
                "kind": "column",
                "scope": scope,
                "decimal": decimal,
                "ratio": False,
                "keeper_only": keeper_only,
                "rated_of_key": None,
                "is_hidden": False,
                "is_active": True,
                "sort_order": len(rows),
            }
        )
    for key, display_name, scope, decimal, ratio, keeper_only in formulas:
        rows.append(
            {
                "key": key,
                "display_name": display_name,
                "kind": "formula",
                "scope": scope,
                "decimal": decimal,
                "ratio": ratio,
                "keeper_only": keeper_only,
                "rated_of_key": None,
                "is_hidden": False,
                "is_active": True,
                "sort_order": len(rows),
            }
        )
    for key, scope in components:
        rows.append(
            {
                "key": key,
                "display_name": key,
                "kind": "component",
                "scope": scope,
                "decimal": True,
                "ratio": False,
                "keeper_only": False,
                "rated_of_key": None,
                "is_hidden": True,
                "is_active": True,
                "sort_order": len(rows),
            }
        )
    return rows


_VALUE_TABLES = (
    (
        "player_match_stat_value",
        "player_match_key_stat",
        "player_match_metric",
        ("player_id", "match_id"),
        "player_match_stats",
    ),
    (
        "player_competition_season_stat_value",
        "player_competition_season_key_stat",
        "player_competition_season_metric",
        ("player_id", "competition_season_id"),
        "player_competition_season_stats",
    ),
    (
        "player_career_stat_value",
        "player_career_key_stat",
        "player_career_metric",
        ("player_id",),
        "player_career_stats",
    ),
    (
        "team_match_stat_value",
        "team_match_key_stat",
        "team_match_metric",
        ("team_id", "match_id"),
        "team_match_stats",
    ),
    (
        "team_competition_season_stat_value",
        "team_competition_season_key_stat",
        "team_competition_season_metric",
        ("team_id", "competition_season_id"),
        "team_competition_season_stats",
    ),
    (
        "team_career_stat_value",
        "team_career_key_stat",
        "team_career_metric",
        ("team_id",),
        "team_career_stats",
    ),
)


def _create_legacy_table(
    table_name: str,
    pk_cols: tuple[str, ...],
    parent_table: str,
    value_type: sa.types.TypeEngine[Any],
) -> None:
    columns: list[sa.Column[Any]] = [
        sa.Column(col, sa.Uuid(), nullable=False) for col in pk_cols
    ]
    columns.append(sa.Column("name", sa.String(length=100), nullable=False))
    columns.append(sa.Column("total", value_type, nullable=False))
    op.create_table(
        table_name,
        *columns,
        sa.ForeignKeyConstraint(
            list(pk_cols),
            [f"{parent_table}.{col}" for col in pk_cols],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(*pk_cols, "name"),
    )


def upgrade() -> None:
    op.create_table(
        "stat_definition",
        sa.Column("key", sa.String(length=100), nullable=False),
        sa.Column("display_name", sa.String(length=100), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("scope", sa.String(length=10), nullable=False),
        sa.Column(
            "decimal", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "ratio", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "keeper_only", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("rated_of_key", sa.String(length=100), nullable=True),
        sa.Column(
            "is_hidden", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.Column("sort_order", sa.Integer(), nullable=False),
        sa.CheckConstraint(
            "kind IN ('event_count', 'calculated', 'column', 'formula', 'component')",
            name="ck_stat_definition_kind",
        ),
        sa.CheckConstraint(
            "scope IN ('both', 'player', 'team')",
            name="ck_stat_definition_scope",
        ),
        sa.ForeignKeyConstraint(
            ["rated_of_key"],
            ["stat_definition.key"],
            ondelete="RESTRICT",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_index(
        "uq_stat_definition_visible_display_name",
        "stat_definition",
        ["display_name"],
        unique=True,
        postgresql_where=sa.text("NOT is_hidden"),
    )

    conn = op.get_bind()
    upsert_stat_definitions(conn, _build_definitions())

    for new_table, key_stat_table, legacy_float_table, pk_cols, parent_table in _VALUE_TABLES:
        columns: list[sa.Column[Any]] = [
            sa.Column(col, sa.Uuid(), nullable=False) for col in pk_cols
        ]
        columns.append(sa.Column("stat_key", sa.String(length=100), nullable=False))
        columns.append(sa.Column("total", sa.Float(), nullable=False))
        op.create_table(
            new_table,
            *columns,
            sa.ForeignKeyConstraint(
                list(pk_cols),
                [f"{parent_table}.{col}" for col in pk_cols],
                ondelete="CASCADE",
            ),
            sa.ForeignKeyConstraint(
                ["stat_key"],
                ["stat_definition.key"],
                ondelete="RESTRICT",
                onupdate="CASCADE",
            ),
            sa.PrimaryKeyConstraint(*pk_cols, "stat_key"),
        )

        pk_list = ", ".join(pk_cols)
        old_pk_list = ", ".join(f"old.{col}" for col in pk_cols)
        conn.execute(
            sa.text(
                f"INSERT INTO {new_table} ({pk_list}, stat_key, total)"
                f" SELECT {old_pk_list}, sd.key, old.total::double precision"
                f" FROM {key_stat_table} old"
                " JOIN stat_definition sd"
                "   ON sd.display_name = old.name AND sd.kind = 'event_count'"
            )
        )
        conn.execute(
            sa.text(
                f"INSERT INTO {new_table} ({pk_list}, stat_key, total)"
                f" SELECT {old_pk_list}, sd.key, old.total"
                f" FROM {legacy_float_table} old"
                " JOIN stat_definition sd"
                "   ON (sd.display_name = old.name AND sd.kind = 'calculated')"
                "   OR (sd.key = old.name AND sd.kind = 'component')"
            )
        )

    op.add_column(
        "stat_group_member",
        sa.Column("stat_key", sa.String(length=100), nullable=True),
    )
    conn.execute(
        sa.text(
            "UPDATE stat_group_member m"
            " SET stat_key = sd.key"
            " FROM stat_definition sd"
            " WHERE sd.display_name = m.stat_name AND NOT sd.is_hidden"
        )
    )
    op.alter_column("stat_group_member", "stat_key", nullable=False)
    op.drop_constraint("stat_group_member_pkey", "stat_group_member", type_="primary")
    op.create_primary_key(
        "stat_group_member_pkey", "stat_group_member", ["stat_key", "group_id"]
    )
    op.create_foreign_key(
        "stat_group_member_stat_key_fkey",
        "stat_group_member",
        "stat_definition",
        ["stat_key"],
        ["key"],
        ondelete="CASCADE",
        onupdate="CASCADE",
    )
    op.drop_column("stat_group_member", "stat_name")

    for _, key_stat_table, legacy_float_table, _, _ in _VALUE_TABLES:
        op.drop_table(legacy_float_table)
        op.drop_table(key_stat_table)


def downgrade() -> None:
    conn = op.get_bind()

    for new_table, key_stat_table, legacy_float_table, pk_cols, parent_table in _VALUE_TABLES:
        _create_legacy_table(key_stat_table, pk_cols, parent_table, sa.Integer())
        _create_legacy_table(legacy_float_table, pk_cols, parent_table, sa.Float())

        pk_list = ", ".join(pk_cols)
        old_pk_list = ", ".join(f"old.{col}" for col in pk_cols)
        conn.execute(
            sa.text(
                f"INSERT INTO {key_stat_table} ({pk_list}, name, total)"
                f" SELECT {old_pk_list}, sd.display_name, old.total::integer"
                f" FROM {new_table} old"
                " JOIN stat_definition sd ON sd.key = old.stat_key"
                " WHERE sd.kind = 'event_count'"
            )
        )
        conn.execute(
            sa.text(
                f"INSERT INTO {legacy_float_table} ({pk_list}, name, total)"
                f" SELECT {old_pk_list}, sd.display_name, old.total"
                f" FROM {new_table} old"
                " JOIN stat_definition sd ON sd.key = old.stat_key"
                " WHERE sd.kind IN ('calculated', 'component')"
            )
        )

    op.add_column(
        "stat_group_member",
        sa.Column("stat_name", sa.String(length=100), nullable=True),
    )
    conn.execute(
        sa.text(
            "UPDATE stat_group_member m"
            " SET stat_name = sd.display_name"
            " FROM stat_definition sd"
            " WHERE sd.key = m.stat_key"
        )
    )
    op.alter_column("stat_group_member", "stat_name", nullable=False)
    op.drop_constraint(
        "stat_group_member_stat_key_fkey", "stat_group_member", type_="foreignkey"
    )
    op.drop_constraint("stat_group_member_pkey", "stat_group_member", type_="primary")
    op.create_primary_key(
        "stat_group_member_pkey", "stat_group_member", ["stat_name", "group_id"]
    )
    op.drop_column("stat_group_member", "stat_key")

    for new_table, _, _, _, _ in _VALUE_TABLES:
        op.drop_table(new_table)

    op.drop_index(
        "uq_stat_definition_visible_display_name", table_name="stat_definition"
    )
    op.drop_table("stat_definition")
