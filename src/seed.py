"""Reset the database to a fresh set of sample data, and generate trading history on it."""

import random

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlmodel import Session, SQLModel, select

from models import Holding, SpecialPurposeVehicle, User, engine
from transactions import purchase_from_broker, purchase_from_user

USER_COUNT = 50
VEHICLE_COUNT = 100
SHARE_OPTIONS = (50, 100, 500, 1000)
SHARE_VALUE_RANGE = (1, 50)
PASSWORD = "password"

BROKER_PURCHASES = 500
USER_PURCHASES = 250
MAX_BROKER_PURCHASE = 25


def _truncate_all(session: Session) -> None:
    tables = ", ".join(f'"{table.name}"' for table in SQLModel.metadata.sorted_tables)
    session.exec(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def reseed(session: Session) -> None:
    """
    Truncate every application table, then create USER_COUNT users and VEHICLE_COUNT
    vehicles. Each vehicle starts with one of SHARE_OPTIONS shares, all held by the broker,
    and a random share value in SHARE_VALUE_RANGE.
    """
    with session.begin():
        _truncate_all(session)
        session.add_all(
            User(name=f"User {i}", email=f"user{i}@example.com", password=PASSWORD)
            for i in range(1, USER_COUNT + 1)
        )
        for i in range(1, VEHICLE_COUNT + 1):
            shares = random.choice(SHARE_OPTIONS)
            session.add(
                SpecialPurposeVehicle(
                    name=f"Vehicle {i}",
                    total_shares=shares,
                    available_shares=shares,
                    share_value=random.randint(*SHARE_VALUE_RANGE),
                )
            )


def _pick[T](candidates: list[T], detail: str) -> T:
    if not candidates:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
    return random.choice(candidates)


def seed_transactions() -> None:
    """
    Run BROKER_PURCHASES purchases of a random vehicle by a random user, then
    USER_PURCHASES transfers between random users, through the functions in
    transactions.py. Meant to run right after reseed(), with nothing else trading.

    Each purchase commits on its own, so a failure part-way keeps the trades before it.
    """
    # The purchase functions open their own transaction, so each one gets a fresh
    # session; users are loaded once here and passed in detached.
    with Session(engine) as session:
        users = list(session.exec(select(User)).all())
        available = {
            v.id: v.available_shares for v in session.exec(select(SpecialPurposeVehicle))
        }
        # (user_id, vehicle_id) -> shares, tracked locally so every generated trade is valid
        holdings = {
            (o.user_id, o.vehicle_id): o.shares for o in session.exec(select(Holding))
        }

    if len(users) < 2:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Need at least 2 users to seed transactions",
        )

    for _ in range(BROKER_PURCHASES):
        vehicle_id = _pick(
            [v for v, n in available.items() if n > 0], "No vehicle has shares left"
        )
        buyer = random.choice(users)
        shares = random.randint(1, min(available[vehicle_id], MAX_BROKER_PURCHASE))
        with Session(engine) as session:
            purchase_from_broker(session, buyer, vehicle_id, shares)
        available[vehicle_id] -= shares
        holdings[buyer.id, vehicle_id] = holdings.get((buyer.id, vehicle_id), 0) + shares

    for _ in range(USER_PURCHASES):
        seller_id, vehicle_id = _pick(
            [k for k, n in holdings.items() if n > 0], "No user holds any shares"
        )
        buyer = random.choice([u for u in users if u.id != seller_id])
        shares = random.randint(1, holdings[seller_id, vehicle_id])
        with Session(engine) as session:
            purchase_from_user(session, buyer, seller_id, vehicle_id, shares)
        holdings[seller_id, vehicle_id] -= shares
        holdings[buyer.id, vehicle_id] = holdings.get((buyer.id, vehicle_id), 0) + shares
