"""Player stats writes: per-match rows from the clean layer, and their sums per
competition season and per career. Each method rewrites only the rows of the
key it's given."""

import uuid

from sqlalchemy import text
from sqlmodel import Session

from app.stats.repositories import key_stats
from app.stats.repositories.qualifiers import BREAKDOWN

Key = tuple[uuid.UUID, uuid.UUID]

# Minutes are the union of the stints, not the sum of their durations: the
# source sometimes restarts the clock mid-match, so stints can overlap, and
# summing them credits more minutes than the match lasted. A stint is also cut
# at the match's last event outside a penalty shootout (period 5), whose clock
# runs on past extra time. Each stint counts toward the minutes played ('all')
# and, at Goalkeeper, toward the minutes in goal ('goal'), each a union of its
# own.
#
# While in goal: the opponent's shots (xG faced, and of those on target) and
# the goals against the player's team, the opponent's and own goals. A clean
# sheet is at least 60 minutes in goal, conceding
# none of them, as in the Premier League's rule.
_MATCH_ROWS = """
WITH match_end AS (
    SELECT max(minute * 60 + second) AS end_s FROM event
    WHERE match_id = :match_id AND period <> 5
),
stints AS (
    SELECT l.id AS lineup_id, s.scope,
           greatest(lp.from_seconds, 0) AS a,
           least(lp.to_seconds, coalesce(me.end_s, lp.to_seconds)) AS b
    FROM lineup l
    JOIN lineup_position lp ON lp.lineup_id = l.id
    JOIN position pos ON pos.id = lp.position_id
    CROSS JOIN match_end me
    CROSS JOIN LATERAL (VALUES ('all'), ('goal')) AS s(scope)
    WHERE l.match_id = :match_id
      AND (s.scope = 'all' OR pos.name = 'Goalkeeper')
),
bounded AS (
    SELECT lineup_id, scope, a, greatest(b, a) AS b FROM stints
),
marked AS (
    SELECT *,
           CASE WHEN a > coalesce(
                    max(b) OVER (PARTITION BY lineup_id, scope ORDER BY a, b
                                 ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),
                    -1)
                THEN 1 ELSE 0 END AS is_new
    FROM bounded
),
grouped AS (
    SELECT *, sum(is_new) OVER (PARTITION BY lineup_id, scope ORDER BY a, b
                                ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS grp
    FROM marked
),
merged AS (
    SELECT lineup_id, scope, min(a) AS a, max(b) AS b
    FROM grouped GROUP BY lineup_id, scope, grp
),
played AS (
    SELECT lineup_id,
           sum(b - a) FILTER (WHERE scope = 'all') AS seconds,
           coalesce(sum(b - a) FILTER (WHERE scope = 'goal'), 0) AS in_goal
    FROM merged GROUP BY lineup_id
),
-- Events while each player was in goal, matched to their Goalkeeper stints
-- by period as well as clock: the clock restarts each period, so first-half
-- stoppage time shares minutes with the start of the second half. A stint's
-- end is exclusive, so a goal at the second of a keeper change counts for the
-- one coming on. DISTINCT: a source's overlapping stints count an event once.
faced AS (
    SELECT DISTINCT l.id AS lineup_id, l.team_id AS own_team_id, e.id,
           e.type_name, e.team_id, e.shot_outcome, e.shot_statsbomb_xg
    FROM lineup l
    JOIN lineup_position lp ON lp.lineup_id = l.id
    JOIN position pos ON pos.id = lp.position_id AND pos.name = 'Goalkeeper'
    JOIN event e ON e.match_id = l.match_id AND e.period <> 5
        AND (e.period, e.minute * 60 + e.second)
            >= (lp.from_period, lp.from_seconds)
        AND (e.period, e.minute * 60 + e.second) < (lp.to_period, lp.to_seconds)
    WHERE l.match_id = :match_id AND e.type_name IN ('Shot', 'Own Goal Against')
),
in_goal AS (
    SELECT lineup_id,
           sum(shot_statsbomb_xg) FILTER (
               WHERE type_name = 'Shot' AND team_id <> own_team_id
           ) AS xg_faced,
           sum(shot_statsbomb_xg) FILTER (
               WHERE type_name = 'Shot' AND team_id <> own_team_id
                 AND shot_outcome IN ('Goal', 'Saved', 'Saved to Post')
           ) AS xg_faced_on_target,
           count(*) FILTER (
               WHERE (type_name = 'Shot' AND shot_outcome = 'Goal'
                      AND team_id <> own_team_id)
                  OR (type_name = 'Own Goal Against' AND team_id = own_team_id)
           ) AS conceded
    FROM faced GROUP BY lineup_id
),
-- Only shots have an xG. Penalty shootout kicks (period 5) don't count.
shots AS (
    SELECT player_id, sum(shot_statsbomb_xg) AS xg FROM event
    WHERE match_id = :match_id AND period <> 5
    GROUP BY player_id
)
INSERT INTO player_match_stats (
    player_id, match_id, competition_season_id, team_id, started,
    jersey_number, appeared, minutes_played, xg,
    minutes_in_goal, goals_conceded, clean_sheet, xg_faced, xg_faced_on_target
)
SELECT l.player_id, l.match_id, m.competition_season_id, l.team_id, l.started,
       l.jersey_number, p.lineup_id IS NOT NULL, coalesce(p.seconds, 0) / 60.0,
       coalesce(x.xg, 0),
       coalesce(p.in_goal, 0) / 60.0, coalesce(g.conceded, 0),
       coalesce(p.in_goal, 0) >= 60 * 60 AND coalesce(g.conceded, 0) = 0,
       coalesce(g.xg_faced, 0), coalesce(g.xg_faced_on_target, 0)
FROM lineup l
JOIN soccer_match m ON m.id = l.match_id
LEFT JOIN played p ON p.lineup_id = l.id
LEFT JOIN in_goal g ON g.lineup_id = l.id
LEFT JOIN shots x ON x.player_id = l.player_id
WHERE l.match_id = :match_id
"""

