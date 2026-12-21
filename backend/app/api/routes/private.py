from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.api.deps import SessionDep
from app.api.exceptions.user import EmailAlreadyExistsError
from app.api.services.user import UserService
from app.core.models import UserCreate, UserPublic

router = APIRouter(tags=["private"], prefix="/private")


class PrivateUserCreate(BaseModel):
    email: str
    password: str
    full_name: str
    is_verified: bool = False


@router.post("/users/", response_model=UserPublic)
def create_user(user_in: PrivateUserCreate, session: SessionDep) -> Any:
    user_create = UserCreate(
        email=user_in.email,
        full_name=user_in.full_name,
        password=user_in.password,
    )
    try:
        return UserService(session).create_user(user_in=user_create)
    except EmailAlreadyExistsError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
