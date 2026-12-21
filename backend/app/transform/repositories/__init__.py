from sqlalchemy import Table
from sqlmodel import SQLModel


def sql_table(model: type[SQLModel]) -> Table:
    """A model's Core table: bulk inserts and executemany updates on it skip
    the ORM's per-row bookkeeping."""
    return SQLModel.metadata.tables[str(model.__tablename__)]
