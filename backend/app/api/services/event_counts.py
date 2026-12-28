"""Shapes the stats tables' rows for the API (#166): each event type with its
qualifier breakdown, and the stored key stats with their percentages.

A count row is (type_name, qualifier, value, count); see core.key_stats.
"""

from collections.abc import Iterable, Mapping

from app.core.key_stats import KEY_STATS, CountRow
from app.core.metrics import METRICS

# (name, total, pct): a key stat, or a value such as xG placed like one.
Stat = tuple[str, float, float | None]


def key_stats(stored: Mapping[str, int], *, team: bool = False) -> list[Stat]:
    """(name, total, pct) for every key stat, in KEY_STATS order, from the
    stored totals; team-only ones only for a team. A stat without a stored
    row is 0. pct is None for a stat without `of`, or when that stat is 0."""
    stats = [s for s in KEY_STATS if team or not s.team_only]
    result: list[Stat] = []
    for s in stats:
        total = stored.get(s.name, 0)
        base = stored.get(s.of, 0) if s.of else 0
        pct = round(100.0 * total / base, 1) if base else None
        result.append((s.name, total, pct))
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


def metric_stats(
    stored_metrics: Mapping[str, float],
    stored_key_stats: Mapping[str, int] | None = None,
    *,
    team: bool = False,
) -> list[Stat]:
    """(name, total, pct) for every registered metric, in METRICS order, from
    stored float totals. A missing metric reads as 0.0."""
    key_totals = stored_key_stats or {}
    metrics = [m for m in METRICS if (not m.player_only if team else not m.team_only)]
    result: list[Stat] = []
    for m in metrics:
        total = stored_metrics.get(m.key, 0.0)
        if m.of:
            base: float = (
                key_totals[m.of]
                if m.of in key_totals
                else stored_metrics.get(m.of, 0.0)
            )
            pct = round(100.0 * total / base, 1) if base else None
        else:
            pct = None
        result.append((m.name, total, pct))
    return result


# The section of a key stat without a stat_group_member row: shown last.
OTHER = "Other"

# Key stats with a percentage (a share of another stat). Their pct is null
# when that stat is 0, so pages decide on columns from this, not the values.
RATED = frozenset(s.name for s in KEY_STATS if s.of) | frozenset(
    m.name for m in METRICS if m.of
)

Layout = dict[str, list[tuple[str, int, int]]]


def with_values(stats: list[Stat], values: Mapping[str, float]) -> list[Stat]:
    """Add stats kept on the stats rows rather than counted from events, such
    as xG, so the stat_group tables place them like key stats. Values stay
    unrounded so rates match the stats rows' own (xg_per_90)."""
    return [(name, v, None) for name, v in values.items()] + stats


# Stats added by with_values: decimals, such as xG, rather than counts.
DECIMAL = frozenset(
    {
        "xG",
        "xGA",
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
        "On-pitch xG diff",
    }
) | frozenset(m.name for m in METRICS if m.decimal)

