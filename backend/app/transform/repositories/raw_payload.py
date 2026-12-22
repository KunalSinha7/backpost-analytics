import uuid

from sqlmodel import Session, col, select

from app.core.models.raw_payload import RawKind, RawPayload

# The raw rows that make up one match, all keyed by its external id.
MATCH_KINDS = (RawKind.MATCHES, RawKind.EVENTS, RawKind.LINEUPS, RawKind.FRAMES)


class RawPayloadRepository:
    """Reads the latest raw rows. Ingestion writes them."""

    def __init__(self, session: Session, source_id: uuid.UUID) -> None:
        self.session = session
        self.source_id = source_id

    def for_match(self, external_id: str) -> dict[RawKind, RawPayload]:
        rows = self.session.exec(
            select(RawPayload).where(
                RawPayload.source_id == self.source_id,
                RawPayload.external_id == external_id,
                col(RawPayload.kind).in_(MATCH_KINDS),
            )
        ).all()
        return {RawKind(row.kind): row for row in rows}

    def get(self, kind: RawKind, external_id: str) -> RawPayload | None:
        return self.session.exec(
            select(RawPayload).where(
                RawPayload.source_id == self.source_id,
                RawPayload.kind == kind,
                RawPayload.external_id == external_id,
            )
        ).first()

    def external_ids(self, kind: RawKind) -> list[str]:
        return list(
            self.session.exec(
                select(RawPayload.external_id)
                .where(RawPayload.source_id == self.source_id, RawPayload.kind == kind)
                .order_by(col(RawPayload.external_id))
            ).all()
        )
