from fastapi import HTTPException, status
from sqlmodel import select

from models import Ownership, SessionDep, SpecialPurposeVehicle, Transaction, User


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


def _get_or_404[T](session: SessionDep, model: type[T], id: int) -> T:
    obj = session.get(model, id)
    if obj is None:
        raise _not_found(model, id)
    return obj


def _lock_vehicle(session: SessionDep, vehicle_id: int) -> SpecialPurposeVehicle:
    """Load the vehicle with a row lock so concurrent purchases can't oversell it."""
    vehicle = session.exec(
        select(SpecialPurposeVehicle)
        .where(SpecialPurposeVehicle.id == vehicle_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).first()
    if vehicle is None:
        raise _not_found(SpecialPurposeVehicle, vehicle_id)
    return vehicle


def _lock_ownership(session: SessionDep, user_id: int, vehicle_id: int) -> Ownership | None:
    return session.exec(
        select(Ownership)
        .where(Ownership.user_id == user_id, Ownership.vehicle_id == vehicle_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).first()


def _credit(session: SessionDep, ownership: Ownership | None, user_id: int, vehicle_id: int, shares: int) -> None:
    if ownership is None:
        ownership = Ownership(user_id=user_id, vehicle_id=vehicle_id, shares=0)
    ownership.shares += shares
    session.add(ownership)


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

        ownership = _lock_ownership(session, user.id, locked_vehicle.id)
        _credit(session, ownership, user.id, locked_vehicle.id, shares)

        transaction = Transaction(
            from_user_id=None,
            to_user_id=user.id,
            vehicle_id=locked_vehicle.id,
            amount=shares,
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
        _get_or_404(session, SpecialPurposeVehicle, vehicle_id)

        # Lock both ownership rows in a consistent order (by user id) to avoid deadlocks
        # between two users trading with each other at the same time.
        locked: dict[int, Ownership | None] = {}
        for user_id in sorted((user.id, from_user_id)):
            locked[user_id] = _lock_ownership(session, user_id, vehicle_id)

        seller_ownership = locked[from_user_id]
        available = seller_ownership.shares if seller_ownership else 0
        if available < shares:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Seller only owns {available} shares",
            )

        seller_ownership.shares -= shares
        session.add(seller_ownership)
        _credit(session, locked[user.id], user.id, vehicle_id, shares)

        transaction = Transaction(
            from_user_id=from_user_id,
            to_user_id=user.id,
            vehicle_id=vehicle_id,
            amount=shares,
        )
        session.add(transaction)

    return transaction
