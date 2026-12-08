from datetime import datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, ConfigDict, Field

from auth import CurrentUser, get_current_user
from models import SessionDep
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
