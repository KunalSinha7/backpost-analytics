from sqlmodel import Session, col, select

from app.core.models.match import SoccerMatch


class MatchRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def get_existing_statsbomb_ids(self) -> set[int]:
        return {m.statsbomb_id for m in self.session.exec(select(SoccerMatch)).all()}

    def list_for_competition(
        self, competition_statsbomb_id: int, season_id: int
    ) -> list[SoccerMatch]:
        """Matches of one competition season, addressed by the source's own ids."""
        from app.core.models.competition import Competition, CompetitionSeason, Season

        comp = self.session.exec(
            select(CompetitionSeason)
            .join(Competition, col(CompetitionSeason.competition_id) == Competition.id)
            .join(Season, col(CompetitionSeason.season_id) == Season.id)
            .where(
                Competition.external_id == str(competition_statsbomb_id),
                Season.external_id == str(season_id),
            )
        ).first()
        if comp is None:
            return []
        return list(
            self.session.exec(
                select(SoccerMatch).where(SoccerMatch.competition_season_id == comp.id)
            ).all()
        )

    def add(self, match: SoccerMatch) -> None:
        self.session.add(match)
