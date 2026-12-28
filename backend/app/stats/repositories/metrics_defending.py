"""Defending and pressing match metric calculators."""

import uuid
from collections.abc import Callable
from typing import Literal

from sqlalchemy import text
from sqlmodel import Session

Entity = Literal["player", "team"]
Calculator = Callable[[Session, Entity, uuid.UUID], None]

_NON_PLAY_EVENT_TYPES = (
    "('Starting XI', 'Half Start', 'Half End', 'Substitution',"
    " 'Tactical Shift', 'Injury Stoppage', 'Referee Ball-Drop',"
    " 'Player Off', 'Player On', 'Bad Behaviour', 'Camera On',"
    " 'Camera off', 'Offside')"
)
_WON_OUTCOMES = "('Won', 'Success', 'Success In Play', 'Success Out')"


def _ppda(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    if entity != "team":
        return
    session.execute(
        text(
            """
            WITH opp_passes AS (
                SELECT s.team_id,
                       s.match_id,
                       count(e.id)::double precision AS opp_pass_count
                FROM team_match_stats s
                LEFT JOIN event e
                  ON e.match_id = s.match_id
                 AND e.team_id <> s.team_id
                 AND e.period <> 5
                 AND e.type_name = 'Pass'
                 AND e.pass_outcome IS NULL
                 AND e.location_x IS NOT NULL
                 AND e.location_x < 72.0
                WHERE s.match_id = :match_id
                GROUP BY s.team_id, s.match_id
            ),
            def_actions AS (
                SELECT s.team_id,
                       s.match_id,
                       count(e.id)::double precision AS def_action_count
                FROM team_match_stats s
                LEFT JOIN event e
                  ON e.match_id = s.match_id
                 AND e.team_id = s.team_id
                 AND e.period <> 5
                 AND e.location_x IS NOT NULL
                 AND e.location_x >= 48.0
                 AND (
                     (e.type_name = 'Duel' AND e.duel_type = 'Tackle')
                     OR e.type_name IN (
                         'Interception', 'Foul Committed', 'Dribbled Past'
                     )
                 )
                WHERE s.match_id = :match_id
                GROUP BY s.team_id, s.match_id
            ),
            combined AS (
                SELECT op.team_id,
                       op.match_id,
                       op.opp_pass_count,
                       da.def_action_count
                FROM opp_passes op
                JOIN def_actions da
                  ON da.team_id = op.team_id AND da.match_id = op.match_id
            )
            INSERT INTO team_match_metric (
                team_id, match_id, name, total
            )
            SELECT c.team_id, c.match_id, v.name, v.total
            FROM combined c
            CROSS JOIN LATERAL (VALUES
                ('_ppda_opp_passes', c.opp_pass_count),
                ('_ppda_def_actions', c.def_action_count)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _pressure_regains(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH agg AS (
                SELECT e.{entity}_id AS entity_id,
                       e.match_id,
                       count(*)::double precision AS pressure_regains,
                       count(*) FILTER (
                           WHERE e.counterpress IS TRUE
                       )::double precision AS counterpress_regains
                FROM event e
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.type_name = 'Pressure'
                  AND EXISTS (
                      SELECT 1
                      FROM event other
                      WHERE other.match_id = e.match_id
                        AND other.period = e.period
                        AND other.index > e.index
                        AND other.possession_team_id = e.team_id
                        AND other.type_name NOT IN {_NON_PLAY_EVENT_TYPES}
                        AND (other.minute * 60 + other.second)
                            - (e.minute * 60 + e.second) BETWEEN 0 AND 5
                  )
                GROUP BY e.{entity}_id, e.match_id
            )
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT a.entity_id, a.match_id, v.name, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('Pressure regains', a.pressure_regains),
                ('Counterpress regains', a.counterpress_regains)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _high_turnovers(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH agg AS (
                SELECT e.{entity}_id AS entity_id,
                       e.match_id,
                       count(*)::double precision AS high_turnovers,
                       count(*) FILTER (
                           WHERE EXISTS (
                               SELECT 1
                               FROM event sh
                               WHERE sh.match_id = e.match_id
                                 AND sh.period <> 5
                                 AND sh.type_name = 'Shot'
                                 AND sh.team_id = e.team_id
                                 AND sh.possession = e.possession
                                 AND sh.index > e.index
                           )
                       )::double precision AS high_turnovers_to_shot
                FROM event e
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.location_x IS NOT NULL
                  AND e.location_x >= 80.0
                  AND (
                      (
                          e.type_name = 'Ball Recovery'
                          AND e.ball_recovery_recovery_failure IS NOT TRUE
                      )
                      OR (
                          e.type_name = 'Interception'
                          AND e.interception_outcome IN {_WON_OUTCOMES}
                      )
                      OR (
                          e.type_name = 'Duel'
                          AND e.duel_type = 'Tackle'
                          AND e.duel_outcome IN {_WON_OUTCOMES}
                      )
                  )
                GROUP BY e.{entity}_id, e.match_id
            )
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT a.entity_id, a.match_id, v.name, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('High turnovers', a.high_turnovers),
                ('High turnovers to shot', a.high_turnovers_to_shot)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _defensive_action_height(
    session: Session, entity: Entity, match_id: uuid.UUID
) -> None:
    session.execute(
        text(
            f"""
            WITH agg AS (
                SELECT e.{entity}_id AS entity_id,
                       e.match_id,
                       coalesce(sum(e.location_x), 0.0) AS def_action_x_sum,
                       count(*)::double precision AS def_action_count
                FROM event e
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.location_x IS NOT NULL
                  AND (
                      e.type_name IN ('Interception', 'Clearance', 'Pressure')
                      OR (e.type_name = 'Duel' AND e.duel_type = 'Tackle')
                  )
                GROUP BY e.{entity}_id, e.match_id
            )
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT a.entity_id, a.match_id, v.name, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('_def_action_x_sum', a.def_action_x_sum),
                ('_def_action_count', a.def_action_count)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _padj_possession(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    if entity == "team":
        target_select = "SELECT t.team_id AS entity_id, t.match_id, t.opp_poss, t.match_total FROM totals t"
    else:
        target_select = (
            "SELECT s.player_id AS entity_id, t.match_id, t.opp_poss, t.match_total"
            " FROM totals t"
            " JOIN player_match_stats s"
            "   ON s.team_id = t.team_id"
            "  AND s.match_id = t.match_id"
            "  AND s.appeared IS TRUE"
        )
    session.execute(
        text(
            f"""
            WITH spells AS (
                SELECT period,
                       possession,
                       possession_team_id AS team_id,
                       greatest(
                           max(minute * 60.0 + second + coalesce(duration, 0.0))
                           - min(minute * 60.0 + second),
                           0.0
                       ) AS spell_seconds
                FROM event
                WHERE match_id = :match_id
                  AND period <> 5
                  AND possession IS NOT NULL
                  AND possession_team_id IS NOT NULL
                GROUP BY period, possession, possession_team_id
                HAVING count(*) FILTER (WHERE team_id = possession_team_id) > 0
            ),
            match_teams AS (
                SELECT id AS match_id, home_team_id AS team_id
                FROM soccer_match
                WHERE id = :match_id
                UNION
                SELECT id AS match_id, away_team_id AS team_id
                FROM soccer_match
                WHERE id = :match_id
            ),
            team_poss AS (
                SELECT mt.team_id,
                       mt.match_id,
                       coalesce(sum(sp.spell_seconds), 0.0) AS own_poss
                FROM match_teams mt
                LEFT JOIN spells sp ON sp.team_id = mt.team_id
                GROUP BY mt.team_id, mt.match_id
            ),
            totals AS (
                SELECT team_id,
                       match_id,
                       sum(own_poss) OVER () - own_poss AS opp_poss,
                       sum(own_poss) OVER () AS match_total
                FROM team_poss
            ),
            targets AS (
                {target_select}
            )
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT tg.entity_id, tg.match_id, v.name, v.total
            FROM targets tg
            CROSS JOIN LATERAL (VALUES
                ('_padj_opp_poss_seconds', tg.opp_poss),
                ('_padj_match_poss_seconds', tg.match_total)
            ) AS v(name, total)
            WHERE tg.match_total > 0 AND v.total > 0
            """
        ),
        {"match_id": match_id},
    )


CALCULATORS: tuple[Calculator, ...] = (
    _ppda,
    _pressure_regains,
    _high_turnovers,
    _defensive_action_height,
    _padj_possession,
)
