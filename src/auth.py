import secrets
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from sqlmodel import Session, select

from models import User, engine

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


CurrentUser = Annotated[User, Depends(get_current_user)]
