from sqlalchemy import delete
from sqlmodel import Session, select

from app.core.config import settings
from app.core.db import init_db
from app.core.models import User
from app.core.security import verify_password


def test_init_db_creates_first_superuser_on_empty_user_table(db: Session) -> None:
    # Other modules log in with module-scoped fixtures, so they get the
    # recreated superuser (same email and password) on their own.
    db.execute(delete(User))
    db.commit()

    init_db(db)

    superuser = db.exec(
        select(User).where(User.email == settings.FIRST_SUPERUSER)
    ).one()
    assert superuser.is_superuser
    assert verify_password(
        settings.FIRST_SUPERUSER_PASSWORD, superuser.hashed_password
    )[0]
