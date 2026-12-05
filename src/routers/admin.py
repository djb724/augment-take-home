from typing import Annotated

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlmodel import SQLModel, func, select

from models import (
    Ownership,
    SessionDep,
    SpecialPurposeVehicle,
    Transaction,
    User,
    UserRead,
)

admin_router = APIRouter(prefix="/admin", tags=["admin"])

Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=100)]


class Page[T](BaseModel):
    items: list[T]
    total: int


def paginate(session: SessionDep, model: type[SQLModel], offset: int, limit: int) -> dict:
    total = session.exec(select(func.count()).select_from(model)).one()
    items = session.exec(select(model).order_by(model.id).offset(offset).limit(limit)).all()
    return {"items": items, "total": total}


@admin_router.get("/users", response_model=Page[UserRead])
def list_users(session: SessionDep, offset: Offset = 0, limit: Limit = 50):
    return paginate(session, User, offset, limit)


@admin_router.get("/vehicles", response_model=Page[SpecialPurposeVehicle])
def list_vehicles(session: SessionDep, offset: Offset = 0, limit: Limit = 50):
    return paginate(session, SpecialPurposeVehicle, offset, limit)


@admin_router.get("/ownerships", response_model=Page[Ownership])
def list_ownerships(session: SessionDep, offset: Offset = 0, limit: Limit = 50):
    return paginate(session, Ownership, offset, limit)


@admin_router.get("/transactions", response_model=Page[Transaction])
def list_transactions(session: SessionDep, offset: Offset = 0, limit: Limit = 50):
    return paginate(session, Transaction, offset, limit)
