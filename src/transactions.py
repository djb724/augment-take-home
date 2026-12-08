from fastapi import HTTPException, status
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload
from sqlmodel import func, or_, select
from models import Holding, SessionDep, SpecialPurposeVehicle, Transaction, User, utcnow


def _validate_share_count(shares: int) -> None:
    if shares <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Number of shares must be positive",
        )


def _not_found(model: type, id: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail=f"{model.__name__} {id} not found",
    )


_MAX_ID = 2**31 - 1


def _check_id(model: type, id: int) -> None:
    if not 1 <= id <= _MAX_ID:
        raise _not_found(model, id)


def _get_or_404[T](session: SessionDep, model: type[T], id: int) -> T:
    _check_id(model, id)
    obj = session.get(model, id)
    if obj is None:
        raise _not_found(model, id)
    return obj


def _lock_vehicle(session: SessionDep, vehicle_id: int) -> SpecialPurposeVehicle:
    """
    Load the vehicle with a row lock so concurrent broker purchases can't oversell it.
    """
    _check_id(SpecialPurposeVehicle, vehicle_id)
    vehicle = session.exec(
        select(SpecialPurposeVehicle)
        .where(SpecialPurposeVehicle.id == vehicle_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    ).first()
    if vehicle is None:
        raise _not_found(SpecialPurposeVehicle, vehicle_id)
    return vehicle


def _lock_holding(session: SessionDep, user_id: int, vehicle_id: int) -> Holding | None:
    return session.exec(
        select(Holding)
        .where(Holding.user_id == user_id, Holding.vehicle_id == vehicle_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).first()


def _lock_or_create_holding(session: SessionDep, user_id: int, vehicle_id: int) -> Holding:
    """
    Lock the user's holding in the vehicle, creating it with 0 shares if missing.

    A missing row can't be locked, so two purchases crediting the same new holding
    would both insert it and one would fail on the unique constraint. ON CONFLICT
    DO NOTHING makes the second insert wait for the first to commit, then skip.
    """
    now = utcnow()
    session.exec(
        insert(Holding)
        .values(user_id=user_id, vehicle_id=vehicle_id, shares=0, created_on=now, modified_on=now)
        .on_conflict_do_nothing(index_elements=["user_id", "vehicle_id"])
    )
    return _lock_holding(session, user_id, vehicle_id)


def _credit(session: SessionDep, holding: Holding, shares: int) -> None:
    holding.shares += shares
    session.add(holding)


def purchase_from_broker(
    session: SessionDep,
    user: User,
    vehicle_id: int,
    shares: int,
) -> Transaction:
    """Buy `shares` of a vehicle from the broker's unallocated inventory."""
    _validate_share_count(shares)

    with session.begin():
        locked_vehicle = _lock_vehicle(session, vehicle_id)
        if locked_vehicle.available_shares < shares:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Only {locked_vehicle.available_shares} shares available",
            )

        locked_vehicle.available_shares -= shares
        session.add(locked_vehicle)

        holding = _lock_or_create_holding(session, user.id, locked_vehicle.id)
        _credit(session, holding, shares)

        transaction = Transaction(
            from_user_id=None,
            to_user_id=user.id,
            vehicle_id=locked_vehicle.id,
            amount=shares,
            total_value=shares * locked_vehicle.share_value,
        )
        session.add(transaction)

    return transaction


def purchase_from_user(
    session: SessionDep,
    user: User,
    from_user_id: int,
    vehicle_id: int,
    shares: int,
) -> Transaction:
    """Transfer `shares` of a vehicle from the user `from_user_id` to `user`."""
    _validate_share_count(shares)

    with session.begin():
        if user.id == from_user_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot purchase shares from yourself",
            )

        _get_or_404(session, User, from_user_id)
        vehicle = _get_or_404(session, SpecialPurposeVehicle, vehicle_id)

        # Lock both holding rows in a consistent order (by user id) to avoid deadlocks
        # between two users trading with each other at the same time. The buyer's
        # row is created if missing; if the purchase fails, the rollback removes it.
        locked: dict[int, Holding | None] = {}
        for user_id in sorted((user.id, from_user_id)):
            if user_id == user.id:
                locked[user_id] = _lock_or_create_holding(session, user_id, vehicle_id)
            else:
                locked[user_id] = _lock_holding(session, user_id, vehicle_id)

        seller_holding = locked[from_user_id]
        available = seller_holding.shares if seller_holding else 0
        if available < shares:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Seller only owns {available} shares",
            )

        seller_holding.shares -= shares
        session.add(seller_holding)
        _credit(session, locked[user.id], shares)

        transaction = Transaction(
            from_user_id=from_user_id,
            to_user_id=user.id,
            vehicle_id=vehicle_id,
            amount=shares,
            total_value=shares * vehicle.share_value,
        )
        session.add(transaction)

    return transaction


def list_user_transactions(
    session: SessionDep, user_id: int, offset: int, limit: int
) -> dict:
    """
    A page of the transactions where `user_id` is the buyer or the seller, newest
    first, with each transaction's vehicle loaded, plus the total count across all pages.
    """
    involves_user = or_(Transaction.from_user_id == user_id, Transaction.to_user_id == user_id)
    total = session.exec(
        select(func.count()).select_from(Transaction).where(involves_user)
    ).one()
    items = session.exec(
        select(Transaction)
        .options(joinedload(Transaction.vehicle))
        .where(involves_user)
        # id breaks ties between transactions created in the same instant
        .order_by(Transaction.created_on.desc(), Transaction.id.desc())
        .offset(offset)
        .limit(limit)
    ).all()
    return {"items": items, "total": total}
