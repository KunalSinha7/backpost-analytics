import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import and_, not_, or_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import Session, col, select

from app.core.models import get_datetime_utc
from app.core.models.raw_payload import RawKind, RawPayload, RawStatus


def content_hash(payload: Any) -> str:
    """sha256 of the canonical JSON: sorted keys, no whitespace."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


class RawPayloadRepository:
    def __init__(self, session: Session, source_id: uuid.UUID) -> None:
        self.session = session
        self.source_id = source_id

    def source_versions(
        self, kind: RawKind, external_ids: list[str]
    ) -> dict[str, str | None]:
        """`source_version` of the stored rows, by external id. Ids without a
        stored row are absent."""
        rows = self.session.exec(
            select(RawPayload.external_id, RawPayload.source_version).where(
                RawPayload.source_id == self.source_id,
                RawPayload.kind == kind,
                col(RawPayload.external_id).in_(external_ids),
            )
        ).all()
        return dict(rows)

    def external_ids(self, kind: RawKind) -> list[str]:
        return list(
            self.session.exec(
                select(RawPayload.external_id).where(
                    RawPayload.source_id == self.source_id, RawPayload.kind == kind
                )
            ).all()
        )

    def upsert(
        self,
        kind: RawKind,
        external_id: str,
        payload: Any,
        *,
        source_version: str | None = None,
        status: RawStatus = RawStatus.FINAL,
    ) -> bool:
        """Store the payload unless an identical one is stored. Returns whether
        it was written. A `final` payload replaces a `provisional` one, never
        the other way round.

        `source_version` is the provider's version of the payload when it is
        only known from elsewhere (a match's `last_updated` for its events)."""
        new = insert(RawPayload).values(
            id=uuid.uuid4(),
            source_id=self.source_id,
            kind=kind,
            external_id=external_id,
            payload=payload,
            content_hash=content_hash(payload),
            source_version=source_version,
            fetched_at=get_datetime_utc(),
            status=status,
        )
        upsert = new.on_conflict_do_update(
            index_elements=["source_id", "kind", "external_id"],
            set_={
                "payload": new.excluded.payload,
                "content_hash": new.excluded.content_hash,
                "source_version": new.excluded.source_version,
                "fetched_at": new.excluded.fetched_at,
                "status": new.excluded.status,
            },
            # No row comes back when this is false, so nothing was written.
            where=and_(
                or_(
                    col(RawPayload.content_hash) != new.excluded.content_hash,
                    col(RawPayload.status) != new.excluded.status,
                    col(RawPayload.source_version).is_distinct_from(
                        new.excluded.source_version
                    ),
                ),
                not_(
                    and_(
                        col(RawPayload.status) == RawStatus.FINAL,
                        new.excluded.status == RawStatus.PROVISIONAL,
                    )
                ),
            ),
        ).returning(col(RawPayload.id))
        return self.session.execute(upsert).first() is not None
