import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from models import SessionDep, User, engine

security = HTTPBasic()


def get_current_user(
    credentials: Annotated[HTTPBasicCredentials, Depends(security)],
) -> User:
    """Basic auth: username is the user's email, password is compared to the stored plaintext."""
    with Session(engine) as session:
        user = session.exec(select(User).where(User.email == credentials.username)).first()

    if user is None or not secrets.compare_digest(
        credentials.password.encode(), user.password.encode()
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
            headers={"WWW-Authenticate": "Basic"},
        )
    return user


def create_user(session: SessionDep, name: str, email: str, password: str) -> User:
    """Create a user. Raises 409 if the email is already registered."""
    try:
        user = User(name=name, email=email, password=password)
        session.add(user)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered",
        )
    session.refresh(user)
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
