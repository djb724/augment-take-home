"""
Model-based test: Hypothesis drives random sequences of purchases (valid and
invalid) and repricings, and after every step the database must agree with a
plain in-memory model of what the ledger should be, and satisfy every invariant
in invariants.py. On a failure Hypothesis shrinks to a minimal sequence of steps.
"""

from fastapi import HTTPException
from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, initialize, invariant, rule
from sqlmodel import Session, select

from helpers import set_share_value, truncate_all
from holdings import list_user_holdings
from invariants import assert_consistent
from models import Holding, SpecialPurposeVehicle, User, engine
from transactions import list_user_transactions, purchase_from_broker, purchase_from_user

USERS = 3
# Small inventories, so sequences regularly sell out and hit the boundaries.
VEHICLE_SHARES = (6, 15)

user_idx = st.integers(0, USERS - 1)
vehicle_idx = st.integers(0, len(VEHICLE_SHARES) - 1)
share_count = st.integers(1, 20)


class Ledger(RuleBasedStateMachine):
    @initialize()
    def setup(self):
        truncate_all()
        with Session(engine, expire_on_commit=False) as session:
            self.users = [
                User(name=f"U{i}", email=f"u{i}@test.example", password="p") for i in range(USERS)
            ]
            self.vehicles = [
                SpecialPurposeVehicle(
                    name=f"V{i}", total_shares=n, available_shares=n, share_value=i + 1
                )
                for i, n in enumerate(VEHICLE_SHARES)
            ]
            session.add_all(self.users + self.vehicles)
            session.commit()
        # The model.
        self.available = list(VEHICLE_SHARES)
        self.price = [v.share_value for v in self.vehicles]
        self.held = [[0] * len(VEHICLE_SHARES) for _ in range(USERS)]
        self.involved = [0] * USERS  # transactions each user is party to

    def _attempt(self, fn, *args):
        try:
            with Session(engine, expire_on_commit=False) as session:
                return fn(session, *args), None
        except HTTPException as e:
            return None, e.status_code

    @rule(u=user_idx, v=vehicle_idx, n=share_count)
    def buy_from_broker(self, u, v, n):
        tx, error = self._attempt(purchase_from_broker, self.users[u], self.vehicles[v].id, n)

        if n > self.available[v]:
            assert error == 409
            return
        assert error is None
        assert (tx.from_user_id, tx.to_user_id, tx.amount) == (None, self.users[u].id, n)
        assert tx.total_value == n * self.price[v]
        self.available[v] -= n
        self.held[u][v] += n
        self.involved[u] += 1

    @rule(buyer=user_idx, seller=user_idx, v=vehicle_idx, n=share_count)
    def buy_from_user(self, buyer, seller, v, n):
        tx, error = self._attempt(
            purchase_from_user, self.users[buyer], self.users[seller].id, self.vehicles[v].id, n
        )

        if buyer == seller:
            assert error == 400
            return
        if n > self.held[seller][v]:
            assert error == 409
            return
        assert error is None
        assert (tx.from_user_id, tx.to_user_id, tx.amount) == (
            self.users[seller].id, self.users[buyer].id, n
        )
        assert tx.total_value == n * self.price[v]
        self.held[seller][v] -= n
        self.held[buyer][v] += n
        self.involved[buyer] += 1
        self.involved[seller] += 1

    @rule(v=vehicle_idx, value=st.integers(1, 100))
    def reprice(self, v, value):
        set_share_value(self.vehicles[v].id, value)
        self.price[v] = value

    @invariant()
    def database_matches_model(self):
        with Session(engine) as session:
            for v, vehicle in enumerate(self.vehicles):
                assert session.get(SpecialPurposeVehicle, vehicle.id).available_shares == self.available[v]
            actual = {
                (h.user_id, h.vehicle_id): h.shares for h in session.exec(select(Holding))
            }
        expected = {
            (user.id, vehicle.id): self.held[u][v]
            for u, user in enumerate(self.users)
            for v, vehicle in enumerate(self.vehicles)
        }
        assert {k: n for k, n in actual.items() if n} == {k: n for k, n in expected.items() if n}

    @invariant()
    def ledger_is_consistent(self):
        with Session(engine) as session:
            assert_consistent(session)

    @invariant()
    def user_views_match_model(self):
        with Session(engine) as session:
            for u, user in enumerate(self.users):
                page = list_user_holdings(session, user.id, 0, 100)
                assert page.total == sum(1 for n in self.held[u] if n)
                assert page.total_value == sum(
                    n * p for n, p in zip(self.held[u], self.price, strict=True)
                )
                assert list_user_transactions(session, user.id, 0, 1)["total"] == self.involved[u]


Ledger.TestCase.settings = settings(
    max_examples=40,
    stateful_step_count=30,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
TestLedger = Ledger.TestCase
