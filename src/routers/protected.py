from datetime import datetime

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field

from sqlalchemy.orm import contains_eager
from sqlmodel import func, select

from auth import CurrentUser, get_current_user
from models import Holding, HoldingRead, SessionDep, SpecialPurposeVehicle, TransactionRead
from pagination import Limit, Offset, Page
from transactions import list_user_transactions, purchase_from_broker, purchase_from_user

protected_router = APIRouter(tags=["protected"], dependencies=[Depends(get_current_user)])


class PurchaseFromBrokerRequest(BaseModel):
    vehicle_id: int
    shares: int = Field(gt=0)


class PurchaseFromUserRequest(BaseModel):
    vehicle_id: int
    from_user_id: int
    shares: int = Field(gt=0)


class HoldingsPage(Page[HoldingRead]):
    total_value: int


@protected_router.get("/holdings", response_model=HoldingsPage)
def list_holdings(
    user: CurrentUser, session: SessionDep, offset: Offset = 0, limit: Limit = 50
):
    """
    The current user's non-zero holdings, one entry per vehicle, with each holding's
    value and the value of all of them together (not just this page).
    """
    owned = (Holding.user_id == user.id, Holding.shares > 0)
    total, total_value = session.exec(
        select(
            func.count(),
            func.coalesce(func.sum(Holding.shares * SpecialPurposeVehicle.share_value), 0),
        )
        .select_from(Holding)
        .join(Holding.vehicle)
        .where(*owned)
    ).one()

    holdings = session.exec(
        select(Holding)
        .join(Holding.vehicle)
        .options(contains_eager(Holding.vehicle))
        .where(*owned)
        .order_by(Holding.vehicle_id)
        .offset(offset)
        .limit(limit)
    ).all()

    return HoldingsPage(
        items=holdings,
        total=total,
        total_value=total_value,
    )


@protected_router.get("/transactions", response_model=Page[TransactionRead])
def list_transactions(
    user: CurrentUser, session: SessionDep, offset: Offset = 0, limit: Limit = 50
):
    """The current user's transactions as buyer or seller, newest first."""
    return list_user_transactions(session, user.id, offset, limit)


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
