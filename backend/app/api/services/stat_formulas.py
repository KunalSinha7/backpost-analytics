from collections.abc import Callable, Mapping

StatResolver = Callable[[Mapping[str, float], Mapping[str, float]], float]


def _safe_div(numerator: float, denominator: float) -> float:
    return numerator / denominator if denominator else 0.0


def _safe_pct(numerator: float, denominator: float) -> float:
    return 100.0 * numerator / denominator if denominator else 0.0


def _padj_scale(stored: Mapping[str, float]) -> float:
    opp_poss = stored.get("_padj_opp_poss_seconds", 0.0)
    match_poss = stored.get("_padj_match_poss_seconds", 0.0)
    opp_share = _safe_div(opp_poss, match_poss)
    return 0.5 / opp_share if opp_share > 0 else 0.0


FORMULA_RESOLVERS: dict[str, StatResolver] = {
    "xg": lambda _stored, cols: cols.get("xg", 0.0),
    "xga": lambda _stored, cols: cols.get("xga", 0.0),
    "clean_sheets": lambda _stored, cols: cols.get("clean_sheets", 0.0),
    "goals_conceded": lambda _stored, cols: cols.get("goals_conceded", 0.0),
    "xg_faced": lambda _stored, cols: cols.get("xg_faced", 0.0),
    "goals_prevented": lambda stored, cols: (
        cols.get("xg_faced", 0.0)
        - (stored.get("shots_on_target_faced", 0.0) - stored.get("saves", 0.0))
    ),
    "npg_minus_npxg": lambda stored, _cols: (
        stored.get("non_penalty_goals", 0.0) - stored.get("npxg", 0.0)
    ),
    "npxg_per_shot": lambda stored, _cols: _safe_div(
        stored.get("npxg", 0.0), stored.get("_np_shots", 0.0)
    ),
    "avg_shot_distance": lambda stored, _cols: _safe_div(
        stored.get("_shot_distance_sum", 0.0), stored.get("_shot_distance_count", 0.0)
    ),
    "possession_pct": lambda stored, _cols: _safe_pct(
        stored.get("_possession_seconds", 0.0),
        stored.get("_match_possession_seconds", 0.0),
    ),
    "passes_per_possession": lambda stored, _cols: _safe_div(
        stored.get("_possession_passes", 0.0), stored.get("_possessions", 0.0)
    ),
    "avg_possession_seconds": lambda stored, _cols: _safe_div(
        stored.get("_possession_seconds", 0.0), stored.get("_possessions", 0.0)
    ),
    "direct_speed": lambda stored, _cols: _safe_div(
        stored.get("_direct_forward_yards", 0.0), stored.get("_direct_seconds", 0.0)
    ),
    "challenge_win_pct": lambda stored, _cols: _safe_pct(
        stored.get("tackles_won", 0.0),
        stored.get("tackles", 0.0) + stored.get("dribbled_past", 0.0),
    ),
    "avg_def_action_height": lambda stored, _cols: _safe_div(
        stored.get("_def_action_x_sum", 0.0), stored.get("_def_action_count", 0.0)
    ),
    "ppda": lambda stored, _cols: _safe_div(
        stored.get("_ppda_opp_passes", 0.0), stored.get("_ppda_def_actions", 0.0)
    ),
    "padj_tackles": lambda stored, _cols: (
        stored.get("tackles", 0.0) * _padj_scale(stored)
    ),
    "padj_interceptions": lambda stored, _cols: (
        stored.get("interceptions", 0.0) * _padj_scale(stored)
    ),
    "padj_pressures": lambda stored, _cols: (
        stored.get("pressures", 0.0) * _padj_scale(stored)
    ),
    "crosses_stopped_pct": lambda stored, _cols: _safe_pct(
        stored.get("claims", 0.0), stored.get("_gk_crosses_faced", 0.0)
    ),
    "gk_launch_pct": lambda stored, _cols: _safe_pct(
        stored.get("gk_launches", 0.0), stored.get("_gk_passes_total", 0.0)
    ),
    "avg_sweeper_distance": lambda stored, _cols: _safe_div(
        stored.get("_gk_sweeper_x_sum", 0.0), stored.get("_gk_sweeper_count", 0.0)
    ),
    "avg_shot_congestion": lambda stored, _cols: _safe_div(
        stored.get("_shot_congestion_sum", 0.0),
        stored.get("_shot_congestion_count", 0.0),
    ),
    "on_pitch_gd": lambda stored, _cols: (
        stored.get("team_goals_on_pitch", 0.0) - stored.get("opp_goals_on_pitch", 0.0)
    ),
    "on_pitch_xg_diff": lambda stored, _cols: (
        stored.get("team_xg_on_pitch", 0.0) - stored.get("opp_xg_on_pitch", 0.0)
    ),
}
