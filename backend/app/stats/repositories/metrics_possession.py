"""Passing profile and team possession/build-up metric calculators (#200)."""

import uuid
from typing import Literal

from sqlalchemy import text
from sqlmodel import Session

Entity = Literal["player", "team"]

_NON_PLAY_EVENTS = (
    "('Starting XI', 'Half Start', 'Half End', 'Substitution', 'Tactical Shift',"
    " 'Injury Stoppage', 'Referee Ball-Drop', 'Player Off', 'Player On',"
    " 'Bad Behaviour', 'Camera On', 'Camera off', 'Offside')"
)


def _passing_profile(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    session.execute(
        text(
            f"""
            WITH passes AS (
                SELECT e.{entity}_id AS entity_id,
                       e.match_id,
                       e.pass_length,
                       e.pass_outcome IS NULL AS is_complete,
                       e.under_pressure IS TRUE AS is_under_pressure
                FROM event e
                JOIN {entity}_match_stats s
                  ON s.{entity}_id = e.{entity}_id AND s.match_id = e.match_id
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.type_name = 'Pass'
            ),
            agg AS (
                SELECT entity_id,
                       match_id,
                       count(*) FILTER (
                           WHERE pass_length IS NOT NULL AND pass_length < 15.0
                       )::double precision AS short_passes,
                       count(*) FILTER (
                           WHERE pass_length IS NOT NULL
                             AND pass_length < 15.0
                             AND is_complete
                       )::double precision AS short_passes_completed,
                       count(*) FILTER (
                           WHERE pass_length IS NOT NULL
                             AND pass_length >= 15.0
                             AND pass_length <= 30.0
                       )::double precision AS medium_passes,
                       count(*) FILTER (
                           WHERE pass_length IS NOT NULL
                             AND pass_length >= 15.0
                             AND pass_length <= 30.0
                             AND is_complete
                       )::double precision AS medium_passes_completed,
                       count(*) FILTER (
                           WHERE pass_length IS NOT NULL AND pass_length > 30.0
                       )::double precision AS long_passes,
                       count(*) FILTER (
                           WHERE pass_length IS NOT NULL
                             AND pass_length > 30.0
                             AND is_complete
                       )::double precision AS long_passes_completed,
                       count(*) FILTER (
                           WHERE is_under_pressure
                       )::double precision AS passes_under_pressure,
                       count(*) FILTER (
                           WHERE is_under_pressure AND is_complete
                       )::double precision AS passes_under_pressure_completed
                FROM passes
                GROUP BY entity_id, match_id
            )
            INSERT INTO {entity}_match_metric (
                {entity}_id, match_id, name, total
            )
            SELECT a.entity_id, a.match_id, v.name, v.total
            FROM agg a
            CROSS JOIN LATERAL (VALUES
                ('Short passes', a.short_passes),
                ('Short passes completed', a.short_passes_completed),
                ('Medium passes', a.medium_passes),
                ('Medium passes completed', a.medium_passes_completed),
                ('Long passes', a.long_passes),
                ('Long passes completed', a.long_passes_completed),
                ('Passes under pressure', a.passes_under_pressure),
                ('Passes under pressure completed', a.passes_under_pressure_completed)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


def _possession_buildup(session: Session, entity: Entity, match_id: uuid.UUID) -> None:
    if entity != "team":
        return
    session.execute(
        text(
            f"""
            WITH play_events AS (
                SELECT e.period,
                       e.possession,
                       e.possession_team_id,
                       e.team_id,
                       e.type_name,
                       e.index,
                       e.location_x,
                       e.end_location_x,
                       e.minute * 60.0 + e.second AS start_s,
                       e.minute * 60.0 + e.second + coalesce(e.duration, 0.0) AS end_s
                FROM event e
                WHERE e.match_id = :match_id
                  AND e.period <> 5
                  AND e.possession IS NOT NULL
                  AND e.possession_team_id IS NOT NULL
                  AND e.type_name NOT IN {_NON_PLAY_EVENTS}
            ),
            own_located AS (
                SELECT period,
                       possession,
                       possession_team_id,
                       first_value(location_x) OVER (
                           PARTITION BY period, possession, possession_team_id
                           ORDER BY index
                       ) AS first_x,
                       first_value(coalesce(end_location_x, location_x)) OVER (
                           PARTITION BY period, possession, possession_team_id
                           ORDER BY index DESC
                       ) AS last_x
                FROM play_events
                WHERE team_id = possession_team_id
                  AND location_x IS NOT NULL
            ),
            spell_coords AS (
                SELECT DISTINCT period, possession, possession_team_id, first_x, last_x
                FROM own_located
            ),
            spells AS (
                SELECT pe.period,
                       pe.possession,
                       pe.possession_team_id,
                       greatest(max(pe.end_s) - min(pe.start_s), 0.0) AS spell_seconds,
                       count(*) FILTER (
                           WHERE pe.type_name = 'Pass'
                             AND pe.team_id = pe.possession_team_id
                       )::double precision AS passes,
                       sc.first_x,
                       sc.last_x
                FROM play_events pe
                LEFT JOIN spell_coords sc
                  ON sc.period = pe.period
                 AND sc.possession = pe.possession
                 AND sc.possession_team_id = pe.possession_team_id
                GROUP BY pe.period, pe.possession, pe.possession_team_id,
                         sc.first_x, sc.last_x
                HAVING count(*) FILTER (WHERE pe.team_id = pe.possession_team_id) > 0
            ),
            team_agg AS (
                SELECT s.team_id,
                       s.match_id,
                       coalesce(sum(sp.spell_seconds), 0.0) AS poss_seconds,
                       count(sp.possession)::double precision AS possessions,
                       coalesce(sum(sp.passes), 0.0) AS poss_passes,
                       coalesce(
                           sum(greatest(sp.last_x - sp.first_x, 0.0)) FILTER (
                               WHERE sp.first_x IS NOT NULL AND sp.last_x IS NOT NULL
                           ),
                           0.0
                       ) AS direct_yards,
                       coalesce(
                           sum(sp.spell_seconds) FILTER (
                               WHERE sp.first_x IS NOT NULL AND sp.last_x IS NOT NULL
                           ),
                           0.0
                       ) AS direct_seconds
                FROM team_match_stats s
                LEFT JOIN spells sp
                  ON sp.possession_team_id = s.team_id
                WHERE s.match_id = :match_id
                GROUP BY s.team_id, s.match_id
            ),
            with_match_total AS (
                SELECT team_id,
                       match_id,
                       poss_seconds,
                       sum(poss_seconds) OVER () AS match_poss_seconds,
                       possessions,
                       poss_passes,
                       direct_yards,
                       direct_seconds
                FROM team_agg
            )
            INSERT INTO team_match_metric (
                team_id, match_id, name, total
            )
            SELECT t.team_id, t.match_id, v.name, v.total
            FROM with_match_total t
            CROSS JOIN LATERAL (VALUES
                ('_possession_seconds', t.poss_seconds),
                ('_match_possession_seconds', t.match_poss_seconds),
                ('_possessions', t.possessions),
                ('_possession_passes', t.poss_passes),
                ('_direct_forward_yards', t.direct_yards),
                ('_direct_seconds', t.direct_seconds)
            ) AS v(name, total)
            WHERE v.total > 0
            """
        ),
        {"match_id": match_id},
    )


CALCULATORS = (_passing_profile, _possession_buildup)
