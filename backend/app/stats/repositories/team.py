"""Team stats writes: per-match rows from the clean layer, and their sums per
competition season and per career. Each method rewrites only the rows of the
key it's given."""

import uuid

from sqlalchemy import text
from sqlmodel import Session

from app.stats.repositories import key_stats
from app.stats.repositories.qualifiers import BREAKDOWN

Key = tuple[uuid.UUID, uuid.UUID]

# Two rows per match, one from each side. Goals are the match score, which
# excludes penalty shootout goals: a shootout-decided match is a draw. A match
# whose source gives the same team on both sides gets one row, not a failed job.
# xG is summed by the shooting team (event.team_id), shots by players outside
# the lineups included, without penalty shootout kicks (period 5). Like the
# counts, only the match's two teams are summed; with one team on both sides,
# its xG for and against are equal. A clean sheet is a match the opponent
# scored no goals in, own goals included; a match without a score has none.
_MATCH_ROWS = """
WITH shots AS (
    SELECT team_id, sum(shot_statsbomb_xg) AS xg,
           sum(shot_statsbomb_xg) FILTER (
               WHERE shot_outcome IN ('Goal', 'Saved', 'Saved to Post')
           ) AS xg_on_target
    FROM event
    WHERE match_id = :match_id AND period <> 5
    GROUP BY team_id
)
INSERT INTO team_match_stats (
    team_id, match_id, competition_season_id, opponent_id, is_home,
    goals_for, goals_against, result, xg_for, xg_against, clean_sheet,
    xg_against_on_target
)
SELECT side.team_id, m.id, m.competition_season_id, side.opponent_id,
       side.is_home, side.goals_for, side.goals_against,
       CASE WHEN side.goals_for > side.goals_against THEN 'W'
            WHEN side.goals_for < side.goals_against THEN 'L'
            WHEN side.goals_for = side.goals_against THEN 'D' END,
       coalesce(f.xg, 0), coalesce(a.xg, 0), coalesce(side.goals_against = 0, false),
       coalesce(a.xg_on_target, 0)
FROM soccer_match m
CROSS JOIN LATERAL (VALUES
    (m.home_team_id, m.away_team_id, true, m.home_score, m.away_score),
    (m.away_team_id, m.home_team_id, false, m.away_score, m.home_score)
) AS side(team_id, opponent_id, is_home, goals_for, goals_against)
LEFT JOIN shots f ON f.team_id = side.team_id
LEFT JOIN shots a ON a.team_id = side.opponent_id
WHERE m.id = :match_id
ON CONFLICT DO NOTHING
"""

# Events of the match's two teams: the ones with a match row. Counted by the
# acting team (event.team_id), without penalty shootout events (period 5).
# One row per type, and per type and qualifier value.
_MATCH_COUNTS = f"""
INSERT INTO team_match_event_count (
    team_id, match_id, type_name, qualifier, value, count
)
SELECT e.team_id, e.match_id, e.type_name, q.qualifier, q.value, count(*)
FROM event e
JOIN team_match_stats s ON s.team_id = e.team_id AND s.match_id = e.match_id
{BREAKDOWN}
WHERE e.match_id = :match_id AND e.period <> 5 AND q.value IS NOT NULL
GROUP BY e.team_id, e.match_id, e.type_name, q.qualifier, q.value
"""

_TOTALS = """
count(*),
count(*) FILTER (WHERE result = 'W'),
count(*) FILTER (WHERE result = 'D'),
count(*) FILTER (WHERE result = 'L'),
coalesce(sum(goals_for), 0),
coalesce(sum(goals_against), 0),
sum(xg_for),
sum(xg_against),
count(*) FILTER (WHERE clean_sheet),
sum(xg_against_on_target)
"""

_COLUMNS = (
    "matches_played, wins, draws, losses, goals_for, goals_against, xg_for,"
    " xg_against, clean_sheets, xg_against_on_target"
)

_SEASON_ROW = f"""
INSERT INTO team_competition_season_stats (
    team_id, competition_season_id, {_COLUMNS}
)
SELECT team_id, competition_season_id, {_TOTALS}
FROM team_match_stats
WHERE team_id = :entity_id AND competition_season_id = :competition_season_id
GROUP BY team_id, competition_season_id
"""

