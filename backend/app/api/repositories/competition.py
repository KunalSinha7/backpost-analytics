from datetime import datetime
from typing import Any, NamedTuple

from sqlalchemy import and_, distinct, func
from sqlalchemy import select as sa_select
from sqlalchemy.orm import aliased
from sqlmodel import Session, col, select

from app.core.db import STATSBOMB_SOURCE_KEY
from app.core.models.competition import Competition, CompetitionSeason, Season
from app.core.models.data_source import DataSource
from app.core.models.raw_payload import RawKind, RawPayload


class CatalogIngestSummary(NamedTuple):
    match_count: int
    ingested_match_count: int
    last_ingested_at: datetime | None


class CompetitionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_catalog(self) -> list[Any]:
        """StatsBomb's competitions list as synced by `sync_catalog`, one
        payload per competition season."""
        return list(
            self.session.exec(
                select(RawPayload.payload)
                .join(DataSource, col(RawPayload.source_id) == DataSource.id)
                .where(
                    DataSource.key == STATSBOMB_SOURCE_KEY,
                    RawPayload.kind == RawKind.COMPETITIONS,
                )
            ).all()
        )

    def catalog_ingest_summary(self) -> dict[tuple[int, int], CatalogIngestSummary]:
        """Per-(competition_id, season_id) match coverage and latest raw fetch
        timestamp across events, lineups, and frames payloads."""
        matches = aliased(RawPayload)
        details = aliased(RawPayload)
        competition_id_text = matches.payload["competition"]["competition_id"].astext
        season_id_text = matches.payload["season"]["season_id"].astext

        stmt = (
            sa_select(
                competition_id_text.label("competition_id"),
                season_id_text.label("season_id"),
                func.count(distinct(col(matches.external_id))).label("match_count"),
                func.count(distinct(col(details.external_id)))
                .filter(col(details.kind) == RawKind.EVENTS)
                .label("ingested_match_count"),
                func.max(col(details.fetched_at)).label("last_ingested_at"),
            )
            .join(DataSource, col(matches.source_id) == col(DataSource.id))
            .outerjoin(
                details,
                and_(
                    col(details.source_id) == col(matches.source_id),
                    col(details.external_id) == col(matches.external_id),
                    col(details.kind).in_(
                        (RawKind.EVENTS, RawKind.LINEUPS, RawKind.FRAMES)
                    ),
                ),
            )
            .where(
                col(DataSource.key) == STATSBOMB_SOURCE_KEY,
                col(matches.kind) == RawKind.MATCHES,
                competition_id_text.is_not(None),
                season_id_text.is_not(None),
            )
            .group_by(competition_id_text, season_id_text)
        )

        summaries: dict[tuple[int, int], CatalogIngestSummary] = {}
        for row in self.session.execute(stmt).all():
            try:
                key = (int(row.competition_id), int(row.season_id))
            except (TypeError, ValueError):
                continue
            summaries[key] = CatalogIngestSummary(
                match_count=int(row.match_count or 0),
                ingested_match_count=int(row.ingested_match_count or 0),
                last_ingested_at=row.last_ingested_at,
            )
        return summaries

    def list_all(
        self,
        skip: int = 0,
        limit: int = 100,
        has_matches: bool = False,
        has_events: bool = False,
    ) -> tuple[list[tuple[CompetitionSeason, Competition, Season, int, int]], int]:
        from app.core.models.event import Event
        from app.core.models.match import SoccerMatch

        def _events_exist_clause() -> Any:
            # A competition "has events" if at least one of its matches has
            # at least one event — has_matches alone isn't enough, since the
            # full competition/match catalog is ingested up front while
            # events are ingested per competition/season separately.
            # Flattened into one EXISTS(JOIN) rather than nested EXISTS(EXISTS):
            # SoccerMatch would otherwise be both the middle query's FROM and
            # the inner query's correlation target, which SQLAlchemy can't
            # auto-correlate unambiguously.
            return (
                select(col(SoccerMatch.id))
                .join(Event, col(Event.match_id) == col(SoccerMatch.id))
                .where(
                    col(SoccerMatch.competition_season_id) == col(CompetitionSeason.id)
                )
                .exists()
            )

        # One row per match that has at least one event. Joining against this
        # (rather than Event directly) keeps the join fan-out at one row per
        # match, so the match_count aggregate below stays truthful.
        matches_with_events = (
            select(col(Event.match_id).label("match_id")).distinct().subquery()
        )

        count_stmt = select(func.count()).select_from(CompetitionSeason)
        if has_matches:
            match_exists = (
                select(col(SoccerMatch.id))
                .where(
                    col(SoccerMatch.competition_season_id) == col(CompetitionSeason.id)
                )
                .exists()
            )
            count_stmt = count_stmt.where(match_exists)
        if has_events:
            count_stmt = count_stmt.where(_events_exist_clause())
        count = self.session.exec(count_stmt).one()

        # sqlalchemy.select rather than sqlmodel.select: SQLModel only
        # generates typed overloads for up to four entities, and this selects
        # five (three ORM entities plus two aggregates).
        stmt = (
            sa_select(
                CompetitionSeason,
                Competition,
                Season,
                func.count(distinct(col(SoccerMatch.id))).label("match_count"),
                func.count(distinct(matches_with_events.c.match_id)).label(
                    "event_match_count"
                ),
            )
            .join(Competition, col(CompetitionSeason.competition_id) == Competition.id)
            .join(Season, col(CompetitionSeason.season_id) == Season.id)
            .outerjoin(
                SoccerMatch,
                col(SoccerMatch.competition_season_id) == col(CompetitionSeason.id),
            )
            .outerjoin(
                matches_with_events,
                matches_with_events.c.match_id == col(SoccerMatch.id),
            )
            .group_by(col(CompetitionSeason.id), col(Competition.id), col(Season.id))
            .order_by(col(Competition.name))
            .offset(skip)
            .limit(limit)
        )
        if has_matches:
            stmt = stmt.having(func.count(distinct(col(SoccerMatch.id))) > 0)
        if has_events:
            stmt = stmt.where(_events_exist_clause())

        rows = self.session.execute(stmt).all()
        # Hand back the session-attached ORM rows as-is. `model_validate` would
        # build a detached copy, dropping it out of the identity map and walking
        # `CompetitionSeason.matches` on the way — one extra query per row.
        return [
            (edition, competition, season, match_count, event_match_count)
            for edition, competition, season, match_count, event_match_count in rows
        ], count
