"""The key stats (#166): named stats, such as passes completed, defined as sums
of event counts. The stats job stores each entity's totals from these
(stats.repositories.key_stats); the API adds their percentages.

A count row is (type_name, qualifier, value, count). The type's total has an
empty qualifier and value; see core.models.player_stats. Stored totals are
matched by name, as are the stat_group tables: renaming a stat needs a data
migration and a stats_all rebuild.
"""

from collections.abc import Iterable
from dataclasses import dataclass

CountRow = tuple[str, str, str, int]

# Tackle and interception outcomes that win the ball. Plain "Success" is in
# StatsBomb's spec though not in the open data seen so far.
_WON = ("Won", "Success", "Success In Play", "Success Out")


@dataclass(frozen=True)
class Term:
    """The events of a type, or those with one of `values` for `qualifier`.
    `values=None` matches any value of the qualifier."""

    type_name: str
    qualifier: str = ""
    values: tuple[str, ...] | None = ("",)


def _is(type_name: str, qualifier: str, *values: str) -> Term:
    return Term(type_name, qualifier, values)


def _keeper(*types: str) -> Term:
    """Goalkeeper events of the given goalkeeper types."""
    return _is("Goal Keeper", "goalkeeper_type", *types)


# Goalkeeper types of an on-target shot the keeper kept out, and of one
# scored past them.
_SAVED = (
    "Shot Saved",
    "Shot Saved to Post",
    "Penalty Saved",
    "Penalty Saved to Post",
    "Save",
    "Saved to Post",
)
_SCORED = ("Goal Conceded", "Penalty Conceded")

# StatsBomb logs aerial wins as boolean flags on the winning action rather than
# as Duel events; aerial losses are Duel events with duel_type = "Aerial Lost".
_AERIAL_WON = (
    _is("Pass", "pass_aerial_won", "true"),
    _is("Clearance", "clearance_aerial_won", "true"),
    _is("Shot", "shot_aerial_won", "true"),
    _is("Miscontrol", "miscontrol_aerial_won", "true"),
)


@dataclass(frozen=True)
class KeyStat:
    """A named stat. Its page section is data: the stat_group tables."""

    name: str
    plus: tuple[Term, ...]
    minus: tuple[Term, ...] = ()
    # Another key stat's name: `pct` is this one as a percentage of it.
    of: str | None = None
    # Only meaningful for a team, such as own goals credited to it.
    team_only: bool = False


