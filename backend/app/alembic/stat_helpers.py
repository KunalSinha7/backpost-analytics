import uuid
from collections.abc import Mapping, Sequence
from typing import Any

import sqlalchemy as sa


def _group_id(conn: sa.Connection, name: str) -> uuid.UUID | None:
    return conn.execute(
        sa.text("SELECT id FROM stat_group WHERE name = :name"),
        {"name": name},
    ).scalar_one_or_none()


def _compact_group_positions(conn: sa.Connection, group_id: uuid.UUID) -> None:
    conn.execute(
        sa.text(
            """
            UPDATE stat_group_member m
            SET position = ordered.new_pos
            FROM (
                SELECT stat_key, group_id,
                       row_number() OVER (ORDER BY position, stat_key) - 1 AS new_pos
                FROM stat_group_member
                WHERE group_id = :group_id
            ) ordered
            WHERE m.group_id = ordered.group_id
              AND m.stat_key = ordered.stat_key
              AND m.position != ordered.new_pos
            """
        ),
        {"group_id": group_id},
    )


def upsert_stat_definitions(
    conn: sa.Connection, definitions: Sequence[Mapping[str, Any]]
) -> None:
    if not definitions:
        return

    rows = [
        {
            "key": definition["key"],
            "display_name": definition["display_name"],
            "kind": definition["kind"],
            "scope": definition["scope"],
            "decimal": bool(definition.get("decimal", False)),
            "ratio": bool(definition.get("ratio", False)),
            "keeper_only": bool(definition.get("keeper_only", False)),
            "rated_of_key": definition.get("rated_of_key"),
            "is_hidden": bool(definition.get("is_hidden", False)),
            "is_active": bool(definition.get("is_active", True)),
            "sort_order": int(definition["sort_order"]),
        }
        for definition in definitions
    ]

    conn.execute(
        sa.text(
            """
            INSERT INTO stat_definition (
                key, display_name, kind, scope, decimal, ratio,
                keeper_only, rated_of_key, is_hidden, is_active, sort_order
            ) VALUES (
                :key, :display_name, :kind, :scope, :decimal, :ratio,
                :keeper_only, NULL, :is_hidden, :is_active, :sort_order
            )
            ON CONFLICT (key) DO UPDATE SET
                display_name = EXCLUDED.display_name,
                kind = EXCLUDED.kind,
                scope = EXCLUDED.scope,
                decimal = EXCLUDED.decimal,
                ratio = EXCLUDED.ratio,
                keeper_only = EXCLUDED.keeper_only,
                is_hidden = EXCLUDED.is_hidden,
                is_active = EXCLUDED.is_active,
                sort_order = EXCLUDED.sort_order
            """
        ),
        rows,
    )
    conn.execute(
        sa.text(
            "UPDATE stat_definition SET rated_of_key = :rated_of_key WHERE key = :key"
        ),
        [{"key": row["key"], "rated_of_key": row["rated_of_key"]} for row in rows],
    )


def remove_stat_definitions(conn: sa.Connection, keys: Sequence[str]) -> None:
    if not keys:
        return
    remove_stat_placements(conn, keys)
    key_list = list(keys)
    clear_stmt = sa.text(
        "UPDATE stat_definition SET rated_of_key = NULL WHERE key IN :keys"
    ).bindparams(sa.bindparam("keys", expanding=True))
    delete_stmt = sa.text("DELETE FROM stat_definition WHERE key IN :keys").bindparams(
        sa.bindparam("keys", expanding=True)
    )
    conn.execute(clear_stmt, {"keys": key_list})
    conn.execute(delete_stmt, {"keys": key_list})


