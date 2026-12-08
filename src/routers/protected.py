from datetime import datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from sqlmodel import select

from auth import CurrentUser, get_current_user
from models import Ownership, SessionDep, SpecialPurposeVehicle
from transactions import purchase_from_broker, purchase_from_user

protected_router = APIRouter(tags=["protected"], dependencies=[Depends(get_current_user)])


class PurchaseFromBrokerRequest(BaseModel):
    vehicle_id: int
    shares: int = Field(gt=0)


class PurchaseFromUserRequest(BaseModel):
    vehicle_id: int
    from_user_id: int
    shares: int = Field(gt=0)


class TransactionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_user_id: int | None
    to_user_id: int
    vehicle_id: int
    amount: int
    created_on: datetime


class HoldingRead(BaseModel):
    vehicle_id: int
    vehicle_name: str
    shares: int


@protected_router.get("/holdings", response_model=list[HoldingRead])
def list_holdings(user: CurrentUser, session: SessionDep):
    """The current user's non-zero holdings, one entry per vehicle."""
    rows = session.exec(
        select(SpecialPurposeVehicle.id, SpecialPurposeVehicle.name, Ownership.shares)
        .join(SpecialPurposeVehicle, Ownership.vehicle_id == SpecialPurposeVehicle.id)
        .where(Ownership.user_id == user.id, Ownership.shares > 0)
        .order_by(SpecialPurposeVehicle.id)
    ).all()
    return [
        HoldingRead(vehicle_id=vehicle_id, vehicle_name=name, shares=shares)
        for vehicle_id, name, shares in rows
    ]


@protected_router.post(
    "/purchases/broker",
    response_model=TransactionRead,
    status_code=status.HTTP_201_CREATED,
)
def buy_from_broker(body: PurchaseFromBrokerRequest, user: CurrentUser, session: SessionDep):
    return purchase_from_broker(session, user, body.vehicle_id, body.shares)


@protected_router.post(
    "/purchases/user",
    response_model=TransactionRead,
    status_code=status.HTTP_201_CREATED,
)
def buy_from_user(body: PurchaseFromUserRequest, user: CurrentUser, session: SessionDep):
    return purchase_from_user(session, user, body.from_user_id, body.vehicle_id, body.shares)