# Only events of players in the lineup: they're the ones with a match row.
# Penalty shootout events (period 5) aren't counted, as they aren't in goals or
# minutes either. One row per type, and per type and qualifier value.
_MATCH_COUNTS = f"""
INSERT INTO player_match_event_count (
    player_id, match_id, type_name, qualifier, value, count
)
SELECT e.player_id, e.match_id, e.type_name, q.qualifier, q.value, count(*)
FROM event e
JOIN player_match_stats s ON s.player_id = e.player_id AND s.match_id = e.match_id
{BREAKDOWN}
WHERE e.match_id = :match_id AND e.period <> 5 AND q.value IS NOT NULL
GROUP BY e.player_id, e.match_id, e.type_name, q.qualifier, q.value
"""

_SEASON_ROW = """
INSERT INTO player_competition_season_stats (
    player_id, competition_season_id, appearances, minutes_played, xg,
    minutes_in_goal, goals_conceded, clean_sheets, xg_faced, xg_faced_on_target
)
SELECT player_id, competition_season_id, count(*) FILTER (WHERE appeared),
       sum(minutes_played), sum(xg), sum(minutes_in_goal), sum(goals_conceded),
       count(*) FILTER (WHERE clean_sheet), sum(xg_faced), sum(xg_faced_on_target)
FROM player_match_stats
WHERE player_id = :entity_id AND competition_season_id = :competition_season_id
GROUP BY player_id, competition_season_id
"""

_SEASON_COUNTS = """
INSERT INTO player_competition_season_event_count (
    player_id, competition_season_id, type_name, qualifier, value, count
)
SELECT s.player_id, s.competition_season_id, c.type_name, c.qualifier, c.value,
       sum(c.count)
FROM player_match_stats s
JOIN player_match_event_count c
  ON c.player_id = s.player_id AND c.match_id = s.match_id
WHERE s.player_id = :entity_id AND s.competition_season_id = :competition_season_id
GROUP BY s.player_id, s.competition_season_id, c.type_name, c.qualifier, c.value
"""

