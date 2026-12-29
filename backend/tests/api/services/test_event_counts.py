"""Stat catalog assembly, formula resolvers, and event-count breakdown tests."""

import uuid

import pytest
from sqlmodel import Session, col, select

from app.api.repositories.stat_catalog import StatCatalogRepository
from app.api.services.event_counts import by_type
from app.api.services.player import _totals as player_totals
from app.api.services.stat_assembly import (
    GOALKEEPING,
    OTHER,
    AssembledStat,
    assemble_stats,
)
from app.api.services.stat_formulas import FORMULA_RESOLVERS
from app.core.models.player_stats import PlayerCareerStats
from app.core.models.stat_definition import StatDefinition, StatKind, StatScope
from app.core.models.stat_group import StatGroupMember
from app.stats.calculators.event_counts import COUNT_RULES, totals

ROWS = [
    ("Pass", "", "", 10),
    ("Pass", "pass_outcome", "Incomplete", 2),
    ("Pass", "pass_outcome", "Out", 1),
    ("Pass", "pass_goal_assist", "true", 1),
    ("Pass", "pass_shot_assist", "true", 2),
    ("Pass", "pass_cross", "true", 3),
    ("Pass", "pass_through_ball", "true", 2),
    ("Pass", "pass_cut_back", "true", 1),
    ("Pass", "pass_switch", "true", 4),
    ("Pass", "pass_aerial_won", "true", 1),
    ("Shot", "", "", 5),
    ("Shot", "shot_outcome", "Goal", 2),
    ("Shot", "shot_outcome", "Saved", 1),
    ("Shot", "shot_outcome", "Saved to Post", 1),
    ("Shot", "shot_outcome", "Saved Off Target", 1),
    ("Shot", "shot_aerial_won", "true", 1),
    ("Clearance", "", "", 2),
    ("Clearance", "clearance_aerial_won", "true", 1),
    ("Miscontrol", "", "", 1),
    ("Miscontrol", "miscontrol_aerial_won", "true", 1),
    ("Ball Recovery", "", "", 5),
    ("Ball Recovery", "ball_recovery_recovery_failure", "true", 2),
    ("Dribble", "", "", 4),
    ("Dribble", "dribble_outcome", "Complete", 3),
    ("Dribble", "dribble_outcome", "Incomplete", 1),
    ("Dispossessed", "", "", 2),
    ("Duel", "", "", 6),
    ("Duel", "duel_type", "Tackle", 4),
    ("Duel", "duel_type", "Aerial Lost", 2),
    ("Duel", "duel_outcome", "Won", 1),
    ("Duel", "duel_outcome", "Success In Play", 1),
    ("Duel", "duel_outcome", "Lost Out", 2),
    ("Dribbled Past", "", "", 2),
    ("Interception", "", "", 2),
    ("Interception", "interception_outcome", "Success", 1),
    ("Foul Committed", "", "", 3),
    ("Foul Committed", "foul_committed_card", "Yellow Card", 1),
    ("Foul Committed", "foul_committed_card", "Second Yellow", 1),
    ("Bad Behaviour", "", "", 2),
    ("Bad Behaviour", "bad_behaviour_card", "Yellow Card", 1),
    ("Bad Behaviour", "bad_behaviour_card", "Red Card", 1),
    ("Goal Keeper", "", "", 13),
    ("Goal Keeper", "goalkeeper_type", "Shot Saved", 1),
    ("Goal Keeper", "goalkeeper_type", "Shot Saved to Post", 1),
    ("Goal Keeper", "goalkeeper_type", "Penalty Saved", 1),
    ("Goal Keeper", "goalkeeper_type", "Shot Faced", 2),
    ("Goal Keeper", "goalkeeper_type", "Goal Conceded", 1),
    ("Goal Keeper", "goalkeeper_type", "Penalty Conceded", 1),
    ("Goal Keeper", "goalkeeper_type", "Collected", 2),
    ("Goal Keeper", "goalkeeper_type", "Punch", 1),
    ("Goal Keeper", "goalkeeper_type", "Keeper Sweeper", 1),
    ("Goal Keeper", "goalkeeper_type", "Smother", 1),
    ("Own Goal Against", "", "", 1),
    ("Own Goal For", "", "", 1),
]


