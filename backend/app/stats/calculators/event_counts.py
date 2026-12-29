import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.event_fields import CountRow

Entity = Literal["player", "team"]

_WON = ("Won", "Success", "Success In Play", "Success Out")


@dataclass(frozen=True)
class Term:
    type_name: str
    qualifier: str = ""
    values: tuple[str, ...] | None = ("",)


def _is(type_name: str, qualifier: str, *values: str) -> Term:
    return Term(type_name, qualifier, values)


def _keeper(*types: str) -> Term:
    return _is("Goal Keeper", "goalkeeper_type", *types)


_SAVED = (
    "Shot Saved",
    "Shot Saved to Post",
    "Penalty Saved",
    "Penalty Saved to Post",
    "Save",
    "Saved to Post",
)
_SCORED = ("Goal Conceded", "Penalty Conceded")

_AERIAL_WON = (
    _is("Pass", "pass_aerial_won", "true"),
    _is("Clearance", "clearance_aerial_won", "true"),
    _is("Shot", "shot_aerial_won", "true"),
    _is("Miscontrol", "miscontrol_aerial_won", "true"),
)


@dataclass(frozen=True)
class CountRule:
    stat_key: str
    plus: tuple[Term, ...]
    minus: tuple[Term, ...] = ()
    team_only: bool = False


COUNT_RULES: tuple[CountRule, ...] = (
    CountRule("goals", (_is("Shot", "shot_outcome", "Goal"),)),
    CountRule("shots", (Term("Shot"),)),
    CountRule(
        "shots_on_target",
        (_is("Shot", "shot_outcome", "Goal", "Saved", "Saved to Post"),),
    ),
    CountRule("assists", (_is("Pass", "pass_goal_assist", "true"),)),
    CountRule(
        "key_passes",
        (
            _is("Pass", "pass_shot_assist", "true"),
            _is("Pass", "pass_goal_assist", "true"),
        ),
    ),
    CountRule("passes", (Term("Pass"),)),
    CountRule(
        "passes_completed",
        (Term("Pass"),),
        minus=(Term("Pass", "pass_outcome", None),),
    ),
    CountRule("crosses", (_is("Pass", "pass_cross", "true"),)),
    CountRule("through_balls", (_is("Pass", "pass_through_ball", "true"),)),
    CountRule("cutbacks", (_is("Pass", "pass_cut_back", "true"),)),
    CountRule("switches", (_is("Pass", "pass_switch", "true"),)),
    CountRule("dribbles", (Term("Dribble"),)),
    CountRule("dribbles_completed", (_is("Dribble", "dribble_outcome", "Complete"),)),
    CountRule("dispossessed", (Term("Dispossessed"),)),
    CountRule("miscontrols", (Term("Miscontrol"),)),
    CountRule(
        "turnovers",
        (
            Term("Dispossessed"),
            Term("Miscontrol"),
            _is("Dribble", "dribble_outcome", "Incomplete"),
        ),
    ),
    CountRule("tackles", (_is("Duel", "duel_type", "Tackle"),)),
    CountRule("tackles_won", (_is("Duel", "duel_outcome", *_WON),)),
    CountRule("dribbled_past", (Term("Dribbled Past"),)),
    CountRule("aerial_duels", (_is("Duel", "duel_type", "Aerial Lost"), *_AERIAL_WON)),
    CountRule("aerial_duels_won", _AERIAL_WON),
    CountRule("interceptions", (Term("Interception"),)),
    CountRule(
        "interceptions_won", (_is("Interception", "interception_outcome", *_WON),)
    ),
    CountRule("pressures", (Term("Pressure"),)),
    CountRule(
        "ball_recoveries",
        (Term("Ball Recovery"),),
        minus=(_is("Ball Recovery", "ball_recovery_recovery_failure", "true"),),
    ),
    CountRule("clearances", (Term("Clearance"),)),
    CountRule("blocks", (Term("Block"),)),
    CountRule("fouls_committed", (Term("Foul Committed"),)),
    CountRule("fouls_won", (Term("Foul Won"),)),
    CountRule(
        "yellow_cards",
        (
            _is("Foul Committed", "foul_committed_card", "Yellow Card"),
            _is("Bad Behaviour", "bad_behaviour_card", "Yellow Card"),
        ),
    ),
    CountRule(
        "red_cards",
        (
            _is("Foul Committed", "foul_committed_card", "Red Card", "Second Yellow"),
            _is("Bad Behaviour", "bad_behaviour_card", "Red Card", "Second Yellow"),
        ),
    ),
    CountRule("shots_on_target_faced", (_keeper(*_SAVED, *_SCORED),)),
    CountRule("saves", (_keeper(*_SAVED),)),
    CountRule("penalties_saved", (_keeper("Penalty Saved", "Penalty Saved to Post"),)),
    CountRule("claims", (_keeper("Collected"),)),
    CountRule("punches", (_keeper("Punch"),)),
    CountRule("sweeper_actions", (_keeper("Keeper Sweeper"),)),
    CountRule("smothers", (_keeper("Smother"),)),
    CountRule("own_goals", (Term("Own Goal Against"),)),
    CountRule("opponent_own_goals", (Term("Own Goal For"),), team_only=True),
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
    row_list = list(rows)
    return {
        rule.stat_key: _sum(row_list, rule.plus) - _sum(row_list, rule.minus)
        for rule in COUNT_RULES
        if team or not rule.team_only
    }


def write_match(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    if entity not in ("player", "team"):
        raise ValueError(entity)
    rows = session.execute(
        text(
            f"SELECT {entity}_id, type_name, qualifier, value, count"
            f" FROM {entity}_match_event_count WHERE match_id = :match_id"
        ),
        {"match_id": match_id},
    ).tuples()
    counts: dict[uuid.UUID, list[CountRow]] = defaultdict(list)
    for entity_id, type_name, qualifier, value, count in rows:
        counts[entity_id].append((type_name, qualifier, value, count))
    values = [
        {
            "entity_id": entity_id,
            "match_id": match_id,
            "stat_key": stat_key,
            "total": float(total),
        }
        for entity_id, entity_counts in counts.items()
        for stat_key, total in totals(entity_counts, team=entity == "team").items()
        if total
    ]
    if values:
        session.execute(
            text(
                f"INSERT INTO {entity}_match_stat_value"
                f" ({entity}_id, match_id, stat_key, total)"
                " VALUES (:entity_id, :match_id, :stat_key, :total)"
            ),
            values,
        )
