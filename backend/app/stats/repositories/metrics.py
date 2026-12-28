"""Stores additive float and compound metrics (core.metrics) beside event
counts and key stats. Season and career totals are plain sums of match totals.
"""

import uuid
from collections.abc import Callable
from typing import Literal

from sqlalchemy import text
from sqlmodel import Session

from app.stats.repositories import (
    metrics_defending,
    metrics_goalkeeping,
    metrics_possession,
)

Entity = Literal["player", "team"]
Calculator = Callable[[Session, Entity, uuid.UUID], None]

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


def _checked(entity: Entity) -> Entity:
    if entity not in ("player", "team"):
        raise ValueError(entity)
    return entity


def _crosses_completed(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT e.{entity}_id, e.match_id, 'Crosses completed',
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
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT a.entity_id, a.match_id, v.name, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('Progressive passes', a.progressive_passes),
                ('Progressive pass distance', a.progressive_pass_distance),
                ('Passes into final third', a.passes_into_final_third),
                ('Passes into penalty area', a.passes_into_penalty_area),
                ('Deep completions', a.deep_completions)
            ) AS v(name, total)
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
            INSERT INTO player_match_metric (
                player_id, match_id, name, total
            )
            SELECT e.pass_recipient_id, e.match_id,
                   'Progressive passes received',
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
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT a.entity_id, a.match_id, v.name, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('Progressive carries', a.progressive_carries),
                ('Progressive carry distance', a.progressive_carry_distance),
                ('Carries into final third', a.carries_into_final_third),
                ('Carries into penalty area', a.carries_into_penalty_area)
            ) AS v(name, total)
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
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT a.entity_id, a.match_id, v.name, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('Touches (Def 3rd)', a.touches_def_3rd),
                ('Touches (Mid 3rd)', a.touches_mid_3rd),
                ('Touches (Att 3rd)', a.touches_att_3rd),
                ('Touches (Att Pen)', a.touches_att_pen)
            ) AS v(name, total)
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
            INSERT INTO team_match_metric (
                team_id, match_id, name, total
            )
            SELECT t.team_id, t.match_id, v.name, v.total
            FROM totals t
            CROSS JOIN LATERAL (VALUES
                ('Final third passes', t.passes),
                ('_final_third_passes_total', t.match_total)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _opponents_bypassed(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT e.{entity}_id, e.match_id, 'Opponents bypassed',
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


def _chance_creation(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH created AS (
                SELECT p.{entity}_id AS entity_id,
                       p.match_id,
                       coalesce(sum(sh.shot_statsbomb_xg), 0.0) AS xag,
                       count(*) FILTER (
                           WHERE coalesce(sh.shot_statsbomb_xg, 0.0) >= 0.30
                              OR sh.shot_one_on_one IS TRUE
                              OR sh.shot_open_goal IS TRUE
                       )::double precision AS big_chances_created
                FROM event p
                JOIN event sh
                  ON sh.id = p.assisted_shot_event_id AND sh.period <> 5
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = p.{entity}_id AND s.match_id = p.match_id
                WHERE p.match_id = :match_id
                  AND p.period <> 5
                  AND p.type_name = 'Pass'
                  AND p.assisted_shot_event_id IS NOT NULL
                GROUP BY p.{entity}_id, p.match_id
            )
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT c.entity_id, c.match_id, v.name, v.total
            FROM created c
            CROSS JOIN LATERAL (VALUES
                ('xAG', c.xag),
                ('Big chances created', c.big_chances_created)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _shot_finishing(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH shots AS (
                SELECT e.{entity}_id AS entity_id,
                       e.match_id,
                       e.shot_outcome,
                       e.shot_statsbomb_xg,
                       coalesce(e.shot_type, '') = 'Penalty' AS is_penalty,
                       (
                           coalesce(e.shot_type, '') <> 'Penalty'
                           AND (
                               coalesce(e.shot_type, '') IN ('Free Kick', 'Corner')
                               OR coalesce(e.play_pattern_name, '') IN (
                                   'From Corner', 'From Free Kick', 'From Throw In',
                                   'From Goal Kick', 'From Kick Off'
                               )
                           )
                       ) AS is_set_piece,
                       (
                           coalesce(e.shot_type, '') <> 'Penalty'
                           AND (
                               coalesce(e.shot_statsbomb_xg, 0.0) >= 0.30
                               OR e.shot_one_on_one IS TRUE
                               OR e.shot_open_goal IS TRUE
                           )
                       ) AS is_big_chance,
                       CASE
                           WHEN e.location_x IS NOT NULL AND e.location_y IS NOT NULL
                           THEN {_DIST_START}
                       END AS shot_dist
                FROM event e
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.type_name = 'Shot'
            ),
            agg AS (
                SELECT entity_id,
                       match_id,
                       count(*) FILTER (
                           WHERE NOT is_penalty AND shot_outcome = 'Goal'
                       )::double precision AS npg,
                       coalesce(
                           sum(shot_statsbomb_xg) FILTER (WHERE NOT is_penalty), 0.0
                       ) AS npxg,
                       count(*) FILTER (
                           WHERE NOT is_penalty
                       )::double precision AS np_shots,
                       count(*) FILTER (
                           WHERE is_big_chance
                       )::double precision AS big_chances,
                       count(*) FILTER (
                           WHERE is_penalty
                       )::double precision AS penalties,
                       count(*) FILTER (
                           WHERE is_penalty AND shot_outcome = 'Goal'
                       )::double precision AS penalties_scored,
                       count(*) FILTER (
                           WHERE NOT is_penalty AND NOT is_set_piece
                       )::double precision AS open_play_shots,
                       coalesce(
                           sum(shot_statsbomb_xg) FILTER (
                               WHERE NOT is_penalty AND NOT is_set_piece
                           ),
                           0.0
                       ) AS open_play_xg,
                       count(*) FILTER (
                           WHERE is_set_piece
                       )::double precision AS set_piece_shots,
                       coalesce(
                           sum(shot_statsbomb_xg) FILTER (WHERE is_set_piece), 0.0
                       ) AS set_piece_xg,
                       coalesce(
                           sum(shot_dist) FILTER (
                               WHERE NOT is_penalty AND shot_dist IS NOT NULL
                           ),
                           0.0
                       ) AS shot_distance_sum,
                       count(*) FILTER (
                           WHERE NOT is_penalty AND shot_dist IS NOT NULL
                       )::double precision AS shot_distance_count
                FROM shots
                GROUP BY entity_id, match_id
            )
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT a.entity_id, a.match_id, v.name, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('Non-penalty goals', a.npg),
                ('npxG', a.npxg),
                ('_np_shots', a.np_shots),
                ('Big chances', a.big_chances),
                ('Penalties', a.penalties),
                ('Penalties scored', a.penalties_scored),
                ('Open-play shots', a.open_play_shots),
                ('Open-play xG', a.open_play_xg),
                ('Set-piece shots', a.set_piece_shots),
                ('Set-piece xG', a.set_piece_xg),
                ('_shot_distance_sum', a.shot_distance_sum),
                ('_shot_distance_count', a.shot_distance_count)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _shot_creating_actions(
    session: Session, entity: Entity, match_id: uuid.UUID
) -> None:
    session.execute(
        text(
            f"""
            WITH shots AS (
                SELECT e.id,
                       e.team_id,
                       e.possession,
                       e.index,
                       coalesce(e.shot_outcome, '') = 'Goal' AS is_goal
                FROM event e
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.type_name = 'Shot'
            ),
            actions AS (
                SELECT e.{entity}_id AS entity_id,
                       e.match_id,
                       e.team_id,
                       e.possession,
                       e.index
                FROM event e
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND (
                      (e.type_name = 'Pass' AND e.pass_outcome IS NULL)
                      OR (
                          e.type_name = 'Dribble'
                          AND e.dribble_outcome = 'Complete'
                      )
                      OR (
                          e.type_name = 'Carry'
                          AND e.location_x IS NOT NULL
                          AND e.location_y IS NOT NULL
                          AND e.end_location_x IS NOT NULL
                          AND e.end_location_y IS NOT NULL
                          AND sqrt(
                              power(e.end_location_x - e.location_x, 2)
                              + power(e.end_location_y - e.location_y, 2)
                          ) >= 5.0
                      )
                      OR e.type_name = 'Foul Won'
                      OR e.type_name = 'Shot'
                  )
            ),
            ranked AS (
                SELECT a.entity_id,
                       a.match_id,
                       sh.is_goal,
                       row_number() OVER (
                           PARTITION BY sh.id ORDER BY a.index DESC
                       ) AS rn
                FROM shots sh
                JOIN actions a
                  ON a.team_id = sh.team_id
                 AND a.possession = sh.possession
                 AND a.index < sh.index
            ),
            agg AS (
                SELECT r.entity_id,
                       r.match_id,
                       count(*)::double precision AS sca,
                       count(*) FILTER (WHERE r.is_goal)::double precision AS gca
                FROM ranked r
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = r.entity_id AND s.match_id = r.match_id
                WHERE r.rn <= 2
                GROUP BY r.entity_id, r.match_id
            )
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT a.entity_id, a.match_id, v.name, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('SCA', a.sca),
                ('GCA', a.gca)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


_CALCULATORS: tuple[Calculator, ...] = (
    _crosses_completed,
    _pass_progression,
    _progressive_passes_received,
    _carry_progression,
    _touches,
    _field_tilt,
    _opponents_bypassed,
    _chance_creation,
    _shot_finishing,
    _shot_creating_actions,
    *metrics_possession.CALCULATORS,
    *metrics_defending.CALCULATORS,
    *metrics_goalkeeping.CALCULATORS,
)


def write_match(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    entity = _checked(entity)
    for calculate in _CALCULATORS:
        calculate(session, entity, match_id)


def season_sql(entity: Entity) -> str:
    entity = _checked(entity)
    return f"""
INSERT INTO {entity}_competition_season_metric (
    {entity}_id, competition_season_id, name, total
)
SELECT s.{entity}_id, s.competition_season_id, m.name, sum(m.total)
FROM {entity}_match_stats s
JOIN {entity}_match_metric m
  ON m.{entity}_id = s.{entity}_id AND m.match_id = s.match_id
WHERE s.{entity}_id = :entity_id
  AND s.competition_season_id = :competition_season_id
GROUP BY s.{entity}_id, s.competition_season_id, m.name
"""


def career_sql(entity: Entity) -> str:
    entity = _checked(entity)
    return f"""
INSERT INTO {entity}_career_metric ({entity}_id, name, total)
SELECT {entity}_id, name, sum(total)
FROM {entity}_competition_season_metric
WHERE {entity}_id = :entity_id
GROUP BY {entity}_id, name
"""
