import uuid
from typing import Any, cast

from sqlalchemy import Select, and_, union
from sqlalchemy import select as sa_select
from sqlalchemy.orm import aliased
from sqlmodel import Session, col, func, or_, select

from app.api.repositories.ordering import sort_clauses
from app.api.sorting import MatchSort, SortOrder
from app.core.models.competition import Competition, CompetitionSeason, Season
from app.core.models.match import SoccerMatch
from app.core.models.team import Team


class MatchRepository:
    """Reads matches with their team names resolved through the FKs.

    Names come from joined `team` aliases as labelled columns rather than
    relationship traversal, so listing matches stays a single query.
    """

    def __init__(self, session: Session) -> None:
        self.session = session

    def _events_exist_clause(self) -> Any:
        from app.core.models.event import Event

        return select(Event.id).where(col(Event.match_id) == SoccerMatch.id).exists()

    def list_all(
        self,
        skip: int = 0,
        limit: int = 100,
        competition_season_id: uuid.UUID | None = None,
        has_events: bool = False,
        team_name: str | None = None,
        team_id: uuid.UUID | None = None,
        sort: MatchSort | None = None,
        order: SortOrder | None = None,
    ) -> tuple[list[tuple[SoccerMatch, str, str]], int, set[uuid.UUID]]:
        # Cast to Any because `aliased()` returns a runtime proxy whose
        # attributes are Column objects, while type checkers see the model's
        # declared types.
        home = cast(Any, aliased(Team))
        away = cast(Any, aliased(Team))

        stmt = (
            select(
                SoccerMatch, home.name.label("home_team"), away.name.label("away_team")
            )
            .join(home, col(SoccerMatch.home_team_id) == home.id)
            .join(away, col(SoccerMatch.away_team_id) == away.id)
        )
        count_stmt = (
            select(func.count())
            .select_from(SoccerMatch)
            .join(home, col(SoccerMatch.home_team_id) == home.id)
            .join(away, col(SoccerMatch.away_team_id) == away.id)
        )

        def both(clause: Any) -> None:
            nonlocal stmt, count_stmt
            stmt = stmt.where(clause)
            count_stmt = count_stmt.where(clause)

        if competition_season_id is not None:
            both(SoccerMatch.competition_season_id == competition_season_id)
        if team_id is not None:
            both(
                or_(
                    SoccerMatch.home_team_id == team_id,
                    SoccerMatch.away_team_id == team_id,
                )
            )
        if team_name is not None:
            words = team_name.strip().split()
            if words:
                # Every word must appear, in either team's name.
                both(
                    or_(
                        and_(*[home.name.ilike(f"%{w}%") for w in words]),
                        and_(*[away.name.ilike(f"%{w}%") for w in words]),
                    )
                )
        if has_events:
            both(self._events_exist_clause())

        count = self.session.exec(count_stmt).one()
        order_by = sort_clauses(
            {
                "match_week": col(SoccerMatch.match_week),
                "match_date": col(SoccerMatch.match_date),
                "competition_stage_name": col(SoccerMatch.competition_stage_name),
                "fixture": home.name,
                "stadium": col(SoccerMatch.stadium),
            },
            sort,
            order,
            default=[col(SoccerMatch.match_date).desc()],
            tiebreaker=col(SoccerMatch.id),
        )
        rows = self.session.exec(
            stmt.order_by(*order_by).offset(skip).limit(limit)
        ).all()

        match_ids = [row[0].id for row in rows]
        if match_ids:
            from app.core.models.event import Event

            has_events_ids: set[uuid.UUID] = set(
                self.session.exec(
                    select(Event.match_id)
                    .where(col(Event.match_id).in_(match_ids))
                    .distinct()
                ).all()
            )
        else:
            has_events_ids = set()

        return [(m, h, a) for m, h, a in rows], count, has_events_ids

    def get(
        self, match_id: uuid.UUID
    ) -> tuple[SoccerMatch, str, str, str, str, bool] | None:
        """One match with its team, competition and season names, and whether
        it has events."""
        home = cast(Any, aliased(Team))
        away = cast(Any, aliased(Team))
        # sqlalchemy's select: sqlmodel's is typed for at most four columns.
        row = self.session.execute(
            sa_select(
                SoccerMatch,
                home.name,
                away.name,
                col(Competition.name),
                col(Season.name),
                self._events_exist_clause(),
            )
            .join(home, col(SoccerMatch.home_team_id) == home.id)
            .join(away, col(SoccerMatch.away_team_id) == away.id)
            .join(
                CompetitionSeason,
                col(SoccerMatch.competition_season_id) == CompetitionSeason.id,
            )
            .join(Competition, col(CompetitionSeason.competition_id) == Competition.id)
            .join(Season, col(CompetitionSeason.season_id) == Season.id)
            .where(col(SoccerMatch.id) == match_id)
        ).first()
        if row is None:
            return None
        match, home_team, away_team, competition_name, season_name, has_events = row
        return match, home_team, away_team, competition_name, season_name, has_events

    def list_distinct_teams(
        self,
        competition_season_id: uuid.UUID | None = None,
        has_events: bool = False,
    ) -> list[str]:
        """Distinct team names for the filter dropdown.

        Sourced from `team.name` so the names offered are exactly the ones the
        event filter can resolve.
        """

        def _team_select(fk: Any, alias: Any) -> Select[Any]:
            stmt: Select[Any] = (
                select(alias.name.label("team"))
                .select_from(SoccerMatch)
                .join(alias, fk == alias.id)
            )
            if competition_season_id is not None:
                stmt = stmt.where(
                    col(SoccerMatch.competition_season_id) == competition_season_id
                )
            if has_events:
                stmt = stmt.where(self._events_exist_clause())
            return stmt

        home = cast(Any, aliased(Team))
        away = cast(Any, aliased(Team))
        combined = union(
            _team_select(col(SoccerMatch.home_team_id), home),
            _team_select(col(SoccerMatch.away_team_id), away),
        ).subquery()
        rows = self.session.exec(
            select(combined.c.team).order_by(combined.c.team)
        ).all()
        return list(rows)
