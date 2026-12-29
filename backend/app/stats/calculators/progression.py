import uuid
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

Entity = Literal["player", "team"]

_SET_PIECE_PASS_TYPES = "('Corner', 'Free Kick', 'Goal Kick', 'Kick Off', 'Throw-in')"
_DIST_START = "sqrt(power(120.0 - e.location_x, 2) + power(40.0 - e.location_y, 2))"
_DIST_END = (
    "sqrt(power(120.0 - e.end_location_x, 2) + power(40.0 - e.end_location_y, 2))"
)
_START_IN_BOX = (
    "(e.location_x >= 102.0 AND e.location_y >= 18.0 AND e.location_y <= 62.0)"
)
_END_IN_BOX = (
    "(e.end_location_x >= 102.0 AND e.end_location_y >= 18.0"
    " AND e.end_location_y <= 62.0)"
)
_OPEN_PLAY_PASS = f"coalesce(e.pass_type, '') NOT IN {_SET_PIECE_PASS_TYPES}"
_IS_PROGRESSIVE = (
    f"((e.location_x >= 48.0 AND ({_DIST_START} - {_DIST_END}) >= 10.0)"
    f" OR (NOT {_START_IN_BOX} AND {_END_IN_BOX}))"
)


def _crosses_completed(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT e.{entity}_id, e.match_id, 'crosses_completed',
                   count(*)::double precision
            FROM event e
            JOIN {entity}_match_stats s
              ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
            WHERE e.match_id = :match_id
              AND e.period <> 5
              AND e.type_name = 'Pass'
              AND e.pass_cross IS TRUE
              AND e.pass_outcome IS NULL
            GROUP BY e.{entity}_id, e.match_id
            HAVING count(*) > 0
            """
        ),
        {"match_id": match_id},
    )


def _pass_progression(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH passes AS (
                SELECT e.{entity}_id AS entity_id,
                       e.match_id,
                       e.location_x,
                       e.end_location_x,
                       e.pass_cross,
                       {_OPEN_PLAY_PASS} AS is_open_play,
                       {_START_IN_BOX} AS start_in_box,
                       {_END_IN_BOX} AS end_in_box,
                       {_DIST_START} AS d_start,
                       {_DIST_END} AS d_end,
                       {_IS_PROGRESSIVE} AS is_progressive
                FROM event e
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.type_name = 'Pass'
                  AND e.pass_outcome IS NULL
                  AND e.location_x IS NOT NULL
                  AND e.location_y IS NOT NULL
                  AND e.end_location_x IS NOT NULL
                  AND e.end_location_y IS NOT NULL
            ),
            agg AS (
                SELECT entity_id,
                       match_id,
                       count(*) FILTER (
                           WHERE is_open_play AND is_progressive
                       )::double precision AS progressive_passes,
                       coalesce(
                           sum(greatest(d_start - d_end, 0.0)), 0.0
                       ) AS progressive_pass_distance,
                       count(*) FILTER (
                           WHERE is_open_play
                             AND location_x < 80.0
                             AND end_location_x >= 80.0
                       )::double precision AS passes_into_final_third,
                       count(*) FILTER (
                           WHERE is_open_play
                             AND NOT start_in_box
                             AND end_in_box
                       )::double precision AS passes_into_penalty_area,
                       count(*) FILTER (
                           WHERE is_open_play
                             AND coalesce(pass_cross, false) IS FALSE
                             AND d_end <= 20.0
                       )::double precision AS deep_completions
                FROM passes
                GROUP BY entity_id, match_id
            )
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT a.entity_id, a.match_id, v.stat_key, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('progressive_passes', a.progressive_passes),
                ('progressive_pass_distance', a.progressive_pass_distance),
                ('passes_into_final_third', a.passes_into_final_third),
                ('passes_into_penalty_area', a.passes_into_penalty_area),
                ('deep_completions', a.deep_completions)
            ) AS v(stat_key, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _progressive_passes_received(
    session: Session, entity: Entity, match_id: uuid.UUID
) -> None:
    if entity != "player":
        return
    session.execute(
        text(
            f"""
            INSERT INTO player_match_stat_value (
                player_id, match_id, stat_key, total
            )
            SELECT e.pass_recipient_id, e.match_id,
                   'progressive_passes_received',
                   count(*)::double precision
            FROM event e
            JOIN player_match_stats s
              ON s.player_id = e.pass_recipient_id AND s.match_id = e.match_id
            WHERE e.match_id = :match_id
              AND e.period <> 5
              AND e.type_name = 'Pass'
              AND e.pass_outcome IS NULL
              AND {_OPEN_PLAY_PASS}
              AND e.location_x IS NOT NULL
              AND e.location_y IS NOT NULL
              AND e.end_location_x IS NOT NULL
              AND e.end_location_y IS NOT NULL
              AND {_IS_PROGRESSIVE}
            GROUP BY e.pass_recipient_id, e.match_id
            HAVING count(*) > 0
            """
        ),
        {"match_id": match_id},
    )


def _carry_progression(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH carries AS (
                SELECT e.{entity}_id AS entity_id,
                       e.match_id,
                       e.location_x,
                       e.end_location_x,
                       {_START_IN_BOX} AS start_in_box,
                       {_END_IN_BOX} AS end_in_box,
                       {_DIST_START} AS d_start,
                       {_DIST_END} AS d_end,
                       {_IS_PROGRESSIVE} AS is_progressive
                FROM event e
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.type_name = 'Carry'
                  AND e.location_x IS NOT NULL
                  AND e.location_y IS NOT NULL
                  AND e.end_location_x IS NOT NULL
                  AND e.end_location_y IS NOT NULL
            ),
            agg AS (
                SELECT entity_id,
                       match_id,
                       count(*) FILTER (
                           WHERE is_progressive
                       )::double precision AS progressive_carries,
                       coalesce(
                           sum(greatest(d_start - d_end, 0.0)), 0.0
                       ) AS progressive_carry_distance,
                       count(*) FILTER (
                           WHERE location_x < 80.0
                             AND end_location_x >= 80.0
                       )::double precision AS carries_into_final_third,
                       count(*) FILTER (
                           WHERE NOT start_in_box
                             AND end_in_box
                       )::double precision AS carries_into_penalty_area
                FROM carries
                GROUP BY entity_id, match_id
            )
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT a.entity_id, a.match_id, v.stat_key, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('progressive_carries', a.progressive_carries),
                ('progressive_carry_distance', a.progressive_carry_distance),
                ('carries_into_final_third', a.carries_into_final_third),
                ('carries_into_penalty_area', a.carries_into_penalty_area)
            ) AS v(stat_key, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _touches(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH touch_events AS (
                SELECT e.player_id,
                       e.team_id,
                       e.match_id,
                       CASE
                           WHEN e.location_x < 40.0 THEN 'def'
                           WHEN e.location_x < 80.0 THEN 'mid'
                           ELSE 'att'
                       END AS third,
                       {_START_IN_BOX} AS in_box,
                       e.possession,
                       e.index
                FROM event e
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.type_name IN (
                      'Pass', 'Ball Receipt*', 'Carry', 'Dribble', 'Shot',
                      'Clearance', 'Interception', 'Miscontrol', 'Dispossessed',
                      'Ball Recovery', 'Block', 'Own Goal Against'
                  )
                  AND NOT (
                      e.type_name = 'Ball Receipt*'
                      AND coalesce(e.ball_receipt_outcome, '') = 'Incomplete'
                  )
                  AND NOT (
                      e.type_name = 'Ball Recovery'
                      AND e.ball_recovery_recovery_failure IS TRUE
                  )
                  AND e.location_x IS NOT NULL
                  AND e.location_y IS NOT NULL
            ),
            marked AS (
                SELECT player_id,
                       team_id,
                       match_id,
                       third,
                       in_box,
                       lag(player_id) OVER (
                           PARTITION BY possession ORDER BY index
                       ) AS prev_player_id,
                       lag(third) OVER (
                           PARTITION BY possession ORDER BY index
                       ) AS prev_third,
                       lag(in_box) OVER (
                           PARTITION BY possession ORDER BY index
                       ) AS prev_in_box
                FROM touch_events
            ),
            agg AS (
                SELECT t.{entity}_id AS entity_id,
                       t.match_id,
                       count(*) FILTER (
                           WHERE t.third = 'def'
                             AND (
                                 t.player_id IS NULL
                                 OR t.prev_player_id IS DISTINCT FROM t.player_id
                                 OR t.prev_third IS DISTINCT FROM t.third
                             )
                       )::double precision AS touches_def_3rd,
                       count(*) FILTER (
                           WHERE t.third = 'mid'
                             AND (
                                 t.player_id IS NULL
                                 OR t.prev_player_id IS DISTINCT FROM t.player_id
                                 OR t.prev_third IS DISTINCT FROM t.third
                             )
                       )::double precision AS touches_mid_3rd,
                       count(*) FILTER (
                           WHERE t.third = 'att'
                             AND (
                                 t.player_id IS NULL
                                 OR t.prev_player_id IS DISTINCT FROM t.player_id
                                 OR t.prev_third IS DISTINCT FROM t.third
                             )
                       )::double precision AS touches_att_3rd,
                       count(*) FILTER (
                           WHERE t.in_box
                             AND (
                                 t.player_id IS NULL
                                 OR t.prev_player_id IS DISTINCT FROM t.player_id
                                 OR t.prev_in_box IS NOT TRUE
                             )
                       )::double precision AS touches_att_pen
                FROM marked t
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = t.{entity}_id AND s.match_id = t.match_id
                GROUP BY t.{entity}_id, t.match_id
            )
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT a.entity_id, a.match_id, v.stat_key, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('touches_def_3rd', a.touches_def_3rd),
                ('touches_mid_3rd', a.touches_mid_3rd),
                ('touches_att_3rd', a.touches_att_3rd),
                ('touches_att_pen', a.touches_att_pen)
            ) AS v(stat_key, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _field_tilt(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    if entity != "team":
        return
    session.execute(
        text(
            """
            WITH team_passes AS (
                SELECT s.team_id,
                       s.match_id,
                       count(e.id)::double precision AS passes
                FROM team_match_stats s
                LEFT JOIN event e
                  ON e.match_id = s.match_id
                 AND e.team_id = s.team_id
                 AND e.period <> 5
                 AND e.type_name = 'Pass'
                 AND e.location_x >= 80.0
                WHERE s.match_id = :match_id
                GROUP BY s.team_id, s.match_id
            ),
            totals AS (
                SELECT team_id,
                       match_id,
                       passes,
                       sum(passes) OVER () AS match_total
                FROM team_passes
            )
            INSERT INTO team_match_stat_value (
                team_id, match_id, stat_key, total
            )
            SELECT t.team_id, t.match_id, v.stat_key, v.total
            FROM totals t
            CROSS JOIN LATERAL (VALUES
                ('final_third_passes', t.passes),
                ('_final_third_passes_total', t.match_total)
            ) AS v(stat_key, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _opponents_bypassed(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT e.{entity}_id, e.match_id, 'opponents_bypassed',
                   count(*)::double precision
            FROM event e
            JOIN {entity}_match_stats s
              ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
            JOIN frame360 f ON f.event_id = e.id
            CROSS JOIN LATERAL jsonb_array_elements(
                CASE
                    WHEN f.freeze_frame IS NOT NULL
                     AND jsonb_typeof(f.freeze_frame::jsonb) = 'array'
                    THEN f.freeze_frame::jsonb
                    ELSE '[]'::jsonb
                END
            ) AS ff
            WHERE e.match_id = :match_id
              AND e.period <> 5
              AND (
                  (
                      e.type_name = 'Pass'
                      AND e.pass_outcome IS NULL
                      AND {_OPEN_PLAY_PASS}
                  )
                  OR e.type_name = 'Carry'
              )
              AND e.location_x IS NOT NULL
              AND e.end_location_x IS NOT NULL
              AND e.end_location_x > e.location_x
              AND coalesce((ff->>'teammate')::boolean, true) IS FALSE
              AND (
                  CASE
                      WHEN jsonb_typeof(ff->'location') = 'array'
                       AND jsonb_array_length(ff->'location') >= 2
                      THEN (ff->'location'->>0)::double precision
                  END
              ) > e.location_x
              AND (
                  CASE
                      WHEN jsonb_typeof(ff->'location') = 'array'
                       AND jsonb_array_length(ff->'location') >= 2
                      THEN (ff->'location'->>0)::double precision
                  END
              ) <= e.end_location_x
            GROUP BY e.{entity}_id, e.match_id
            HAVING count(*) > 0
            """
        ),
        {"match_id": match_id},
    )


CALCULATORS = (
    _crosses_completed,
    _pass_progression,
    _progressive_passes_received,
    _carry_progression,
    _touches,
    _field_tilt,
    _opponents_bypassed,
)