# Already-averaged rates whose values must stay invariant in per-90 / per-match modes.
RATIO_STATS = frozenset(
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


def finishing(stored_metrics: Mapping[str, float]) -> dict[str, float]:
    npg = stored_metrics.get("Non-penalty goals", 0.0)
    npxg = stored_metrics.get("npxG", 0.0)
    np_shots = stored_metrics.get("_np_shots", 0.0)
    dist_sum = stored_metrics.get("_shot_distance_sum", 0.0)
    dist_count = stored_metrics.get("_shot_distance_count", 0.0)
    return {
        "npG - npxG": npg - npxg,
        "npxG / shot": npxg / np_shots if np_shots else 0.0,
        "Avg shot distance": dist_sum / dist_count if dist_count else 0.0,
    }


def possession(stored_metrics: Mapping[str, float]) -> dict[str, float]:
    poss_seconds = stored_metrics.get("_possession_seconds", 0.0)
    match_poss_seconds = stored_metrics.get("_match_possession_seconds", 0.0)
    possessions = stored_metrics.get("_possessions", 0.0)
    poss_passes = stored_metrics.get("_possession_passes", 0.0)
    direct_yards = stored_metrics.get("_direct_forward_yards", 0.0)
    direct_seconds = stored_metrics.get("_direct_seconds", 0.0)
    return {
        "Possession %": (
            100.0 * poss_seconds / match_poss_seconds if match_poss_seconds else 0.0
        ),
        "Passes / possession": poss_passes / possessions if possessions else 0.0,
        "Avg possession (s)": poss_seconds / possessions if possessions else 0.0,
        "Direct speed (yd/s)": direct_yards / direct_seconds if direct_seconds else 0.0,
    }


def defending(
    stored_key_stats: Mapping[str, int],
    stored_metrics: Mapping[str, float],
    *,
    team: bool = False,
) -> dict[str, float]:
    tackles = stored_key_stats.get("Tackles", 0)
    tackles_won = stored_key_stats.get("Tackles won", 0)
    dribbled_past = stored_key_stats.get("Dribbled past", 0)
    challenge_total = tackles + dribbled_past
    x_sum = stored_metrics.get("_def_action_x_sum", 0.0)
    x_count = stored_metrics.get("_def_action_count", 0.0)
    opp_poss = stored_metrics.get("_padj_opp_poss_seconds", 0.0)
    match_poss = stored_metrics.get("_padj_match_poss_seconds", 0.0)
    opp_share = opp_poss / match_poss if match_poss else 0.0
    scale = 0.5 / opp_share if opp_share > 0 else 0.0
    result = {
        "Challenge win %": 100.0 * tackles_won / challenge_total
        if challenge_total
        else 0.0,
        "Avg def action height": x_sum / x_count if x_count else 0.0,
        "PAdj tackles": tackles * scale,
        "PAdj interceptions": stored_key_stats.get("Interceptions", 0) * scale,
        "PAdj pressures": stored_key_stats.get("Pressures", 0) * scale,
    }
    if team:
        opp_passes = stored_metrics.get("_ppda_opp_passes", 0.0)
        def_actions = stored_metrics.get("_ppda_def_actions", 0.0)
        result["PPDA"] = opp_passes / def_actions if def_actions else 0.0
    return result


def context_stats(
    stored_metrics: Mapping[str, float], *, team: bool = False
) -> dict[str, float]:
    cong_sum = stored_metrics.get("_shot_congestion_sum", 0.0)
    cong_count = stored_metrics.get("_shot_congestion_count", 0.0)
    values: dict[str, float] = {
        "Avg shot congestion": cong_sum / cong_count if cong_count else 0.0,
    }
    if not team:
        team_goals = stored_metrics.get("Team goals on pitch", 0.0)
        opp_goals = stored_metrics.get("Opp goals on pitch", 0.0)
        team_xg = stored_metrics.get("Team xG on pitch", 0.0)
        opp_xg = stored_metrics.get("Opp xG on pitch", 0.0)
        values["On-pitch GD"] = team_goals - opp_goals
        values["On-pitch xG diff"] = team_xg - opp_xg
    return values


GOALKEEPING = "Goalkeeping"


def goalkeeping(
    stored: Mapping[str, int],
    *,
    clean_sheets: float,
    goals_conceded: float,
    xg_faced: float,
    metrics: Mapping[str, float] | None = None,
) -> dict[str, float]:
    """The Goalkeeping values kept on the stats rows, for with_values, and
    goals prevented: xG faced less the goals scored past the keeper. Those
    come from keeper events, so own goals, which have no xG, are in neither.
    The open data has no post-shot xG, so this is pre-shot xG of every shot
    faced: it rates the defence in front of the keeper too. Counting only
    on-target shots would be worse: pre-shot xG undervalues them, which put
    every keeper well below 0."""
    scored = stored.get("Shots on target faced", 0) - stored.get("Saves", 0)
    stored_metrics = metrics or {}
    crosses_faced = stored_metrics.get("_gk_crosses_faced", 0.0)
    launches = stored_metrics.get("GK launches", 0.0)
    passes_total = stored_metrics.get("_gk_passes_total", 0.0)
    sweeper_x_sum = stored_metrics.get("_gk_sweeper_x_sum", 0.0)
    sweeper_count = stored_metrics.get("_gk_sweeper_count", 0.0)
    return {
        "Clean sheets": clean_sheets,
        "Goals conceded": goals_conceded,
        "xG faced": xg_faced,
        "Goals prevented": xg_faced - scored,
        "Crosses stopped %": (
            100.0 * stored.get("Claims", 0) / crosses_faced if crosses_faced else 0.0
        ),
        "GK launch %": 100.0 * launches / passes_total if passes_total else 0.0,
        "Avg sweeper distance": sweeper_x_sum / sweeper_count if sweeper_count else 0.0,
    }


# Stats only a keeper has: the values above and the key stats over keeper
# events. Their rates are per 90 minutes in goal.
KEEPER_STATS = frozenset(
    {
        "Clean sheets",
        "Goals conceded",
        "xG faced",
        "Goals prevented",
        "Crosses stopped %",
        "GK launch %",
        "Avg sweeper distance",
        "GK launches",
        "GK launches completed",
    }
    | {s.name for s in KEY_STATS if all(t.type_name == "Goal Keeper" for t in s.plus)}
)

Placed = list[tuple[str, str, float, float | None]]


def without_keeping(placed: Placed) -> Placed:
    """in_sections' entries, less the Goalkeeping section and the keeper
    stats wherever the stat_group tables put them."""
    return [p for p in placed if p[1] != GOALKEEPING and p[0] not in KEEPER_STATS]


def section_last(placed: Placed, section: str) -> Placed:
    """in_sections' entries with one section's moved after the rest, though
    still before Other."""
    return sorted(placed, key=lambda p: (p[1] == OTHER, p[1] == section))


def in_sections(stats: list[Stat], layout: Layout) -> Placed:
    """(name, section, total, pct): key stats ordered by section, then by
    position in it, from the stat_group tables. A stat in several sections
    comes once per section. Unplaced stats go in OTHER, last, in catalog
    order."""
    last = [(OTHER, 1 << 30, 0)]
    # Sections sharing a position are kept apart, in name order.
    placed = [
        (where, i, name, total, pct)
        for i, (name, total, pct) in enumerate(stats)
        for where in layout.get(name, last)
    ]
    placed.sort(key=lambda p: (p[0][1], p[0][0], p[0][2], p[1]))
    return [(name, where[0], total, pct) for where, _, name, total, pct in placed]
