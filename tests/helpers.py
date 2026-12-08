import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from fastapi import HTTPException
from sqlalchemy import text
from sqlmodel import Session, SQLModel, select

from models import Holding, SpecialPurposeVehicle, Transaction, User, engine

PASSWORD = "password"


def truncate_all() -> None:
    tables = ", ".join(f'"{t.name}"' for t in SQLModel.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


def auth(user: User) -> tuple[str, str]:
    """HTTP Basic credentials for a factory-made user."""
    return (user.email, PASSWORD)


def available(vehicle_id: int) -> int:
    with Session(engine) as session:
        return session.get(SpecialPurposeVehicle, vehicle_id).available_shares


def shares(user_id: int, vehicle_id: int) -> int | None:
    """The user's holding in the vehicle, or None if there is no holding row."""
    with Session(engine) as session:
        holding = session.exec(
            select(Holding).where(Holding.user_id == user_id, Holding.vehicle_id == vehicle_id)
        ).first()
        return None if holding is None else holding.shares


def transactions() -> list[Transaction]:
    with Session(engine, expire_on_commit=False) as session:
        return list(session.exec(select(Transaction).order_by(Transaction.id)).all())


def snapshot() -> dict:
    """Every business-relevant column of every table, to prove a failed call changed nothing."""
    with Session(engine) as session:
        return {
            "vehicles": session.exec(
                text("SELECT id, total_shares, available_shares, share_value, modified_on "
                     "FROM specialpurposevehicle ORDER BY id")
            ).all(),
            "holdings": session.exec(
                text("SELECT id, user_id, vehicle_id, shares, modified_on FROM holding ORDER BY id")
            ).all(),
            "transactions": session.exec(text('SELECT * FROM "transaction" ORDER BY id')).all(),
            "users": session.exec(text('SELECT id, email FROM "user" ORDER BY id')).all(),
        }


def set_share_value(vehicle_id: int, value: int) -> None:
    """Reprice a vehicle. There is no endpoint for this; it stands in for a market move."""
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE specialpurposevehicle SET share_value = :v WHERE id = :id"),
            {"v": value, "id": vehicle_id},
        )


# --- concurrency -------------------------------------------------------------


def outcome(fn: Callable, *args) -> str | int:
    """
    Run a purchase function in its own session. Returns "ok", the HTTP status of
    an HTTPException, or the name of any other exception type (which, through
    the API, would be a 500). For database errors that is the driver's error,
    e.g. "UniqueViolation" or "DeadlockDetected".
    """
    try:
        with Session(engine) as session:
            fn(session, *args)
        return "ok"
    except HTTPException as e:
        return e.status_code
    except Exception as e:  # noqa: BLE001 - the type is the result under test
        return type(getattr(e, "orig", None) or e).__name__


@contextmanager
def row_locked(sql: str, **params) -> Iterator[None]:
    """
    Hold FOR UPDATE locks on the rows `sql` selects, from a separate connection,
    for the duration of the block. Lets a test line concurrent workers up behind
    a lock and release them all at once, so races are reproduced deterministically
    rather than by luck of timing.
    """
    with engine.connect() as conn:
        conn.begin()
        conn.execute(text(sql + " FOR UPDATE"), params)
        try:
            yield
        finally:
            conn.rollback()


def wait_for_lock_waiters(n: int, timeout: float = 10.0) -> None:
    """Block until `n` sessions on the test database are waiting for a row lock."""
    deadline = time.monotonic() + timeout
    with engine.connect() as conn:
        while True:
            waiting = conn.execute(
                text(
                    "SELECT COUNT(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                )
            ).scalar_one()
            conn.rollback()
            if waiting >= n:
                return
            if time.monotonic() > deadline:
                raise TimeoutError(f"only {waiting} of {n} sessions reached the lock")
            time.sleep(0.02)


def run_blocked_behind(lock_sql: str, calls: list[tuple], **params) -> list:
    """
    While `lock_sql`'s rows are locked, start each call in `calls` (each
    `(fn, *args)`) on its own thread, waiting for it to queue on a lock before
    starting the next, so they queue (and are later granted locks) in list order.
    Then release. Returns each call's outcome() in order.
    """
    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        with row_locked(lock_sql, **params):
            futures = []
            for call in calls:
                futures.append(pool.submit(outcome, *call))
                wait_for_lock_waiters(len(futures))
        return [f.result(timeout=30) for f in futures]
