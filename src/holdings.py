from sqlalchemy.orm import contains_eager
from sqlmodel import func, select

from models import Holding, HoldingRead, SessionDep, SpecialPurposeVehicle
from pagination import Page


class HoldingsPage(Page[HoldingRead]):
    total_value: int


def list_user_holdings(
    session: SessionDep, user_id: int, offset: int, limit: int
) -> HoldingsPage:
    """
    The user's non-zero holdings, one entry per vehicle, with each holding's
    value and the value of all of them together (not just this page).
    """
    owned = (Holding.user_id == user_id, Holding.shares > 0)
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
