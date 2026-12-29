from sqlmodel import Session, col, select

from app.core.models.stat_definition import StatDefinition
from app.core.models.stat_group import StatGroup, StatGroupMember

Layout = dict[str, list[tuple[str, int, int]]]


class StatCatalogRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def definitions(self, *, active_only: bool = True) -> list[StatDefinition]:
        stmt = select(StatDefinition)
        if active_only:
            stmt = stmt.where(col(StatDefinition.is_active).is_(True))
        stmt = stmt.order_by(col(StatDefinition.sort_order), col(StatDefinition.key))
        return list(self.session.exec(stmt).all())

    def layout(self) -> Layout:
        rows = self.session.exec(
            select(StatGroupMember, StatGroup).join(
                StatGroup, col(StatGroup.id) == col(StatGroupMember.group_id)
            )
        ).all()
        result: Layout = {}
        for member, group in rows:
            result.setdefault(member.stat_key, []).append(
                (group.name, group.position, member.position)
            )
        return result
