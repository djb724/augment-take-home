from fastapi import APIRouter, status
from pydantic import BaseModel, EmailStr, Field

from auth import create_user
from models import SessionDep, UserRead

public_router = APIRouter(tags=["public"])


class SignUpRequest(BaseModel):
    name: str = Field(min_length=1)
    email: EmailStr
    password: str = Field(min_length=1)


@public_router.post(
    "/signup",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    responses={
        status.HTTP_409_CONFLICT: {"description": "Email is already registered"},
    },
)
def sign_up(body: SignUpRequest, session: SessionDep):
    return create_user(session, body.name, body.email, body.password)
