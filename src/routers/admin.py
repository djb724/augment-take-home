from typing import Annotated

from fastapi import APIRouter, Query, status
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
from seed import (
    BROKER_PURCHASES,
    USER_COUNT,
    USER_PURCHASES,
    VEHICLE_COUNT,
    reseed,
    seed_transactions,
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


class SeedResult(BaseModel):
    users: int
    vehicles: int
    broker_purchases: int
    user_purchases: int


@admin_router.post("/seed", response_model=SeedResult, status_code=status.HTTP_201_CREATED)
def seed_database(session: SessionDep):
    """
    Wipe every table, load fresh users and vehicles, then generate random trading
    history on them. Destroys all existing data.
    """
    reseed(session)
    seed_transactions()
    return SeedResult(
        users=USER_COUNT,
        vehicles=VEHICLE_COUNT,
        broker_purchases=BROKER_PURCHASES,
        user_purchases=USER_PURCHASES,
    )
