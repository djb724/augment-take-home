import os
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Annotated

from fastapi import Depends
from sqlalchemy import BigInteger
from sqlmodel import Field, Relationship, Session, SQLModel, UniqueConstraint, create_engine

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/app"
)

engine = create_engine(DATABASE_URL)


def get_session() -> Iterator[Session]:
    with Session(engine) as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session)]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class BaseModel(SQLModel):
    id: int = Field(default=None, primary_key=True)
    created_on: datetime = Field(default_factory=utcnow)


class MutableModel(BaseModel):
    """Base for rows that can be updated after creation."""

    modified_on: datetime = Field(
        default_factory=utcnow, sa_column_kwargs={"onupdate": utcnow}
    )


class User(MutableModel, table=True):
    name: str
    email: str = Field(unique=True, index=True)
    password: str  # stored in plaintext


class UserRead(MutableModel):
    """User without the password, for API responses."""

    name: str
    email: str


class SpecialPurposeVehicle(MutableModel, table=True):
    """
    Current inventory of special purpose vehicles and their total shares.
    """

    name: str = Field(unique=True)
    total_shares: int = Field(ge=0)
    available_shares: int = Field(ge=0)
    share_value: int = Field(ge=1)


class HoldingBase(MutableModel):
    user_id: int = Field(foreign_key="user.id", index=True)
    vehicle_id: int = Field(foreign_key="specialpurposevehicle.id", index=True)
    shares: int = Field(ge=0)


class Holding(HoldingBase, table=True):
    """
    Describes which user owns how many shares of an SPV.
    """

    __table_args__ = (UniqueConstraint("user_id", "vehicle_id"),)

    vehicle: SpecialPurposeVehicle = Relationship()


class HoldingRead(HoldingBase):
    """Holding with its vehicle nested, for API responses."""

    vehicle: SpecialPurposeVehicle


class TransactionBase(BaseModel):
    from_user_id: int | None = Field(default=None, foreign_key="user.id", index=True)
    to_user_id: int = Field(foreign_key="user.id", index=True)
    vehicle_id: int = Field(foreign_key="specialpurposevehicle.id", index=True)
    amount: int = Field(gt=0)
    # Value of the shares moved, at the vehicle's share_value when the trade happened.
    # BIGINT: shares * share_value can exceed the int32 range of the other columns.
    total_value: int = Field(ge=0, sa_type=BigInteger)


class Transaction(TransactionBase, table=True):
    """
    Log of all transactions that have taken place. Immutable once written,
    so it has no modified_on.
    """

    vehicle: SpecialPurposeVehicle = Relationship()


class TransactionRead(TransactionBase):
    """Transaction with its vehicle nested, for API responses."""

    vehicle: SpecialPurposeVehicle