def ensure_stat_group(
    conn: sa.Connection,
    name: str,
    *,
    before: str | None = None,
    after: str | None = None,
) -> uuid.UUID:
    if before is not None and after is not None:
        raise ValueError("Specify at most one of 'before' or 'after'.")

    existing = _group_id(conn, name)
    if existing is not None:
        return existing

    position: int | None = None
    if before is not None:
        before_pos = conn.execute(
            sa.text("SELECT position FROM stat_group WHERE name = :name"),
            {"name": before},
        ).scalar_one_or_none()
        if before_pos is not None:
            position = before_pos
            conn.execute(
                sa.text(
                    "UPDATE stat_group SET position = position + 1"
                    " WHERE position >= :position"
                ),
                {"position": position},
            )
    elif after is not None:
        after_pos = conn.execute(
            sa.text("SELECT position FROM stat_group WHERE name = :name"),
            {"name": after},
        ).scalar_one_or_none()
        if after_pos is not None:
            position = after_pos + 1
            conn.execute(
                sa.text(
                    "UPDATE stat_group SET position = position + 1"
                    " WHERE position >= :position"
                ),
                {"position": position},
            )

    if position is None:
        position = conn.execute(
            sa.text("SELECT coalesce(max(position) + 1, 0) FROM stat_group")
        ).scalar_one()

    group_id = uuid.uuid4()
    conn.execute(
        sa.text(
            "INSERT INTO stat_group (id, name, position) VALUES (:id, :name, :position)"
        ),
        {"id": group_id, "name": name, "position": position},
    )
    return group_id


def place_stats(
    conn: sa.Connection, placements: Sequence[tuple[str, str, str | None]]
) -> None:
    for stat_key, group_name, anchor_stat_key in placements:
        group_id = _group_id(conn, group_name)
        if group_id is None:
            continue
        exists = conn.execute(
            sa.text(
                "SELECT 1 FROM stat_group_member"
                " WHERE stat_key = :stat_key AND group_id = :group_id"
            ),
            {"stat_key": stat_key, "group_id": group_id},
        ).first()
        if exists is not None:
            continue

        anchor_pos = (
            conn.execute(
                sa.text(
                    "SELECT position FROM stat_group_member"
                    " WHERE stat_key = :anchor AND group_id = :group_id"
                ),
                {"anchor": anchor_stat_key, "group_id": group_id},
            ).scalar_one_or_none()
            if anchor_stat_key is not None
            else None
        )
        if anchor_pos is not None:
            position = anchor_pos + 1
            conn.execute(
                sa.text(
                    "UPDATE stat_group_member SET position = position + 1"
                    " WHERE group_id = :group_id AND position >= :position"
                ),
                {"group_id": group_id, "position": position},
            )
        else:
            position = conn.execute(
                sa.text(
                    "SELECT coalesce(max(position) + 1, 0) FROM stat_group_member"
                    " WHERE group_id = :group_id"
                ),
                {"group_id": group_id},
            ).scalar_one()

        conn.execute(
            sa.text(
                "INSERT INTO stat_group_member (stat_key, group_id, position)"
                " VALUES (:stat_key, :group_id, :position)"
            ),
            {"stat_key": stat_key, "group_id": group_id, "position": position},
        )


def remove_stat_placements(
    conn: sa.Connection, keys: Sequence[str], *, group_name: str | None = None
) -> None:
    if not keys:
        return
    key_list = list(keys)
    if group_name is not None:
        group_id = _group_id(conn, group_name)
        if group_id is None:
            return
        stmt = sa.text(
            "DELETE FROM stat_group_member"
            " WHERE group_id = :group_id AND stat_key IN :keys"
            " RETURNING group_id"
        ).bindparams(sa.bindparam("keys", expanding=True))
        affected_groups = {
            row[0] for row in conn.execute(stmt, {"group_id": group_id, "keys": key_list})
        }
    else:
        stmt = sa.text(
            "DELETE FROM stat_group_member WHERE stat_key IN :keys RETURNING group_id"
        ).bindparams(sa.bindparam("keys", expanding=True))
        affected_groups = {row[0] for row in conn.execute(stmt, {"keys": key_list})}

    for group_id in affected_groups:
        _compact_group_positions(conn, group_id)