_SEASON_COUNTS = """
INSERT INTO team_competition_season_event_count (
    team_id, competition_season_id, type_name, qualifier, value, count
)
SELECT s.team_id, s.competition_season_id, c.type_name, c.qualifier, c.value,
       sum(c.count)
FROM team_match_stats s
JOIN team_match_event_count c ON c.team_id = s.team_id AND c.match_id = s.match_id
WHERE s.team_id = :entity_id AND s.competition_season_id = :competition_season_id
GROUP BY s.team_id, s.competition_season_id, c.type_name, c.qualifier, c.value
"""

_CAREER_ROW = f"""
INSERT INTO team_career_stats (team_id, {_COLUMNS})
SELECT team_id, sum(matches_played), sum(wins), sum(draws), sum(losses),
       sum(goals_for), sum(goals_against), sum(xg_for), sum(xg_against),
       sum(clean_sheets), sum(xg_against_on_target)
FROM team_competition_season_stats
WHERE team_id = :entity_id
GROUP BY team_id
"""

_CAREER_COUNTS = """
INSERT INTO team_career_event_count (team_id, type_name, qualifier, value, count)
SELECT team_id, type_name, qualifier, value, sum(count)
FROM team_competition_season_event_count
WHERE team_id = :entity_id
GROUP BY team_id, type_name, qualifier, value
"""


class TeamStatsRepository:
    """The team tables of the calculated layer (core.models.team_stats)."""

    entity = "team"

    def __init__(self, session: Session) -> None:
        self.session = session

    def stored_keys(self, match_id: uuid.UUID) -> set[Key]:
        """(team, competition season) of the match's current stats rows."""
        return self._keys(
            "SELECT team_id, competition_season_id FROM team_match_stats"
            " WHERE match_id = :match_id",
            match_id,
        )

    def clean_keys(self, match_id: uuid.UUID) -> set[Key]:
        """(team, competition season) of the clean match's two sides."""
        return self._keys(
            "SELECT t.team_id, m.competition_season_id FROM soccer_match m"
            " CROSS JOIN LATERAL (VALUES (m.home_team_id), (m.away_team_id))"
            " AS t(team_id) WHERE m.id = :match_id",
            match_id,
        )

    def replace_match(self, match_id: uuid.UUID) -> None:
        """Rebuild the match's two rows from the clean match and its events.
        A team no longer in the match loses its row (counts cascade)."""
        params = {"match_id": match_id}
        self.session.execute(
            text("DELETE FROM team_match_stats WHERE match_id = :match_id"), params
        )
        self.session.execute(text(_MATCH_ROWS), params)
        self.session.execute(text(_MATCH_COUNTS), params)
        key_stats.write_match(self.session, "team", match_id)

    def rollup(self, entity_id: uuid.UUID, competition_season_id: uuid.UUID) -> None:
        """Re-sum the team's season row from its match rows. No match rows
        left: no season row."""
        params = {
            "entity_id": entity_id,
            "competition_season_id": competition_season_id,
        }
        self.session.execute(
            text(
                "DELETE FROM team_competition_season_stats WHERE team_id ="
                " :entity_id AND competition_season_id = :competition_season_id"
            ),
            params,
        )
        self.session.execute(text(_SEASON_ROW), params)
        self.session.execute(text(_SEASON_COUNTS), params)
        self.session.execute(text(key_stats.season_sql("team")), params)

    def rollup_career(self, entity_id: uuid.UUID) -> None:
        """Re-sum the team's career row from its season rows. No season rows
        left: no career row."""
        params = {"entity_id": entity_id}
        self.session.execute(
            text("DELETE FROM team_career_stats WHERE team_id = :entity_id"), params
        )
        self.session.execute(text(_CAREER_ROW), params)
        self.session.execute(text(_CAREER_COUNTS), params)
        self.session.execute(text(key_stats.career_sql("team")), params)

    def season_keys(self) -> set[Key]:
        """(team, competition season) of every season row."""
        rows = self.session.execute(
            text(
                "SELECT team_id, competition_season_id FROM team_competition_season_stats"
            )
        ).tuples()
        return set(rows)

    def career_keys(self) -> set[uuid.UUID]:
        """The team of every career row."""
        return set(
            self.session.execute(
                text("SELECT team_id FROM team_career_stats")
            ).scalars()
        )

    def _keys(self, sql: str, match_id: uuid.UUID) -> set[Key]:
        rows = self.session.execute(text(sql), {"match_id": match_id}).tuples()
        return {(entity_id, season_id) for entity_id, season_id in rows}
