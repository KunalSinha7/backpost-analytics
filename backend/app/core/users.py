from sqlmodel import Session

from app.core.models import User, UserCreate
from app.core.security import get_password_hash


def create_user(*, session: Session, user_create: UserCreate) -> User:
    """Hash the password and persist the user. Shared by init_db (first
    superuser) and the API, so there is one hashing path."""
    db_obj = User.model_validate(
        user_create, update={"hashed_password": get_password_hash(user_create.password)}
    )
    session.add(db_obj)
    session.commit()
    session.refresh(db_obj)
    return db_obj
