"""Admin listings (GET /admin/*) and reseeding (POST /admin/seed)."""

import pytest
from sqlmodel import Session, func, select

from helpers import auth
from models import Holding, SpecialPurposeVehicle, Transaction, User, engine
from seed import BROKER_PURCHASES, USER_COUNT, USER_PURCHASES, VEHICLE_COUNT

LISTINGS = {
    "/admin/users": User,
    "/admin/vehicles": SpecialPurposeVehicle,
    "/admin/holdings": Holding,
    "/admin/transactions": Transaction,
}


def count(model) -> int:
    with Session(engine) as session:
        return session.exec(select(func.count()).select_from(model)).one()


@pytest.fixture
def populated(make):
    users = [make.user() for _ in range(4)]
    vehicles = [make.vehicle() for _ in range(3)]
    for u in users:
        for v in vehicles:
            make.buy(u, v, 2)


@pytest.mark.parametrize("path", LISTINGS)
def test_pages_partition_the_table_in_id_order(client, populated, path):
    model = LISTINGS[path]
    with Session(engine) as session:
        ids = list(session.exec(select(model.id).order_by(model.id)).all())
    total = len(ids)

    seen = []
    for offset in range(0, total, 5):
        page = client.get(path, params={"offset": offset, "limit": 5}).json()
        assert page["total"] == total
        seen += [item["id"] for item in page["items"]]

    assert seen == ids


@pytest.mark.parametrize("path", [*LISTINGS, "/holdings", "/transactions"])
def test_largest_offset_is_an_empty_page(client, make, path):
    user = make.user()

    r = client.get(path, params={"offset": 2**63 - 1}, auth=auth(user))

    assert r.status_code == 200
    assert r.json()["items"] == []


@pytest.mark.parametrize("path", LISTINGS)
@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"offset": 2**63}])
def test_invalid_pagination_is_rejected(client, path, params):
    assert client.get(path, params=params).status_code == 422


def test_user_listing_never_exposes_passwords(client, make):
    make.user()

    [user] = client.get("/admin/users").json()["items"]

    assert "password" not in user


@pytest.mark.parametrize("path", ["/admin/holdings", "/admin/transactions"])
def test_nested_vehicle_matches_vehicle_id(client, populated, path):
    for item in client.get(path, params={"limit": 100}).json()["items"]:
        assert item["vehicle"]["id"] == item["vehicle_id"]


def test_seed_replaces_all_data_with_a_consistent_fixture(client, make):
    stale = make.user()
    make.buy(stale, make.vehicle(), 1)

    r = client.post("/admin/seed")

    assert r.status_code == 201
    assert r.json() == {
        "users": USER_COUNT,
        "vehicles": VEHICLE_COUNT,
        "broker_purchases": BROKER_PURCHASES,
        "user_purchases": USER_PURCHASES,
    }
    assert count(User) == USER_COUNT
    assert count(SpecialPurposeVehicle) == VEHICLE_COUNT
    assert count(Transaction) == BROKER_PURCHASES + USER_PURCHASES
    with Session(engine) as session:
        assert session.exec(select(User).where(User.email == stale.email)).first() is None
        broker = session.exec(
            select(func.count()).select_from(Transaction).where(Transaction.from_user_id.is_(None))
        ).one()
    assert broker == BROKER_PURCHASES
    # Ledger consistency of the seeded data is checked by the autouse invariant fixture.


def test_seeded_users_can_use_the_api(client):
    client.post("/admin/seed")

    r = client.get("/holdings", auth=("user1@example.com", "password"))

    assert r.status_code == 200
