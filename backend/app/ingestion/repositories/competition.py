from sqlalchemy import select as sa_select
from sqlmodel import Session, col, select

from app.core.models.competition import Competition, CompetitionSeason, Season
from app.ingestion.exceptions.competition import CompetitionNotFoundError


class CompetitionRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_existing_keys(self) -> set[tuple[int, int]]:
        """Source-side (competition, season) ids of every edition already stored.

        The pair used to be duplicated onto `competition_season` as two
        integer columns; it now comes from the rows that own it, so there is
        one place a StatsBomb id can be wrong.
        """
        rows = self.session.execute(
            sa_select(col(Competition.external_id), col(Season.external_id))
            .select_from(CompetitionSeason)
            .join(Competition, col(CompetitionSeason.competition_id) == Competition.id)
            .join(Season, col(CompetitionSeason.season_id) == Season.id)
        ).all()
        return {(int(comp_ext), int(season_ext)) for comp_ext, season_ext in rows}

    def get_by_statsbomb_key(
        self, statsbomb_id: int, season_id: int
    ) -> CompetitionSeason:
        """Look up an edition by the source's own ids.

        `external_id` is a string on both sides, so the integers are cast
        rather than compared across types.
        """
        row = self.session.exec(
            select(CompetitionSeason)
            .join(Competition, col(CompetitionSeason.competition_id) == Competition.id)
            .join(Season, col(CompetitionSeason.season_id) == Season.id)
            .where(
                Competition.external_id == str(statsbomb_id),
                Season.external_id == str(season_id),
            )
        ).first()
        if row is None:
            raise CompetitionNotFoundError(statsbomb_id, season_id)
        return row

    def add(self, competition: CompetitionSeason) -> None:
        self.session.add(competition)
