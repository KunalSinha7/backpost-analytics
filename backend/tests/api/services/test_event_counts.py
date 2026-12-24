"""Key stats and breakdown grouping (#166), from hand-built count rows: each
definition's exact StatsBomb strings, `minus` terms and percentages."""

import pytest

from app.api.services.event_counts import KEY_STATS, by_type, key_stats

ROWS = [
    ("Pass", "", "", 10),
    ("Pass", "pass_outcome", "Incomplete", 2),
    ("Pass", "pass_outcome", "Out", 1),
    ("Pass", "pass_goal_assist", "true", 1),
    ("Pass", "pass_shot_assist", "true", 2),
    ("Pass", "pass_cross", "true", 3),
    ("Shot", "", "", 5),
    ("Shot", "shot_outcome", "Goal", 2),
    ("Shot", "shot_outcome", "Saved", 1),
    ("Shot", "shot_outcome", "Saved to Post", 1),
    ("Shot", "shot_outcome", "Saved Off Target", 1),
    ("Dribble", "", "", 4),
    ("Dribble", "dribble_outcome", "Complete", 3),
    ("Duel", "", "", 6),
    ("Duel", "duel_type", "Tackle", 4),
    ("Duel", "duel_type", "Aerial Lost", 2),
    ("Duel", "duel_outcome", "Won", 1),
    ("Duel", "duel_outcome", "Success In Play", 1),
    ("Duel", "duel_outcome", "Lost Out", 2),
    ("Interception", "", "", 2),
    ("Interception", "interception_outcome", "Success", 1),
    ("Foul Committed", "", "", 3),
    ("Foul Committed", "foul_committed_card", "Yellow Card", 1),
    ("Foul Committed", "foul_committed_card", "Second Yellow", 1),
    ("Bad Behaviour", "", "", 2),
    ("Bad Behaviour", "bad_behaviour_card", "Yellow Card", 1),
    ("Bad Behaviour", "bad_behaviour_card", "Red Card", 1),
    ("Goal Keeper", "", "", 5),
    ("Goal Keeper", "goalkeeper_type", "Shot Saved", 1),
    ("Goal Keeper", "goalkeeper_type", "Shot Saved to Post", 1),
    ("Goal Keeper", "goalkeeper_type", "Penalty Saved", 1),
    ("Goal Keeper", "goalkeeper_type", "Shot Faced", 2),
    ("Own Goal Against", "", "", 1),
    ("Own Goal For", "", "", 1),
]


def test_key_stats() -> None:
    stats = {name: (total, pct) for name, _, total, pct in key_stats(ROWS)}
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
        "Dribbles": (4, None),
        "Dribbles completed": (3, 75.0),
        "Tackles": (4, None),
        "Tackles won": (2, 50.0),
        "Interceptions": (2, None),
        "Interceptions won": (1, 50.0),
        "Pressures": (0, None),
        "Ball recoveries": (0, None),
        "Clearances": (0, None),
        "Blocks": (0, None),
        "Fouls committed": (3, None),
        "Fouls won": (0, None),
        # Bench cards (Bad Behaviour) count; a second yellow is a red.
        "Yellow cards": (2, None),
        "Red cards": (2, None),
        # Shots faced aren't saves.
        "Saves": (3, None),
        "Own goals": (1, None),
    }


def test_team_only_stats_are_for_teams() -> None:
    team = {name: total for name, _, total, _ in key_stats(ROWS, team=True)}
    assert team["Opponent own goals"] == 1
    assert len(team) == len(KEY_STATS)


@pytest.mark.parametrize("rows", [[], [("Shot", "", "", 0)]])
def test_no_percentage_without_a_base(rows: list) -> None:
    stats = {name: pct for name, _, _, pct in key_stats(rows)}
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


def test_every_key_stat_has_a_page_section() -> None:
    assert {s.group for s in KEY_STATS} == {
        "overview",
        "attacking",
        "midfield",
        "defense",
    }