def _make_def(
    key: str,
    display_name: str | None = None,
    *,
    kind: StatKind = StatKind.EVENT_COUNT,
    scope: StatScope = StatScope.BOTH,
    decimal: bool = False,
    ratio: bool = False,
    keeper_only: bool = False,
    rated_of_key: str | None = None,
    is_hidden: bool = False,
    is_active: bool = True,
    sort_order: int = 0,
) -> StatDefinition:
    return StatDefinition(
        key=key,
        display_name=display_name or key,
        kind=kind,
        scope=scope,
        decimal=decimal,
        ratio=ratio,
        keeper_only=keeper_only,
        rated_of_key=rated_of_key,
        is_hidden=is_hidden,
        is_active=is_active,
        sort_order=sort_order,
    )


def _by_key(assembled: list[AssembledStat]) -> dict[str, AssembledStat]:
    return {stat.key: stat for stat in assembled}


def test_event_count_totals_and_team_scope() -> None:
    player_counts = totals(ROWS)
    assert player_counts == {
        "goals": 2,
        "shots": 5,
        "shots_on_target": 4,
        "assists": 1,
        "key_passes": 3,
        "passes": 10,
        "passes_completed": 7,
        "crosses": 3,
        "through_balls": 2,
        "cutbacks": 1,
        "switches": 4,
        "dribbles": 4,
        "dribbles_completed": 3,
        "dispossessed": 2,
        "miscontrols": 1,
        "turnovers": 4,
        "tackles": 4,
        "tackles_won": 2,
        "dribbled_past": 2,
        "aerial_duels": 6,
        "aerial_duels_won": 4,
        "interceptions": 2,
        "interceptions_won": 1,
        "pressures": 0,
        "ball_recoveries": 3,
        "clearances": 2,
        "blocks": 0,
        "fouls_committed": 3,
        "fouls_won": 0,
        "yellow_cards": 2,
        "red_cards": 2,
        "shots_on_target_faced": 5,
        "saves": 3,
        "penalties_saved": 1,
        "claims": 2,
        "punches": 1,
        "sweeper_actions": 1,
        "smothers": 1,
        "own_goals": 1,
    }
    team_counts = totals(ROWS, team=True)
    assert team_counts["opponent_own_goals"] == 1
    assert len(team_counts) == len(COUNT_RULES)


def test_by_type_groups_qualifiers_under_their_type() -> None:
    rows = [
        ("Pass", "", "", 10),
        ("Pass", "pass_outcome", "Out", 1),
        ("Shot", "", "", 5),
        ("Pass", "pass_height", "Ground Pass", 7),
        ("Pass", "pass_outcome", "Incomplete", 2),
    ]
    assert by_type(rows) == [
        (
            ("Pass", "", "", 10),
            [
                ("Pass", "pass_height", "Ground Pass", 7),
                ("Pass", "pass_outcome", "Incomplete", 2),
                ("Pass", "pass_outcome", "Out", 1),
            ],
        ),
        (("Shot", "", "", 5), []),
    ]


def test_every_key_stat_is_placed_in_a_section(db: Session) -> None:
    active_visible = set(
        db.exec(
            select(StatDefinition.key).where(
                col(StatDefinition.is_active).is_(True),
                col(StatDefinition.is_hidden).is_(False),
            )
        ).all()
    )
    placed = set(db.exec(select(StatGroupMember.stat_key)).all())
    assert active_visible <= placed


