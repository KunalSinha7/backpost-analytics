import uuid
from typing import Literal

from sqlalchemy import text
from sqlalchemy.orm import Session

Entity = Literal["player", "team"]

_GOAL_POST_LEFT_Y = 36.0
_GOAL_POST_RIGHT_Y = 44.0
_GOAL_LINE_X = 120.0
_CLOSE_DEFENDER_DIST_SQ = 9.0


def _gk_crosses_and_distribution(
    session: Session, entity: Entity, match_id: uuid.UUID
) -> None:
    session.execute(
        text(
            f"""
            WITH crosses AS (
                SELECT DISTINCT l.{entity}_id AS entity_id,
                       l.match_id,
                       e.id
                FROM lineup l
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = l.{entity}_id AND s.match_id = l.match_id
                JOIN lineup_position lp ON lp.lineup_id = l.id
                JOIN position pos
                  ON pos.id = lp.position_id AND pos.name = 'Goalkeeper'
                JOIN event e
                  ON e.match_id = l.match_id
                 AND e.period <> 5
                 AND (e.period, e.minute * 60 + e.second)
                     >= (lp.from_period, lp.from_seconds)
                 AND (e.period, e.minute * 60 + e.second)
                     < (lp.to_period, lp.to_seconds)
                WHERE l.match_id = :match_id
                  AND e.team_id <> l.team_id
                  AND e.type_name = 'Pass'
                  AND e.pass_cross IS TRUE
            ),
            cross_agg AS (
                SELECT entity_id,
                       match_id,
                       count(*)::double precision AS crosses_faced
                FROM crosses
                GROUP BY entity_id, match_id
            ),
            own_events AS (
                SELECT DISTINCT l.{entity}_id AS entity_id,
                       l.match_id,
                       e.id,
                       e.type_name,
                       e.pass_length,
                       e.pass_outcome,
                       e.goalkeeper_type,
                       e.location_x
                FROM lineup l
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = l.{entity}_id AND s.match_id = l.match_id
                JOIN lineup_position lp ON lp.lineup_id = l.id
                JOIN position pos
                  ON pos.id = lp.position_id AND pos.name = 'Goalkeeper'
                JOIN event e
                  ON e.match_id = l.match_id
                 AND e.period <> 5
                 AND (e.period, e.minute * 60 + e.second)
                     >= (lp.from_period, lp.from_seconds)
                 AND (e.period, e.minute * 60 + e.second)
                     < (lp.to_period, lp.to_seconds)
                WHERE l.match_id = :match_id
                  AND e.team_id = l.team_id
                  AND e.player_id = l.player_id
                  AND (
                      e.type_name = 'Pass'
                      OR (
                          e.type_name = 'Goal Keeper'
                          AND e.goalkeeper_type = 'Keeper Sweeper'
                          AND e.location_x IS NOT NULL
                      )
                  )
            ),
            own_agg AS (
                SELECT entity_id,
                       match_id,
                       count(*) FILTER (
                           WHERE type_name = 'Pass' AND pass_length >= 40.0
                       )::double precision AS launches,
                       count(*) FILTER (
                           WHERE type_name = 'Pass'
                             AND pass_length >= 40.0
                             AND pass_outcome IS NULL
                       )::double precision AS launches_completed,
                       count(*) FILTER (
                           WHERE type_name = 'Pass'
                       )::double precision AS passes_total,
                       coalesce(
                           sum(location_x) FILTER (
                               WHERE type_name = 'Goal Keeper'
                           ),
                           0.0
                       ) AS sweeper_x_sum,
                       count(*) FILTER (
                           WHERE type_name = 'Goal Keeper'
                       )::double precision AS sweeper_count
                FROM own_events
                GROUP BY entity_id, match_id
            ),
            combined AS (
                SELECT coalesce(c.entity_id, o.entity_id) AS entity_id,
                       coalesce(c.match_id, o.match_id) AS match_id,
                       coalesce(c.crosses_faced, 0.0) AS crosses_faced,
                       coalesce(o.launches, 0.0) AS launches,
                       coalesce(o.launches_completed, 0.0) AS launches_completed,
                       coalesce(o.passes_total, 0.0) AS passes_total,
                       coalesce(o.sweeper_x_sum, 0.0) AS sweeper_x_sum,
                       coalesce(o.sweeper_count, 0.0) AS sweeper_count
                FROM cross_agg c
                FULL OUTER JOIN own_agg o
                  ON o.entity_id = c.entity_id AND o.match_id = c.match_id
            )
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT a.entity_id, a.match_id, v.stat_key, v.total
            FROM combined a
            CROSS JOIN LATERAL (VALUES
                ('_gk_crosses_faced', a.crosses_faced),
                ('gk_launches', a.launches),
                ('gk_launches_completed', a.launches_completed),
                ('_gk_passes_total', a.passes_total),
                ('_gk_sweeper_x_sum', a.sweeper_x_sum),
                ('_gk_sweeper_count', a.sweeper_count)
            ) AS v(stat_key, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _on_pitch_plus_minus(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    if entity != "player":
        return
    session.execute(
        text(
            """
            WITH on_pitch AS (
                SELECT DISTINCT l.player_id,
                       l.match_id,
                       l.team_id AS own_team_id,
                       e.id,
                       e.type_name,
                       e.team_id,
                       e.shot_outcome,
                       e.shot_statsbomb_xg
                FROM lineup l
                JOIN player_match_stats s
                  ON s.player_id = l.player_id AND s.match_id = l.match_id
                JOIN lineup_position lp ON lp.lineup_id = l.id
                JOIN event e
                  ON e.match_id = l.match_id
                 AND e.period <> 5
                 AND (e.period, e.minute * 60 + e.second)
                     >= (lp.from_period, lp.from_seconds)
                 AND (e.period, e.minute * 60 + e.second)
                     < (lp.to_period, lp.to_seconds)
                WHERE l.match_id = :match_id
                  AND e.type_name IN ('Shot', 'Own Goal Against')
            ),
            agg AS (
                SELECT player_id,
                       match_id,
                       count(*) FILTER (
                           WHERE (
                               type_name = 'Shot'
                               AND shot_outcome = 'Goal'
                               AND team_id = own_team_id
                           )
                              OR (
                                  type_name = 'Own Goal Against'
                                  AND team_id <> own_team_id
                              )
                       )::double precision AS team_goals,
                       count(*) FILTER (
                           WHERE (
                               type_name = 'Shot'
                               AND shot_outcome = 'Goal'
                               AND team_id <> own_team_id
                           )
                              OR (
                                  type_name = 'Own Goal Against'
                                  AND team_id = own_team_id
                              )
                       )::double precision AS opp_goals,
                       coalesce(
                           sum(shot_statsbomb_xg) FILTER (
                               WHERE type_name = 'Shot' AND team_id = own_team_id
                           ),
                           0.0
                       ) AS team_xg,
                       coalesce(
                           sum(shot_statsbomb_xg) FILTER (
                               WHERE type_name = 'Shot' AND team_id <> own_team_id
                           ),
                           0.0
                       ) AS opp_xg
                FROM on_pitch
                GROUP BY player_id, match_id
            )
            INSERT INTO player_match_stat_value (
                player_id, match_id, stat_key, total
            )
            SELECT a.player_id, a.match_id, v.stat_key, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('team_goals_on_pitch', a.team_goals),
                ('opp_goals_on_pitch', a.opp_goals),
                ('team_xg_on_pitch', a.team_xg),
                ('opp_xg_on_pitch', a.opp_xg)
            ) AS v(stat_key, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _shot_congestion(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH shots_with_ff AS (
                SELECT e.id AS event_id,
                       e.{entity}_id AS entity_id,
                       e.match_id,
                       e.location_x AS sx,
                       e.location_y AS sy
                FROM event e
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.type_name = 'Shot'
                  AND e.location_x IS NOT NULL
                  AND e.location_y IS NOT NULL
                  AND EXISTS (
                      SELECT 1 FROM shot_freeze_frame ff WHERE ff.event_id = e.id
                  )
            ),
            per_shot AS (
                SELECT sh.entity_id,
                       sh.match_id,
                       sh.event_id,
                       count(DISTINCT coalesce(ff.player_id, ff.id)) FILTER (
                           WHERE ff.is_teammate IS FALSE
                             AND ff.location_x IS NOT NULL
                             AND ff.location_y IS NOT NULL
                             AND (
                                 (
                                     power(ff.location_x - sh.sx, 2)
                                     + power(ff.location_y - sh.sy, 2)
                                     <= {_CLOSE_DEFENDER_DIST_SQ}
                                 )
                                 OR (
                                     (
                                         (ff.location_x - {_GOAL_LINE_X})
                                         * (sh.sy - {_GOAL_POST_LEFT_Y})
                                         - (sh.sx - {_GOAL_LINE_X})
                                         * (ff.location_y - {_GOAL_POST_LEFT_Y})
                                     ) >= 0
                                     AND (
                                         (ff.location_x - {_GOAL_LINE_X})
                                         * ({_GOAL_POST_LEFT_Y} - {_GOAL_POST_RIGHT_Y})
                                     ) >= 0
                                     AND (
                                         (ff.location_x - sh.sx)
                                         * ({_GOAL_POST_RIGHT_Y} - sh.sy)
                                         - ({_GOAL_LINE_X} - sh.sx)
                                         * (ff.location_y - sh.sy)
                                     ) >= 0
                                 )
                                 OR (
                                     (
                                         (ff.location_x - {_GOAL_LINE_X})
                                         * (sh.sy - {_GOAL_POST_LEFT_Y})
                                         - (sh.sx - {_GOAL_LINE_X})
                                         * (ff.location_y - {_GOAL_POST_LEFT_Y})
                                     ) <= 0
                                     AND (
                                         (ff.location_x - {_GOAL_LINE_X})
                                         * ({_GOAL_POST_LEFT_Y} - {_GOAL_POST_RIGHT_Y})
                                     ) <= 0
                                     AND (
                                         (ff.location_x - sh.sx)
                                         * ({_GOAL_POST_RIGHT_Y} - sh.sy)
                                         - ({_GOAL_LINE_X} - sh.sx)
                                         * (ff.location_y - sh.sy)
                                     ) <= 0
                                 )
                             )
                       )::double precision AS congestion
                FROM shots_with_ff sh
                LEFT JOIN shot_freeze_frame ff ON ff.event_id = sh.event_id
                GROUP BY sh.entity_id, sh.match_id, sh.event_id
            ),
            agg AS (
                SELECT entity_id,
                       match_id,
                       coalesce(sum(congestion), 0.0) AS congestion_sum,
                       count(*)::double precision AS congestion_count
                FROM per_shot
                GROUP BY entity_id, match_id
            )
            INSERT INTO {entity}_match_stat_value (
                {entity}_id, match_id, stat_key, total
            )
            SELECT a.entity_id, a.match_id, v.stat_key, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('_shot_congestion_sum', a.congestion_sum),
                ('_shot_congestion_count', a.congestion_count)
            ) AS v(stat_key, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


CALCULATORS = (
    _gk_crosses_and_distribution,
    _on_pitch_plus_minus,
    _shot_congestion,
)
