from fastapi import APIRouter, status
from pydantic import BaseModel
from sqlalchemy.orm import joinedload
from sqlmodel import SQLModel, func, select

from models import (
    Holding,
    HoldingRead,
    SessionDep,
    SpecialPurposeVehicle,
    Transaction,
    TransactionRead,
    User,
    UserRead,
)
from pagination import Limit, Offset, Page
from seed import (
    BROKER_PURCHASES,
    USER_COUNT,
    USER_PURCHASES,
    VEHICLE_COUNT,
    reseed,
    seed_transactions,
)

admin_router = APIRouter(prefix="/admin", tags=["admin"])

def paginate(
    session: SessionDep, model: type[SQLModel], offset: int, limit: int, *options
) -> dict:
    """`options` are loader options, e.g. joinedload() for relationships the response nests."""
    total = session.exec(select(func.count()).select_from(model)).one()
    items = session.exec(
        select(model).options(*options).order_by(model.id).offset(offset).limit(limit)
    ).all()
    return {"items": items, "total": total}


@admin_router.get("/users", response_model=Page[UserRead])
def list_users(session: SessionDep, offset: Offset = 0, limit: Limit = 50):
    return paginate(session, User, offset, limit)


@admin_router.get("/vehicles", response_model=Page[SpecialPurposeVehicle])
def list_vehicles(session: SessionDep, offset: Offset = 0, limit: Limit = 50):
    return paginate(session, SpecialPurposeVehicle, offset, limit)


@admin_router.get("/holdings", response_model=Page[HoldingRead])
def list_holdings(session: SessionDep, offset: Offset = 0, limit: Limit = 50):
    return paginate(session, Holding, offset, limit, joinedload(Holding.vehicle))


@admin_router.get("/transactions", response_model=Page[TransactionRead])
def list_transactions(session: SessionDep, offset: Offset = 0, limit: Limit = 50):
    return paginate(session, Transaction, offset, limit, joinedload(Transaction.vehicle))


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