def test_formula_resolvers_match_active_definitions(db: Session) -> None:
    active_formula_or_column = set(
        db.exec(
            select(StatDefinition.key).where(
                col(StatDefinition.is_active).is_(True),
                col(StatDefinition.kind).in_((StatKind.COLUMN, StatKind.FORMULA)),
            )
        ).all()
    )
    assert set(FORMULA_RESOLVERS) == active_formula_or_column


def test_stat_catalog_repository_orders_definitions_and_maps_layout(
    db: Session,
) -> None:
    repo = StatCatalogRepository(db)
    defs = repo.definitions()
    assert len(defs) == 135
    assert [(d.sort_order, d.key) for d in defs] == sorted(
        (d.sort_order, d.key) for d in defs
    )
    layout = repo.layout()
    assert ("Overview", 0, 0) in layout["goals"] or any(
        group == "Overview" for group, _, _ in layout["goals"]
    )
    assert any(group == "Attacking" for group, _, _ in layout["goals"])


def test_inactive_stat_hidden_from_assembled_output() -> None:
    defs = [
        _make_def("goals", "Goals", sort_order=0),
        _make_def(
            "retired_formula",
            "Retired formula",
            kind=StatKind.FORMULA,
            is_active=False,
            sort_order=1,
        ),
    ]
    assembled = assemble_stats(
        defs,
        {"goals": [("Overview", 0, 0)], "retired_formula": [("Overview", 0, 1)]},
        {"goals": 2.0},
        {},
        team=False,
        keeper=False,
    )
    assert [s.key for s in assembled] == ["goals"]


def test_unplaced_active_stat_orders_in_other() -> None:
    defs = [
        _make_def("saves", "Saves", keeper_only=True, sort_order=0),
        _make_def("goals", "Goals", sort_order=1),
        _make_def("zebra", "Zebra", sort_order=10),
        _make_def("alpha", "Alpha", sort_order=10),
        _make_def("earlier", "Earlier", sort_order=5),
    ]
    layout = {
        "saves": [(GOALKEEPING, 0, 0)],
        "goals": [("Overview", 1, 0)],
    }
    assembled = assemble_stats(
        defs,
        layout,
        {"saves": 3.0, "goals": 2.0, "zebra": 1.0, "alpha": 1.0, "earlier": 1.0},
        {},
        team=True,
        keeper=True,
    )
    assert [(s.key, s.group) for s in assembled] == [
        ("goals", "Overview"),
        ("saves", GOALKEEPING),
        ("earlier", OTHER),
        ("alpha", OTHER),
        ("zebra", OTHER),
    ]


def test_sections_sharing_a_position_stay_apart() -> None:
    layout = {
        "a1": [("Beta", 1, 0)],
        "b1": [("Alpha", 1, 0)],
        "a2": [("Beta", 1, 1)],
        "b2": [("Alpha", 1, 1)],
    }
    defs = [
        _make_def(k, k.upper(), sort_order=i)
        for i, k in enumerate(("a1", "b1", "a2", "b2"))
    ]
    assembled = assemble_stats(defs, layout, {}, {}, team=False, keeper=False)
    assert [s.group for s in assembled] == ["Alpha", "Alpha", "Beta", "Beta"]


