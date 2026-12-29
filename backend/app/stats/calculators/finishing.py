import uuid
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

Entity = Literal["player", "team"]

_DIST_START = "sqrt(power(120.0 - e.location_x, 2) + power(40.0 - e.location_y, 2))"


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
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT c.entity_id, c.match_id, v.stat_key, v.total
            FROM created c
            CROSS JOIN LATERAL (VALUES
                ('xag', c.xag),
                ('big_chances_created', c.big_chances_created)
            ) AS v(stat_key, total)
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
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT a.entity_id, a.match_id, v.stat_key, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('non_penalty_goals', a.npg),
                ('npxg', a.npxg),
                ('_np_shots', a.np_shots),
                ('big_chances', a.big_chances),
                ('penalties', a.penalties),
                ('penalties_scored', a.penalties_scored),
                ('open_play_shots', a.open_play_shots),
                ('open_play_xg', a.open_play_xg),
                ('set_piece_shots', a.set_piece_shots),
                ('set_piece_xg', a.set_piece_xg),
                ('_shot_distance_sum', a.shot_distance_sum),
                ('_shot_distance_count', a.shot_distance_count)
            ) AS v(stat_key, total)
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
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT a.entity_id, a.match_id, v.stat_key, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('sca', a.sca),
                ('gca', a.gca)
            ) AS v(stat_key, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


CALCULATORS = (
    _chance_creation,
    _shot_finishing,
    _shot_creating_actions,
)
