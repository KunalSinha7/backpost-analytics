"""Key stats and breakdown grouping (#166), from hand-built count rows: each
definition's exact StatsBomb strings, `minus` terms and percentages."""

import pytest
from sqlmodel import Session, select

from app.api.services.event_counts import (
    DECIMAL,
    GOALKEEPING,
    KEEPER_STATS,
    KEY_STATS,
    OTHER,
    RATED,
    RATIO_STATS,
    by_type,
    context_stats,
    defending,
    finishing,
    goalkeeping,
    in_sections,
    key_stats,
    metric_stats,
    possession,
    section_last,
    with_values,
    without_keeping,
)
from app.core.key_stats import totals
from app.core.metrics import METRICS
from app.core.models.stat_group import StatGroupMember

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


def test_key_stats() -> None:
    stats = {name: (total, pct) for name, total, pct in key_stats(totals(ROWS))}
    assert stats == {
        "Goals": (2, None),
        "Shots": (5, None),
        # Saved Off Target is off target.
        "Shots on target": (4, 80.0),
        "Assists": (1, None),
        "Key passes": (3, None),
        "Passes": (10, None),
        # Every pass with an outcome is incomplete.
        "Passes completed": (7, 70.0),
        "Crosses": (3, None),
        "Through balls": (2, None),
        "Cutbacks": (1, None),
        "Switches": (4, None),
        "Dribbles": (4, None),
        "Dribbles completed": (3, 75.0),
        "Dispossessed": (2, None),
        "Miscontrols": (1, None),
        "Turnovers": (4, None),
        "Tackles": (4, None),
        "Tackles won": (2, 50.0),
        "Dribbled past": (2, None),
        # 2 Aerial Lost + 4 aerial wins across Pass/Shot/Clearance/Miscontrol.
        "Aerial duels": (6, None),
        "Aerial duels won": (4, 66.7),
        "Interceptions": (2, None),
        "Interceptions won": (1, 50.0),
        "Pressures": (0, None),
        # 5 Ball Recovery events less 2 recovery failures.
        "Ball recoveries": (3, None),
        "Clearances": (2, None),
        "Blocks": (0, None),
        "Fouls committed": (3, None),
        "Fouls won": (0, None),
        # Bench cards (Bad Behaviour) count; a second yellow is a red.
        "Yellow cards": (2, None),
        "Red cards": (2, None),
        # Saves and goals past the keeper; Shot Faced (off target, or blocked)
        # is neither.
        "Shots on target faced": (5, None),
        "Saves": (3, 60.0),
        "Penalties saved": (1, None),
        "Claims": (2, None),
        "Punches": (1, None),
        "Sweeper actions": (1, None),
        "Smothers": (1, None),
        "Own goals": (1, None),
    }


def test_team_only_stats_are_for_teams() -> None:
    team = {
        name: total for name, total, _ in key_stats(totals(ROWS, team=True), team=True)
    }
    assert team["Opponent own goals"] == 1
    assert len(team) == len(KEY_STATS)


@pytest.mark.parametrize("rows", [[], [("Shot", "", "", 0)]])
def test_no_percentage_without_a_base(rows: list) -> None:
    stats = {name: pct for name, _, pct in key_stats(totals(rows))}
    assert stats["Shots on target"] is None
    assert stats["Passes completed"] is None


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


def test_in_sections_orders_by_section_then_position() -> None:
    layout = {
        "Tackles": [("Defense", 2, 0)],
        "Goals": [("Overview", 0, 1), ("Attacking", 1, 0)],
    }
    stats = [("Goals", 3, None), ("Mystery", 1, None), ("Tackles", 2, 50.0)]
    assert in_sections(stats, layout) == [
        ("Goals", "Overview", 3, None),
        # In two sections: once in each.
        ("Goals", "Attacking", 3, None),
        ("Tackles", "Defense", 2, 50.0),
        # Not in the stat_group tables: shown last, not hidden.
        ("Mystery", OTHER, 1, None),
    ]