_CAREER_ROW = """
INSERT INTO player_career_stats (
    player_id, appearances, minutes_played, xg,
    minutes_in_goal, goals_conceded, clean_sheets, xg_faced, xg_faced_on_target
)
SELECT player_id, sum(appearances), sum(minutes_played), sum(xg),
       sum(minutes_in_goal), sum(goals_conceded), sum(clean_sheets), sum(xg_faced),
       sum(xg_faced_on_target)
FROM player_competition_season_stats
WHERE player_id = :entity_id
GROUP BY player_id
"""

_CAREER_COUNTS = """
INSERT INTO player_career_event_count (
    player_id, type_name, qualifier, value, count
)
SELECT player_id, type_name, qualifier, value, sum(count)
FROM player_competition_season_event_count
WHERE player_id = :entity_id
GROUP BY player_id, type_name, qualifier, value
"""


class PlayerStatsRepository:
    """The player tables of the calculated layer (core.models.player_stats)."""

    entity = "player"

    def __init__(self, session: Session) -> None:
        self.session = session

    def stored_keys(self, match_id: uuid.UUID) -> set[Key]:
        """(player, competition season) of the match's current stats rows."""
        return self._keys(
            "SELECT player_id, competition_season_id FROM player_match_stats"
            " WHERE match_id = :match_id",
            match_id,
        )

    def clean_keys(self, match_id: uuid.UUID) -> set[Key]:
        """(player, competition season) of the match's clean lineup."""
        return self._keys(
            "SELECT l.player_id, m.competition_season_id FROM lineup l"
            " JOIN soccer_match m ON m.id = l.match_id WHERE l.match_id = :match_id",
            match_id,
        )

    def replace_match(self, match_id: uuid.UUID) -> None:
        """Rebuild the match's rows from its clean lineup and events. Players
        no longer in it lose theirs (counts cascade)."""
        params = {"match_id": match_id}
        self.session.execute(
            text("DELETE FROM player_match_stats WHERE match_id = :match_id"), params
        )
        self.session.execute(text(_MATCH_ROWS), params)
        self.session.execute(text(_MATCH_COUNTS), params)
        key_stats.write_match(self.session, "player", match_id)

    def rollup(self, entity_id: uuid.UUID, competition_season_id: uuid.UUID) -> None:
        """Re-sum the player's season row from their match rows. No match
        rows left: no season row."""
        params = {
            "entity_id": entity_id,
            "competition_season_id": competition_season_id,
        }
        self.session.execute(
            text(
                "DELETE FROM player_competition_season_stats WHERE player_id ="
                " :entity_id AND competition_season_id = :competition_season_id"
            ),
            params,
        )
        self.session.execute(text(_SEASON_ROW), params)
        self.session.execute(text(_SEASON_COUNTS), params)
        self.session.execute(text(key_stats.season_sql("player")), params)

    def rollup_career(self, entity_id: uuid.UUID) -> None:
        """Re-sum the player's career row from their season rows. No season
        rows left: no career row."""
        params = {"entity_id": entity_id}
        self.session.execute(
            text("DELETE FROM player_career_stats WHERE player_id = :entity_id"),
            params,
        )
        self.session.execute(text(_CAREER_ROW), params)
        self.session.execute(text(_CAREER_COUNTS), params)
        self.session.execute(text(key_stats.career_sql("player")), params)

    def season_keys(self) -> set[Key]:
        """(player, competition season) of every season row."""
        rows = self.session.execute(
            text(
                "SELECT player_id, competition_season_id"
                " FROM player_competition_season_stats"
            )
        ).tuples()
        return set(rows)

    def career_keys(self) -> set[uuid.UUID]:
        """The player of every career row."""
        return set(
            self.session.execute(
                text("SELECT player_id FROM player_career_stats")
            ).scalars()
        )

    def _keys(self, sql: str, match_id: uuid.UUID) -> set[Key]:
        rows = self.session.execute(text(sql), {"match_id": match_id}).tuples()
        return {(entity_id, season_id) for entity_id, season_id in rows}
