from sqlmodel import Session, col, select

from app.core.models.stat_group import StatGroup, StatGroupMember


class StatGroupRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def layout(self) -> dict[str, list[tuple[str, int, int]]]:
        """Stat name → its (section name, section position, position in it),
        one per section it's in."""
        rows = self.session.exec(
            select(StatGroupMember, StatGroup).join(
                StatGroup, col(StatGroup.id) == col(StatGroupMember.group_id)
            )
        ).all()
        layout: dict[str, list[tuple[str, int, int]]] = {}
        for member, group in rows:
            layout.setdefault(member.stat_name, []).append(
                (group.name, group.position, member.position)
            )
        return layout
