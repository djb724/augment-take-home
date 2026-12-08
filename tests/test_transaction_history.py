"""The current user's trade history: GET /transactions."""

import pytest
from sqlmodel import Session

from helpers import auth
from models import engine
from transactions import purchase_from_user


def history(client, user, **params):
    r = client.get("/transactions", params=params, auth=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def transfer(seller, buyer, vehicle, n):
    with Session(engine, expire_on_commit=False) as session:
        return purchase_from_user(session, buyer, seller.id, vehicle.id, n).id


def test_empty_history(client, make):
    assert history(client, make.user()) == {"items": [], "total": 0}


def test_includes_trades_as_buyer_and_as_seller_newest_first(client, make):
    me, other = make.user(), make.user()
    vehicle = make.vehicle(share_value=4)
    bought = make.buy(me, vehicle, 10).id
    sold = transfer(me, other, vehicle, 3)
    bought_back = transfer(other, me, vehicle, 1)

    page = history(client, me)

    assert [t["id"] for t in page["items"]] == [bought_back, sold, bought]
    assert page["total"] == 3


def test_excludes_trades_the_user_is_not_party_to(client, make):
    me, a, b = make.user(), make.user(), make.user()
    vehicle = make.vehicle()
    mine = make.buy(me, vehicle, 1).id
    make.buy(a, vehicle, 5)
    transfer(a, b, vehicle, 2)

    page = history(client, me)

    assert [t["id"] for t in page["items"]] == [mine]
    assert page["total"] == 1


def test_entries_match_the_ledger(client, make):
    seller, buyer = make.user(), make.user()
    vehicle = make.vehicle(share_value=6)
    make.buy(seller, vehicle, 10)
    transfer(seller, buyer, vehicle, 4)

    [entry] = history(client, buyer)["items"]

    assert entry["from_user_id"] == seller.id
    assert entry["to_user_id"] == buyer.id
    assert entry["vehicle_id"] == vehicle.id
    assert entry["amount"] == 4
    assert entry["total_value"] == 24
    assert entry["vehicle"]["id"] == vehicle.id


def test_net_of_history_equals_holdings(client, make):
    """A user's history alone is enough to reconstruct their portfolio."""
    me, other = make.user(), make.user()
    a, b = make.vehicle(), make.vehicle()
    make.buy(me, a, 10)
    make.buy(other, b, 10)
    transfer(me, other, a, 4)
    transfer(other, me, b, 6)
    transfer(other, me, a, 1)

    net: dict[int, int] = {}
    for t in history(client, me, limit=100)["items"]:
        sign = 1 if t["to_user_id"] == me.id else -1
        net[t["vehicle_id"]] = net.get(t["vehicle_id"], 0) + sign * t["amount"]
    held = {
        h["vehicle_id"]: h["shares"]
        for h in client.get("/holdings", auth=auth(me)).json()["items"]
    }

    assert {v: n for v, n in net.items() if n} == held


@pytest.fixture
def busy_user(make):
    """A user with 12 trades: 6 broker purchases, then 6 sales."""
    me, other = make.user(), make.user()
    vehicle = make.vehicle()
    ids = [make.buy(me, vehicle, 1).id for _ in range(6)]
    ids += [transfer(me, other, vehicle, 1) for _ in range(6)]
    return me, ids


def test_pages_partition_history_without_gaps_or_duplicates(client, busy_user):
    me, ids = busy_user

    seen = []
    for offset in range(0, 12, 5):
        seen += [t["id"] for t in history(client, me, offset=offset, limit=5)["items"]]

    assert seen == list(reversed(ids))


def test_total_counts_all_pages(client, busy_user):
    me, _ = busy_user

    for offset in (0, 5, 10, 100):
        assert history(client, me, offset=offset, limit=5)["total"] == 12


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"offset": 2**63}])
def test_invalid_pagination_is_rejected(client, make, params):
    r = client.get("/transactions", params=params, auth=auth(make.user()))

    assert r.status_code == 422