def test_assemble_stats_handles_duplicates_missing_values_and_outfield_filtering() -> (
    None
):
    defs = [
        _make_def("goals", "Goals", sort_order=0),
        _make_def("passes", "Passes", sort_order=1),
        _make_def(
            "passes_completed",
            "Passes completed",
            rated_of_key="passes",
            sort_order=2,
        ),
        _make_def("shots", "Shots", sort_order=3),
        _make_def(
            "shots_on_target",
            "Shots on target",
            rated_of_key="shots",
            sort_order=4,
        ),
        _make_def("saves", "Saves", keeper_only=True, sort_order=5),
        _make_def(
            "clean_sheets",
            "Clean sheets",
            kind=StatKind.COLUMN,
            keeper_only=True,
            sort_order=6,
        ),
        _make_def("non_keeper_in_gk_group", "Moved", sort_order=7),
    ]
    layout = {
        "saves": [(GOALKEEPING, 0, 0)],
        "non_keeper_in_gk_group": [(GOALKEEPING, 0, 1)],
        "clean_sheets": [(OTHER, 2, 0)],
        "goals": [("Overview", 1, 0), ("Attacking", 2, 0)],
        "passes": [("Passing", 3, 0)],
        "passes_completed": [("Passing", 3, 1)],
        "shots": [("Attacking", 2, 1)],
        "shots_on_target": [("Attacking", 2, 2)],
    }
    assembled = assemble_stats(
        defs,
        layout,
        {"goals": 3.0, "passes": 4.0},
        {"clean_sheets": 1.0},
        team=False,
        keeper=False,
    )
    assert [(s.key, s.group, s.total, s.pct) for s in assembled] == [
        ("goals", "Overview", 3.0, None),
        ("goals", "Attacking", 3.0, None),
        ("shots", "Attacking", 0.0, None),
        ("shots_on_target", "Attacking", 0.0, None),
        ("passes", "Passing", 4.0, None),
        ("passes_completed", "Passing", 0.0, 0.0),
    ]


def test_zero_denominators_ratios_and_keeper_stats() -> None:
    for key, resolver in FORMULA_RESOLVERS.items():
        assert resolver({}, {}) == 0.0, key

    defs = [
        _make_def(
            "final_third_passes",
            "Final third passes",
            kind=StatKind.CALCULATED,
            scope=StatScope.TEAM,
            rated_of_key="_final_third_passes_total",
            sort_order=0,
        ),
        _make_def(
            "_final_third_passes_total",
            "_final_third_passes_total",
            kind=StatKind.COMPONENT,
            scope=StatScope.TEAM,
            decimal=True,
            is_hidden=True,
            sort_order=1,
        ),
        _make_def(
            "npxg_per_shot",
            "npxG / shot",
            kind=StatKind.FORMULA,
            decimal=True,
            ratio=True,
            sort_order=2,
        ),
        _make_def(
            "saves",
            "Saves",
            keeper_only=True,
            sort_order=3,
        ),
        _make_def(
            "crosses_stopped_pct",
            "Crosses stopped %",
            kind=StatKind.FORMULA,
            decimal=True,
            ratio=True,
            keeper_only=True,
            sort_order=4,
        ),
        _make_def("goals", "Goals", sort_order=5),
    ]
    layout = {
        "saves": [(GOALKEEPING, 0, 0)],
        "crosses_stopped_pct": [(GOALKEEPING, 0, 1)],
        "goals": [("Overview", 1, 0)],
        "npxg_per_shot": [("Finishing", 2, 0)],
        "final_third_passes": [("Progression", 3, 0)],
    }

    team_with_total = _by_key(
        assemble_stats(
            defs,
            layout,
            {"final_third_passes": 30.0, "_final_third_passes_total": 50.0},
            {},
            team=True,
            keeper=True,
        )
    )
    assert team_with_total["final_third_passes"].pct == 60.0
    assert team_with_total["final_third_passes"].rated is True
    assert "_final_third_passes_total" not in team_with_total

    team_zero_base = _by_key(
        assemble_stats(
            defs,
            layout,
            {"final_third_passes": 0.0, "_final_third_passes_total": 0.0},
            {},
            team=True,
            keeper=True,
        )
    )
    assert team_zero_base["final_third_passes"].pct is None

    outfield = _by_key(
        assemble_stats(
            defs,
            layout,
            {"goals": 2.0, "saves": 3.0},
            {},
            team=False,
            keeper=False,
        )
    )
    assert "saves" not in outfield
    assert "crosses_stopped_pct" not in outfield
    assert "final_third_passes" not in outfield

    career_row = PlayerCareerStats(
        player_id=uuid.uuid4(),
        appearances=2,
        minutes_played=180.0,
        xg=1.0,
        minutes_in_goal=45.0,
        goals_conceded=1,
        clean_sheets=0,
        xg_faced=1.2,
    )
    totals_view = player_totals(
        career_row,
        [],
        {
            "goals": 2.0,
            "saves": 3.0,
            "claims": 1.0,
            "_gk_crosses_faced": 4.0,
            "npxg": 0.6,
            "_np_shots": 2.0,
        },
        defs,
        layout,
        keeper=True,
    )
    by_name = {s.name: s for s in totals_view.key_stats}
    assert by_name["npxG / shot"].total == 0.3
    assert by_name["npxG / shot"].per_90 == 0.3
    assert by_name["npxG / shot"].per_match == 0.3
    assert by_name["Saves"].total == 3.0
    assert by_name["Saves"].per_90 == 6.0
    assert by_name["Saves"].per_match == 1.5
    assert by_name["Crosses stopped %"].total == 25.0
    assert by_name["Crosses stopped %"].per_90 == 25.0
    assert by_name["Crosses stopped %"].per_match == 25.0
    assert by_name["Goals"].per_90 == 1.0


