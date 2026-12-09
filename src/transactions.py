from fastapi import HTTPException, status
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import joinedload
from sqlmodel import func, or_, select, update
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


_MAX_INT = 2**31 - 1


def _check_id(model: type, id: int) -> None:
    if not 1 <= id <= _MAX_INT:
        raise _not_found(model, id)


def _get_or_404[T](session: SessionDep, model: type[T], id: int) -> T:
    _check_id(model, id)
    obj = session.get(model, id)
    if obj is None:
        raise _not_found(model, id)
    return obj


def _take_from_broker(
    session: SessionDep, vehicle_id: int, shares: int
) -> SpecialPurposeVehicle:
    """
    Remove `shares` from the vehicle's unallocated inventory, if it has that many,
    and return the updated vehicle row. The UPDATE checks, debits and locks the
    row in one statement.
    """
    _check_id(SpecialPurposeVehicle, vehicle_id)
    vehicle = None
    if shares <= _MAX_INT:
        vehicle = session.exec(
            update(SpecialPurposeVehicle)
            .where(
                SpecialPurposeVehicle.id == vehicle_id,
                SpecialPurposeVehicle.available_shares >= shares,
            )
            .values(available_shares=SpecialPurposeVehicle.available_shares - shares)
            .returning(SpecialPurposeVehicle)
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
    if vehicle is None:
        current = _get_or_404(session, SpecialPurposeVehicle, vehicle_id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only {current.available_shares} shares available",
        )
    return vehicle


def _debit(session: SessionDep, user_id: int, vehicle_id: int, shares: int) -> None:
    """Remove `shares` from the user's holding, if they own that many."""
    debited = None if shares > _MAX_INT else session.exec(
        update(Holding)
        .where(
            Holding.user_id == user_id,
            Holding.vehicle_id == vehicle_id,
            Holding.shares >= shares,
        )
        .values(shares=Holding.shares - shares)
        .returning(Holding.id)
    ).scalar_one_or_none()
    if debited is None:
        owned = session.exec(
            select(Holding.shares).where(
                Holding.user_id == user_id, Holding.vehicle_id == vehicle_id
            )
        ).first()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Seller only owns {owned or 0} shares",
        )


def _credit(session: SessionDep, user_id: int, vehicle_id: int, shares: int) -> None:
    """Add `shares` to the user's holding, creating it if missing, in one statement."""
    now = utcnow()
    stmt = insert(Holding).values(
        user_id=user_id, vehicle_id=vehicle_id, shares=shares, created_on=now, modified_on=now
    )
    session.exec(
        stmt.on_conflict_do_update(
            index_elements=["user_id", "vehicle_id"],
            set_={"shares": Holding.shares + stmt.excluded.shares, "modified_on": now},
        )
    )


def purchase_from_broker(
    session: SessionDep,
    user: User,
    vehicle_id: int,
    shares: int,
) -> Transaction:
    """Buy `shares` of a vehicle from the broker's unallocated inventory."""
    _validate_share_count(shares)

    with session.begin():
        vehicle = _take_from_broker(session, vehicle_id, shares)
        _credit(session, user.id, vehicle.id, shares)

        transaction = Transaction(
            from_user_id=None,
            to_user_id=user.id,
            vehicle_id=vehicle.id,
            amount=shares,
            total_value=shares * vehicle.share_value,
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

        # Touch the two holdings in user-id order. If the
        # credit runs first and the debit then fails, the rollback undoes it.
        if from_user_id < user.id:
            _debit(session, from_user_id, vehicle_id, shares)
            _credit(session, user.id, vehicle_id, shares)
        else:
            _credit(session, user.id, vehicle_id, shares)
            _debit(session, from_user_id, vehicle_id, shares)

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
