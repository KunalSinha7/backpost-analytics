"""Shared registry of promoted event columns used by transform and stats."""

CountRow = tuple[str, str, str, int]

EVENT_QUALIFIERS: tuple[str, ...] = (
    "pass_height",
    "pass_body_part",
    "pass_outcome",
    "pass_type",
    "pass_technique",
    "shot_outcome",
    "shot_body_part",
    "shot_technique",
    "shot_type",
    "duel_type",
    "duel_outcome",
    "dribble_outcome",
    "ball_receipt_outcome",
    "interception_outcome",
    "goalkeeper_type",
    "goalkeeper_outcome",
    "goalkeeper_position",
    "goalkeeper_technique",
    "goalkeeper_body_part",
    "foul_committed_card",
    "bad_behaviour_card",
)

EVENT_FLAGS: tuple[str, ...] = (
    "under_pressure",
    "counterpress",
    "pass_cross",
    "pass_switch",
    "pass_through_ball",
    "pass_goal_assist",
    "pass_shot_assist",
    "pass_cut_back",
    "pass_deflected",
    "pass_no_touch",
    "pass_miscommunication",
    "shot_first_time",
    "shot_one_on_one",
    "shot_open_goal",
    "shot_deflected",
    "shot_redirect",
    "shot_saved_off_target",
    "shot_saved_to_post",
    "shot_follows_dribble",
    "dribble_nutmeg",
    "dribble_overrun",
    "dribble_no_touch",
    "foul_committed_advantage",
    "foul_committed_penalty",
    "foul_won_advantage",
    "foul_won_defensive",
    "foul_won_penalty",
    "pass_aerial_won",
    "clearance_aerial_won",
    "shot_aerial_won",
    "miscontrol_aerial_won",
    "ball_recovery_recovery_failure",
    "ball_recovery_offensive",
)

EVENT_NUMERIC_FIELDS: tuple[str, ...] = (
    "shot_statsbomb_xg",
    "pass_length",
    "pass_angle",
)

PROMOTED_EVENT_FIELDS: tuple[str, ...] = (
    EVENT_QUALIFIERS
    + tuple(flag for flag in EVENT_FLAGS if flag != "under_pressure")
    + EVENT_NUMERIC_FIELDS
)