def test_formula_resolvers_values() -> None:
    stored = {
        "shots_on_target_faced": 5.0,
        "saves": 3.0,
        "claims": 2.0,
        "gk_launches": 5.0,
        "_gk_crosses_faced": 8.0,
        "_gk_passes_total": 20.0,
        "_gk_sweeper_x_sum": 52.0,
        "_gk_sweeper_count": 4.0,
        "non_penalty_goals": 3.0,
        "npxg": 2.0,
        "_np_shots": 10.0,
        "_shot_distance_sum": 150.0,
        "_shot_distance_count": 10.0,
        "_possession_seconds": 30.0,
        "_match_possession_seconds": 50.0,
        "_possessions": 5.0,
        "_possession_passes": 20.0,
        "_direct_forward_yards": 40.0,
        "_direct_seconds": 25.0,
        "tackles": 3.0,
        "tackles_won": 2.0,
        "dribbled_past": 1.0,
        "interceptions": 4.0,
        "pressures": 10.0,
        "_def_action_x_sum": 250.0,
        "_def_action_count": 5.0,
        "_ppda_opp_passes": 40.0,
        "_ppda_def_actions": 8.0,
        "_padj_opp_poss_seconds": 25.0,
        "_padj_match_poss_seconds": 100.0,
        "_shot_congestion_sum": 6.0,
        "_shot_congestion_count": 4.0,
        "team_goals_on_pitch": 3.0,
        "opp_goals_on_pitch": 1.0,
        "team_xg_on_pitch": 2.4,
        "opp_xg_on_pitch": 0.9,
    }
    cols = {
        "xg": 2.5,
        "xga": 1.8,
        "clean_sheets": 1.0,
        "goals_conceded": 3.0,
        "xg_faced": 2.5,
    }
    results = {
        key: resolver(stored, cols) for key, resolver in FORMULA_RESOLVERS.items()
    }
    assert results == {
        "xg": 2.5,
        "xga": 1.8,
        "clean_sheets": 1.0,
        "goals_conceded": 3.0,
        "xg_faced": 2.5,
        "goals_prevented": 0.5,
        "crosses_stopped_pct": 25.0,
        "gk_launch_pct": 25.0,
        "avg_sweeper_distance": 13.0,
        "npg_minus_npxg": 1.0,
        "npxg_per_shot": 0.2,
        "avg_shot_distance": 15.0,
        "possession_pct": 60.0,
        "passes_per_possession": 4.0,
        "avg_possession_seconds": 6.0,
        "direct_speed": 1.6,
        "challenge_win_pct": 50.0,
        "avg_def_action_height": 50.0,
        "ppda": 5.0,
        "padj_tackles": 6.0,
        "padj_interceptions": 8.0,
        "padj_pressures": 20.0,
        "avg_shot_congestion": 1.5,
        "on_pitch_gd": 2.0,
        "on_pitch_xg_diff": pytest.approx(1.5),
    }
