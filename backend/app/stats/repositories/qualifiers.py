"""The event qualifiers the stats jobs count (#166).

Each match-level count row is one event type, or one value of one of these
qualifiers within it. Qualifier columns are only set on events of their own
type (pass_* on passes), so the type needs no filter.
"""

# Text columns: one row per value, such as pass_outcome / Incomplete.
QUALIFIERS = (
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

# Boolean columns: counted when true, with value 'true'.
FLAGS = (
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

# Unpivots an event (alias e) into its count keys: ('', '') for the type
# total, then one (qualifier, value) per qualifier set on it. Rows whose value
# is NULL are dropped by the caller's WHERE q.value IS NOT NULL. The column
# names are the constants above, never input.
BREAKDOWN = "CROSS JOIN LATERAL (VALUES ('', ''), {}) AS q(qualifier, value)".format(
    ", ".join(
        [f"('{c}', e.{c})" for c in QUALIFIERS]
        + [f"('{c}', CASE WHEN e.{c} THEN 'true' END)" for c in FLAGS]
    )
)