def test_every_key_stat_is_placed_in_a_section(db: Session) -> None:
    """The migration's seed covers the catalog; a stat added later without a
    row would land in "Other"."""
    placed = set(db.exec(select(StatGroupMember.stat_name)).all())
    # Plus the registered metrics and values from the stats rows placed like key stats.
    assert placed == (
        {s.name for s in KEY_STATS}
        | {m.name for m in METRICS}
        | {
            "xG",
            "xGA",
            "Clean sheets",
            "Goals conceded",
            "xG faced",
            "Goals prevented",
            "npG - npxG",
            "npxG / shot",
            "Avg shot distance",
            "Possession %",
            "Passes / possession",
            "Avg possession (s)",
            "Direct speed (yd/s)",
            "Challenge win %",
            "Avg def action height",
            "PPDA",
            "PAdj tackles",
            "PAdj interceptions",
            "PAdj pressures",
            "Crosses stopped %",
            "GK launch %",
            "Avg sweeper distance",
            "Avg shot congestion",
            "On-pitch GD",
            "On-pitch xG diff",
        }
    )


def test_goalkeeping_values_and_goals_prevented() -> None:
    # 5 on-target shots faced, 3 saved: 2 scored past the keeper.
    stored = {"Shots on target faced": 5, "Saves": 3, "Claims": 2}
    assert goalkeeping(
        stored,
        clean_sheets=1,
        goals_conceded=3,
        xg_faced=2.5,
        metrics={
            "_gk_crosses_faced": 8.0,
            "GK launches": 5.0,
            "_gk_passes_total": 20.0,
            "_gk_sweeper_x_sum": 52.0,
            "_gk_sweeper_count": 4.0,
        },
    ) == {
        "Clean sheets": 1,
        # Conceded counts an own goal; goals prevented doesn't, as it has no xG.
        "Goals conceded": 3,
        "xG faced": 2.5,
        "Goals prevented": 0.5,
        "Crosses stopped %": 25.0,
        "GK launch %": 25.0,
        "Avg sweeper distance": 13.0,
    }
    assert goalkeeping(
        {"Shots on target faced": 0, "Saves": 0},
        clean_sheets=0,
        goals_conceded=0,
        xg_faced=0.0,
    ) == {
        "Clean sheets": 0,
        "Goals conceded": 0,
        "xG faced": 0.0,
        "Goals prevented": 0.0,
        "Crosses stopped %": 0.0,
        "GK launch %": 0.0,
        "Avg sweeper distance": 0.0,
    }


def test_keeper_stats_are_the_goalkeeping_values_and_keeper_events() -> None:
    assert {
        "Clean sheets",
        "Goals prevented",
        "Saves",
        "Claims",
        "Crosses stopped %",
        "GK launch %",
        "Avg sweeper distance",
        "GK launches",
        "GK launches completed",
    } <= KEEPER_STATS
    assert not {"Goals", "Passes", "Tackles"} & KEEPER_STATS


def test_an_outfield_player_loses_keeper_stats_in_any_section() -> None:
    placed = [
        ("Saves", GOALKEEPING, 3, None),
        ("Goals", "Overview", 2, None),
        # Moved by hand out of Goalkeeping: still a keeper stat.
        ("Clean sheets", OTHER, 0, None),
    ]
    assert without_keeping(placed) == [("Goals", "Overview", 2, None)]


def test_a_section_moved_last_stays_before_other() -> None:
    placed = [
        ("Saves", GOALKEEPING, 3, None),
        ("Goals", "Overview", 2, None),
        ("Mystery", OTHER, 1, None),
    ]
    assert section_last(placed, GOALKEEPING) == [placed[1], placed[0], placed[2]]


def test_sections_sharing_a_position_stay_apart() -> None:
    layout = {
        "A1": [("Beta", 1, 0)],
        "B1": [("Alpha", 1, 0)],
        "A2": [("Beta", 1, 1)],
        "B2": [("Alpha", 1, 1)],
    }
    stats = [(n, 0, None) for n in ("A1", "B1", "A2", "B2")]
    assert [g for _, g, _, _ in in_sections(stats, layout)] == [
        "Alpha",
        "Alpha",
        "Beta",
        "Beta",
    ]


def test_rated_stats_are_the_ones_with_a_base() -> None:
    assert {"Passes completed", "Shots on target"} <= RATED
    assert "Passes" not in RATED


