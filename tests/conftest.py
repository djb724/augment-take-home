"""
Shared fixtures.

Tests run against a real PostgreSQL database (row locks, TRUNCATE and integer
overflow behave differently elsewhere). By default that is `app_test` on the
docker compose server; override with TEST_DATABASE_URL. The database is created
if missing, migrated with the project's Alembic migrations, and truncated
before every test. Its name must end in `_test`, since every test wipes it.
"""

import os

from sqlalchemy.engine import make_url

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/app_test"
)
if not make_url(TEST_DATABASE_URL).database.endswith("_test"):
    raise RuntimeError(f"Refusing to run tests against non-test database {TEST_DATABASE_URL}")

# models.py builds its engine from DATABASE_URL at import time.
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlmodel import Session  # noqa: E402

from helpers import PASSWORD, truncate_all  # noqa: E402
from invariants import assert_consistent  # noqa: E402
from main import app  # noqa: E402
from models import SpecialPurposeVehicle, User, engine  # noqa: E402
from transactions import purchase_from_broker  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _create_database() -> None:
    url = make_url(TEST_DATABASE_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.execute(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": url.database}
        ).first()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def database():
    _create_database()
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(cfg, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_and_check(database):
    """Start every test from empty tables; end every test with a consistent ledger."""
    truncate_all()
    yield
    with Session(engine) as session:
        assert_consistent(session)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


class Factory:
    """
    Builds test data. Vehicles start with every share held by the broker; users
    only get shares through real broker purchases, so the ledger stays consistent.
    """

    def __init__(self):
        self._n = 0

    def _next(self) -> int:
        self._n += 1
        return self._n

    def user(self, name: str | None = None) -> User:
        n = self._next()
        with Session(engine, expire_on_commit=False) as session:
            user = User(
                name=name or f"User {n}", email=f"user{n}@test.example", password=PASSWORD
            )
            session.add(user)
            session.commit()
            return user

    def vehicle(self, total_shares: int = 100, share_value: int = 10) -> SpecialPurposeVehicle:
        n = self._next()
        with Session(engine, expire_on_commit=False) as session:
            vehicle = SpecialPurposeVehicle(
                name=f"Vehicle {n}",
                total_shares=total_shares,
                available_shares=total_shares,
                share_value=share_value,
            )
            session.add(vehicle)
            session.commit()
            return vehicle

    def buy(self, user: User, vehicle: SpecialPurposeVehicle, shares: int):
        """Give `user` shares through a real broker purchase."""
        with Session(engine, expire_on_commit=False) as session:
            return purchase_from_broker(session, user, vehicle.id, shares)


@pytest.fixture
def make():
    return Factory()
