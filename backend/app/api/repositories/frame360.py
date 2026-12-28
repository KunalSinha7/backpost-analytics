import uuid

from sqlalchemy import and_
from sqlalchemy import select as sa_select
from sqlmodel import Session, col, func, select

from app.core.models.event import Event
from app.core.models.frame360 import (
    Frame360,
    ShotFreezeFrameEventPublic,
    ShotFreezePlayerPublic,
)
from app.core.models.lineup import Lineup
from app.core.models.player import Player
from app.core.models.shot_freeze_frame import ShotFreezeFrame


class Frame360Repository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def list_by_match(
        self,
        match_id: uuid.UUID,
        skip: int = 0,
        limit: int = 100,
        possession: int | None = None,
        event_ids: list[uuid.UUID] | None = None,
    ) -> tuple[list[Frame360], int]:
        join_events = possession is not None or bool(event_ids)
        count_stmt = (
            select(func.count())
            .select_from(Frame360)
            .where(col(Frame360.match_id) == match_id)
        )
        rows_stmt = select(Frame360).where(col(Frame360.match_id) == match_id)

        if join_events:
            join_cond = and_(
                col(Event.match_id) == col(Frame360.match_id),
                col(Event.statsbomb_id) == col(Frame360.event_statsbomb_id),
            )
            count_stmt = count_stmt.join(Event, join_cond)
            rows_stmt = rows_stmt.join(Event, join_cond)
            if possession is not None:
                count_stmt = count_stmt.where(col(Event.possession) == possession)
                rows_stmt = rows_stmt.where(col(Event.possession) == possession)
            if event_ids:
                count_stmt = count_stmt.where(col(Event.id).in_(event_ids))
                rows_stmt = rows_stmt.where(col(Event.id).in_(event_ids))
            rows_stmt = rows_stmt.order_by(
                col(Event.index).asc(), col(Frame360.id).asc()
            )
        else:
            rows_stmt = rows_stmt.order_by(
                col(Frame360.event_statsbomb_id).asc(), col(Frame360.id).asc()
            )

        count = self.session.exec(count_stmt).one()
        frames = self.session.exec(rows_stmt.offset(skip).limit(limit)).all()
        return list(frames), count

    def list_shot_freeze_frames(
        self,
        match_id: uuid.UUID,
        possession: int | None = None,
        event_ids: list[uuid.UUID] | None = None,
    ) -> list[ShotFreezeFrameEventPublic]:
        stmt = (
            sa_select(
                col(Event.id),
                col(Event.statsbomb_id),
                ShotFreezeFrame,
                col(Player.name),
                col(Lineup.jersey_number),
            )
            .select_from(ShotFreezeFrame)
            .join(Event, col(Event.id) == col(ShotFreezeFrame.event_id))
            .outerjoin(Player, col(Player.id) == col(ShotFreezeFrame.player_id))
            .outerjoin(
                Lineup,
                and_(
                    col(Lineup.match_id) == match_id,
                    col(Lineup.player_id) == col(ShotFreezeFrame.player_id),
                ),
            )
            .where(
                col(Event.match_id) == match_id,
                col(ShotFreezeFrame.location_x).is_not(None),
                col(ShotFreezeFrame.location_y).is_not(None),
            )
            .order_by(col(Event.index).asc(), col(ShotFreezeFrame.id).asc())
        )
        if possession is not None:
            stmt = stmt.where(col(Event.possession) == possession)
        if event_ids:
            stmt = stmt.where(col(Event.id).in_(event_ids))

        rows = self.session.execute(stmt).all()
        grouped: dict[uuid.UUID, ShotFreezeFrameEventPublic] = {}
        seen_frame_ids: set[uuid.UUID] = set()

        for row in rows:
            event_id, event_statsbomb_id, frame, player_name, jersey_number = row
            if frame.id in seen_frame_ids:
                continue
            seen_frame_ids.add(frame.id)
            if frame.location_x is None or frame.location_y is None:
                continue
            bucket = grouped.get(event_id)
            if bucket is None:
                bucket = ShotFreezeFrameEventPublic(
                    event_id=event_id,
                    event_statsbomb_id=event_statsbomb_id,
                    players=[],
                )
                grouped[event_id] = bucket
            bucket.players.append(
                ShotFreezePlayerPublic(
                    player_id=frame.player_id,
                    player_name=player_name,
                    jersey_number=jersey_number,
                    location_x=frame.location_x,
                    location_y=frame.location_y,
                    is_teammate=frame.is_teammate,
                    is_keeper=frame.is_keeper,
                )
            )

        return list(grouped.values())