def test_stored_totals_missing_a_stat_read_as_zero() -> None:
    stats = {name: (total, pct) for name, total, pct in key_stats({"Passes": 4})}
    assert stats["Passes"] == (4, None)
    # No completed passes stored: 0 of 4.
    assert stats["Passes completed"] == (0, 0.0)


def test_with_values_adds_xg_first_without_a_percentage() -> None:
    # Unrounded: the API rounds the total, rates use the exact value.
    stats = with_values([("Goals", 2, None)], {"xG": 1.234})
    assert stats == [("xG", 1.234, None), ("Goals", 2, None)]


def test_metric_stats_and_flags() -> None:
    player = {
        name: (total, pct)
        for name, total, pct in metric_stats(
            {"Crosses completed": 2.0, "Progressive passes": 4.0},
            {"Crosses": 5},
        )
    }
    assert player["Crosses completed"] == (2.0, 40.0)
    assert player["Progressive passes"] == (4.0, None)
    assert "Progressive passes received" in player
    assert "Final third passes" not in player

    team = {
        name: (total, pct)
        for name, total, pct in metric_stats(
            {
                "Crosses completed": 0.0,
                "Final third passes": 30.0,
                "_final_third_passes_total": 50.0,
            },
            {"Crosses": 0},
            team=True,
        )
    }
    assert team["Crosses completed"] == (0.0, None)
    assert team["Final third passes"] == (30.0, 60.0)
    assert "Progressive passes received" not in team

    team_zero = {
        name: (total, pct)
        for name, total, pct in metric_stats(
            {"_final_third_passes_total": 50.0},
            {},
            team=True,
        )
    }
    assert team_zero["Final third passes"] == (0.0, 0.0)

    team_empty = {
        name: (total, pct) for name, total, pct in metric_stats({}, {}, team=True)
    }
    assert team_empty["Final third passes"] == (0.0, None)

    assert "Crosses completed" in RATED
    assert "Final third passes" in RATED
    assert "Penalties scored" in RATED
    assert "Short passes completed" in RATED
    assert "Medium passes completed" in RATED
    assert "Long passes completed" in RATED
    assert "Passes under pressure completed" in RATED
    assert "Progressive pass distance" in DECIMAL
    assert "Progressive carry distance" in DECIMAL
    assert "xAG" in DECIMAL
    assert "npxG" in DECIMAL
    assert "Open-play xG" in DECIMAL
    assert "Set-piece xG" in DECIMAL
    assert "GK launches completed" in RATED
    assert "GK launches" not in DECIMAL
    assert "GK launches completed" not in DECIMAL
    assert "Team goals on pitch" not in DECIMAL
    assert "Opp goals on pitch" not in DECIMAL
    assert "Team xG on pitch" in DECIMAL
    assert "Opp xG on pitch" in DECIMAL
    assert "On-pitch GD" not in DECIMAL
    assert "On-pitch xG diff" in DECIMAL
    assert RATIO_STATS == frozenset(
        {
            "npxG / shot",
            "Avg shot distance",
            "Possession %",
            "Passes / possession",
            "Avg possession (s)",
            "Direct speed (yd/s)",
            "Challenge win %",
            "Avg def action height",
            "PPDA",
            "Crosses stopped %",
            "GK launch %",
            "Avg sweeper distance",
            "Avg shot congestion",
        }
    )
    for stat in (
        "npG - npxG",
        "npxG / shot",
        "Avg shot distance",
        "Possession %",
        "Passes / possession",
        "Avg possession (s)",
        "Direct speed (yd/s)",
        "Challenge win %",
        "Avg def action height",
        "PPDA",
        "PAdj tackles",
        "PAdj interceptions",
        "PAdj pressures",
        "Crosses stopped %",
        "GK launch %",
        "Avg sweeper distance",
        "Avg shot congestion",
        "On-pitch xG diff",
    ):
        assert stat in DECIMAL


def test_possession_values_and_zero_denominators() -> None:
    assert possession(
        {
            "_possession_seconds": 30.0,
            "_match_possession_seconds": 50.0,
            "_possessions": 5.0,
            "_possession_passes": 20.0,
            "_direct_forward_yards": 40.0,
            "_direct_seconds": 25.0,
        }
    ) == {
        "Possession %": 60.0,
        "Passes / possession": 4.0,
        "Avg possession (s)": 6.0,
        "Direct speed (yd/s)": 1.6,
    }
    assert possession({}) == {
        "Possession %": 0.0,
        "Passes / possession": 0.0,
        "Avg possession (s)": 0.0,
        "Direct speed (yd/s)": 0.0,
    }


