"""Shapes the event-count rows of the stats tables for the API (#166): each
event type with its qualifier breakdown, and the key stats derived from them.

A count row is (type_name, qualifier, value, count). The type's total has an
empty qualifier and value; see core.models.player_stats.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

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


# The page section a key stat is shown in.
Group = Literal["overview", "attacking", "midfield", "defense"]


@dataclass(frozen=True)
class KeyStat:
    name: str
    group: Group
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
    KeyStat("Goals", "overview", (_is("Shot", "shot_outcome", "Goal"),)),
    KeyStat("Shots", "attacking", (Term("Shot"),)),
    KeyStat(
        "Shots on target",
        "attacking",
        (_is("Shot", "shot_outcome", "Goal", "Saved", "Saved to Post"),),
        of="Shots",
    ),
    KeyStat("Assists", "overview", (_is("Pass", "pass_goal_assist", "true"),)),
    KeyStat(
        "Key passes",
        "attacking",
        (
            _is("Pass", "pass_shot_assist", "true"),
            _is("Pass", "pass_goal_assist", "true"),
        ),
    ),
    KeyStat("Passes", "midfield", (Term("Pass"),)),
    # A pass is complete unless it has an outcome.
    KeyStat(
        "Passes completed",
        "midfield",
        (Term("Pass"),),
        minus=(Term("Pass", "pass_outcome", None),),
        of="Passes",
    ),
    KeyStat("Crosses", "attacking", (_is("Pass", "pass_cross", "true"),)),
    KeyStat("Dribbles", "attacking", (Term("Dribble"),)),
    KeyStat(
        "Dribbles completed",
        "attacking",
        (_is("Dribble", "dribble_outcome", "Complete"),),
        of="Dribbles",
    ),
    KeyStat("Tackles", "defense", (_is("Duel", "duel_type", "Tackle"),)),
    # Counts can't combine two qualifiers, so this is every duel with a
    # winning outcome. Only tackles have an outcome: aerial duels don't.
    KeyStat(
        "Tackles won", "defense", (_is("Duel", "duel_outcome", *_WON),), of="Tackles"
    ),
    KeyStat("Interceptions", "defense", (Term("Interception"),)),
    KeyStat(
        "Interceptions won",
        "defense",
        (_is("Interception", "interception_outcome", *_WON),),
        of="Interceptions",
    ),
    KeyStat("Pressures", "midfield", (Term("Pressure"),)),
    KeyStat("Ball recoveries", "midfield", (Term("Ball Recovery"),)),
    KeyStat("Clearances", "defense", (Term("Clearance"),)),
    KeyStat("Blocks", "defense", (Term("Block"),)),
    KeyStat("Fouls committed", "defense", (Term("Foul Committed"),)),
    KeyStat("Fouls won", "midfield", (Term("Foul Won"),)),
    # A second yellow counts as a red card, not as a yellow.
    KeyStat(
        "Yellow cards",
        "overview",
        (
            _is("Foul Committed", "foul_committed_card", "Yellow Card"),
            _is("Bad Behaviour", "bad_behaviour_card", "Yellow Card"),
        ),
    ),
    KeyStat(
        "Red cards",
        "overview",
        (
            _is("Foul Committed", "foul_committed_card", "Red Card", "Second Yellow"),
            _is("Bad Behaviour", "bad_behaviour_card", "Red Card", "Second Yellow"),
        ),
    ),
    KeyStat(
        "Saves",
        "defense",
        (
            _is(
                "Goal Keeper",
                "goalkeeper_type",
                "Shot Saved",
                "Shot Saved to Post",
                "Penalty Saved",
                "Penalty Saved to Post",
                "Save",
                "Saved to Post",
            ),
        ),
    ),
    KeyStat("Own goals", "defense", (Term("Own Goal Against"),)),
    # StatsBomb credits these to the team that benefits, with no player.
    KeyStat("Opponent own goals", "attacking", (Term("Own Goal For"),), team_only=True),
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


def key_stats(
    rows: list[CountRow], *, team: bool = False
) -> list[tuple[str, Group, int, float | None]]:
    """(name, group, total, pct) for every key stat, in KEY_STATS order; team-only
    ones only for a team. pct is None for a stat without `of`, or when that
    stat's total is 0."""
    stats = [s for s in KEY_STATS if team or not s.team_only]
    totals = {s.name: _sum(rows, s.plus) - _sum(rows, s.minus) for s in stats}
    result = []
    for s in stats:
        base = totals[s.of] if s.of else 0
        pct = round(100.0 * totals[s.name] / base, 1) if base else None
        result.append((s.name, s.group, totals[s.name], pct))
    return result


def by_type(rows: Iterable[CountRow]) -> list[tuple[CountRow, list[CountRow]]]:
    """Each type's total row with its qualifier rows. Types keep the order
    they come in; a type's breakdown is ordered by qualifier, then by count,
    most first."""
    totals: list[CountRow] = []
    breakdowns: dict[str, list[CountRow]] = {}
    for row in rows:
        if row[1] == "":
            totals.append(row)
        else:
            breakdowns.setdefault(row[0], []).append(row)
    return [
        (
            total,
            sorted(breakdowns.get(total[0], []), key=lambda r: (r[1], -r[3], r[2])),
        )
        for total in totals
    ]
