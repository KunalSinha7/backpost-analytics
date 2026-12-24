"""The combined-manager cleanup in cutover step 4's migration (#130)."""

import importlib.util
from pathlib import Path

from sqlalchemy import text
from sqlmodel import Session, col, select

import app
from app.core.models.manager import Manager
from tests.utils.soccer import _source_id, create_competition, create_match

_MIGRATION = (
    Path(app.__file__).parent / "alembic/versions/20261224_120000_drop_raw_columns.py"
)


def _delete_combined_managers_sql() -> str:
    spec = importlib.util.spec_from_file_location("drop_raw_columns", _MIGRATION)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return str(module.DELETE_COMBINED_MANAGERS)


def test_deletes_only_unreferenced_combined_managers(db: Session) -> None:
    source_id = _source_id(db)
    referenced, orphan, single = (
        Manager(source_id=source_id, external_id=external_id, name=name)
        for external_id, name in (
            ("990001, 990002", "Kept A, Kept B"),
            ("990003, 990004", "Gone A, Gone B"),
            ("990005", "Kept C"),
        )
    )
    db.add_all([referenced, orphan, single])
    db.commit()
    comp = create_competition(db, statsbomb_id=8990, season_id=8990)
    match = create_match(db, comp.id, statsbomb_id=99001)
    match.away_manager_id = referenced.id
    db.add(match)
    db.commit()

    db.execute(text(_delete_combined_managers_sql()))
    db.commit()

    left = db.exec(
        select(Manager.external_id).where(
            col(Manager.external_id).in_(["990001, 990002", "990003, 990004", "990005"])
        )
    ).all()
    assert sorted(left) == ["990001, 990002", "990005"]