KEY_STATS = (
    # Goals from the entity's own shots. A team's goals for also include the
    # opponent's own goals ("Opponent own goals"), and both leave out
    # penalty shootouts.
    KeyStat("Goals", (_is("Shot", "shot_outcome", "Goal"),)),
    KeyStat("Shots", (Term("Shot"),)),
    KeyStat(
        "Shots on target",
        (_is("Shot", "shot_outcome", "Goal", "Saved", "Saved to Post"),),
        of="Shots",
    ),
    KeyStat("Assists", (_is("Pass", "pass_goal_assist", "true"),)),
    KeyStat(
        "Key passes",
        (
            _is("Pass", "pass_shot_assist", "true"),
            _is("Pass", "pass_goal_assist", "true"),
        ),
    ),
    KeyStat("Passes", (Term("Pass"),)),
    # A pass is complete unless it has an outcome.
    KeyStat(
        "Passes completed",
        (Term("Pass"),),
        minus=(Term("Pass", "pass_outcome", None),),
        of="Passes",
    ),
    KeyStat("Crosses", (_is("Pass", "pass_cross", "true"),)),
    KeyStat("Through balls", (_is("Pass", "pass_through_ball", "true"),)),
    KeyStat("Cutbacks", (_is("Pass", "pass_cut_back", "true"),)),
    KeyStat("Switches", (_is("Pass", "pass_switch", "true"),)),
    KeyStat("Dribbles", (Term("Dribble"),)),
    KeyStat(
        "Dribbles completed",
        (_is("Dribble", "dribble_outcome", "Complete"),),
        of="Dribbles",
    ),
    KeyStat("Dispossessed", (Term("Dispossessed"),)),
    KeyStat("Miscontrols", (Term("Miscontrol"),)),
    KeyStat(
        "Turnovers",
        (
            Term("Dispossessed"),
            Term("Miscontrol"),
            _is("Dribble", "dribble_outcome", "Incomplete"),
        ),
    ),
    KeyStat("Tackles", (_is("Duel", "duel_type", "Tackle"),)),
    # Counts can't combine two qualifiers, so this is every duel with a
    # winning outcome. Only tackles have an outcome: aerial duels don't.
    KeyStat("Tackles won", (_is("Duel", "duel_outcome", *_WON),), of="Tackles"),
    KeyStat("Dribbled past", (Term("Dribbled Past"),)),
    KeyStat("Aerial duels", (_is("Duel", "duel_type", "Aerial Lost"), *_AERIAL_WON)),
    KeyStat("Aerial duels won", _AERIAL_WON, of="Aerial duels"),
    KeyStat("Interceptions", (Term("Interception"),)),
    KeyStat(
        "Interceptions won",
        (_is("Interception", "interception_outcome", *_WON),),
        of="Interceptions",
    ),
    KeyStat("Pressures", (Term("Pressure"),)),
    KeyStat(
        "Ball recoveries",
        (Term("Ball Recovery"),),
        minus=(_is("Ball Recovery", "ball_recovery_recovery_failure", "true"),),
    ),
    KeyStat("Clearances", (Term("Clearance"),)),
    KeyStat("Blocks", (Term("Block"),)),
    KeyStat("Fouls committed", (Term("Foul Committed"),)),
    KeyStat("Fouls won", (Term("Foul Won"),)),
    # A second yellow counts as a red card, not as a yellow.
    KeyStat(
        "Yellow cards",
        (
            _is("Foul Committed", "foul_committed_card", "Yellow Card"),
            _is("Bad Behaviour", "bad_behaviour_card", "Yellow Card"),
        ),
    ),
    KeyStat(
        "Red cards",
        (
            _is("Foul Committed", "foul_committed_card", "Red Card", "Second Yellow"),
            _is("Bad Behaviour", "bad_behaviour_card", "Red Card", "Second Yellow"),
        ),
    ),
    # Goalkeeping. On-target shots a keeper faced: saved, or scored. StatsBomb
    # logs no keeper event for an own goal, so own goals are in neither.
    KeyStat("Shots on target faced", (_keeper(*_SAVED, *_SCORED),)),
    KeyStat("Saves", (_keeper(*_SAVED),), of="Shots on target faced"),
    KeyStat("Penalties saved", (_keeper("Penalty Saved", "Penalty Saved to Post"),)),
    # Crosses and loose balls caught, and the keeper coming off the line.
    KeyStat("Claims", (_keeper("Collected"),)),
    KeyStat("Punches", (_keeper("Punch"),)),
    KeyStat("Sweeper actions", (_keeper("Keeper Sweeper"),)),
    KeyStat("Smothers", (_keeper("Smother"),)),
    KeyStat("Own goals", (Term("Own Goal Against"),)),
    # StatsBomb credits these to the team that benefits, with no player.
    KeyStat("Opponent own goals", (Term("Own Goal For"),), team_only=True),
)


def _sum(rows: list[CountRow], terms: tuple[Term, ...]) -> int:
    return sum(
        count
        for type_name, qualifier, value, count in rows
        for term in terms
        if type_name == term.type_name
        and qualifier == term.qualifier
        and (term.values is None or value in term.values)
    )


def totals(rows: Iterable[CountRow], *, team: bool = False) -> dict[str, int]:
    """Each key stat's total over count rows; team-only ones only for a team."""
    rows = list(rows)
    return {
        s.name: _sum(rows, s.plus) - _sum(rows, s.minus)
        for s in KEY_STATS
        if team or not s.team_only
    }