def test_defending_values_and_zero_denominators() -> None:
    key = {
        "Tackles": 3,
        "Tackles won": 2,
        "Dribbled past": 1,
        "Interceptions": 4,
        "Pressures": 10,
    }
    metrics = {
        "_def_action_x_sum": 250.0,
        "_def_action_count": 5.0,
        "_ppda_opp_passes": 40.0,
        "_ppda_def_actions": 8.0,
        "_padj_opp_poss_seconds": 25.0,
        "_padj_match_poss_seconds": 100.0,
    }
    assert defending(key, metrics, team=False) == {
        "Challenge win %": 50.0,
        "Avg def action height": 50.0,
        "PAdj tackles": 6.0,
        "PAdj interceptions": 8.0,
        "PAdj pressures": 20.0,
    }
    assert defending(key, metrics, team=True) == {
        "Challenge win %": 50.0,
        "Avg def action height": 50.0,
        "PPDA": 5.0,
        "PAdj tackles": 6.0,
        "PAdj interceptions": 8.0,
        "PAdj pressures": 20.0,
    }
    assert defending({}, {}, team=False) == {
        "Challenge win %": 0.0,
        "Avg def action height": 0.0,
        "PAdj tackles": 0.0,
        "PAdj interceptions": 0.0,
        "PAdj pressures": 0.0,
    }
    assert defending({}, {}, team=True) == {
        "Challenge win %": 0.0,
        "Avg def action height": 0.0,
        "PPDA": 0.0,
        "PAdj tackles": 0.0,
        "PAdj interceptions": 0.0,
        "PAdj pressures": 0.0,
    }
    for count_metric in (
        "Pressure regains",
        "Counterpress regains",
        "High turnovers",
        "High turnovers to shot",
    ):
        assert count_metric not in DECIMAL, count_metric


def test_context_stats_player_vs_team_and_zero_denominators() -> None:
    metrics = {
        "_shot_congestion_sum": 6.0,
        "_shot_congestion_count": 4.0,
        "Team goals on pitch": 3.0,
        "Opp goals on pitch": 1.0,
        "Team xG on pitch": 2.4,
        "Opp xG on pitch": 0.9,
    }
    assert context_stats(metrics) == {
        "Avg shot congestion": 1.5,
        "On-pitch GD": 2.0,
        "On-pitch xG diff": pytest.approx(1.5),
    }
    assert context_stats(metrics, team=True) == {"Avg shot congestion": 1.5}
    assert context_stats({}) == {
        "Avg shot congestion": 0.0,
        "On-pitch GD": 0.0,
        "On-pitch xG diff": 0.0,
    }
    assert context_stats({}, team=True) == {"Avg shot congestion": 0.0}


def test_finishing_values_and_zero_denominators() -> None:
    assert finishing(
        {
            "Non-penalty goals": 3.0,
            "npxG": 2.0,
            "_np_shots": 10.0,
            "_shot_distance_sum": 150.0,
            "_shot_distance_count": 10.0,
        }
    ) == {
        "npG - npxG": 1.0,
        "npxG / shot": 0.2,
        "Avg shot distance": 15.0,
    }
    assert finishing({}) == {
        "npG - npxG": 0.0,
        "npxG / shot": 0.0,
        "Avg shot distance": 0.0,
    }
    for count_metric in (
        "Crosses completed",
        "Progressive passes",
        "Progressive passes received",
        "Progressive carries",
        "Passes into final third",
        "Carries into final third",
        "Passes into penalty area",
        "Carries into penalty area",
        "Deep completions",
        "Opponents bypassed",
        "Final third passes",
        "Touches (Def 3rd)",
        "Touches (Mid 3rd)",
        "Touches (Att 3rd)",
        "Touches (Att Pen)",
        "Short passes",
        "Short passes completed",
        "Medium passes",
        "Medium passes completed",
        "Long passes",
        "Long passes completed",
        "Passes under pressure",
        "Passes under pressure completed",
    ):
        assert count_metric not in DECIMAL, count_metric
