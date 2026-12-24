from sqlmodel import Session, col, select

from app.core.models.stat_group import StatGroup, StatGroupMember


class StatGroupRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def layout(self) -> dict[str, tuple[str, int, int]]:
        """Stat name → (section name, section position, position in it)."""
        rows = self.session.exec(
            select(StatGroupMember, StatGroup).join(
                StatGroup, col(StatGroup.id) == col(StatGroupMember.group_id)
            )
        ).all()
        return {
            member.stat_name: (group.name, group.position, member.position)
            for member, group in rows
        }
