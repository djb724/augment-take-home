"""Buying shares from the broker's unallocated inventory: POST /purchases/broker."""

import pytest

from helpers import auth, available, shares, snapshot, transactions


def buy(client, user, vehicle_id, n):
    return client.post(
        "/purchases/broker", json={"vehicle_id": vehicle_id, "shares": n}, auth=auth(user)
    )


def test_moves_shares_from_broker_to_buyer(client, make):
    user = make.user()
    vehicle = make.vehicle(total_shares=100, share_value=7)

    r = buy(client, user, vehicle.id, 30)

    assert r.status_code == 201
    assert available(vehicle.id) == 70
    assert shares(user.id, vehicle.id) == 30


def test_logs_one_broker_transaction_priced_at_share_value(client, make):
    user = make.user()
    vehicle = make.vehicle(share_value=7)

    r = buy(client, user, vehicle.id, 30)

    [tx] = transactions()
    assert (tx.from_user_id, tx.to_user_id, tx.vehicle_id, tx.amount, tx.total_value) == (
        None, user.id, vehicle.id, 30, 210
    )
    body = r.json()
    assert body["id"] == tx.id
    assert body["from_user_id"] is None
    assert body["to_user_id"] == user.id
    assert body["amount"] == 30
    assert body["total_value"] == 210
    # The response nests the vehicle as it is after the purchase.
    assert body["vehicle"]["id"] == vehicle.id
    assert body["vehicle"]["available_shares"] == 70


def test_repeat_purchases_accumulate_in_one_holding(client, make):
    user = make.user()
    vehicle = make.vehicle()

    for n in (1, 2, 3):
        assert buy(client, user, vehicle.id, n).status_code == 201

    assert shares(user.id, vehicle.id) == 6
    assert available(vehicle.id) == 94
    assert len(transactions()) == 3


def test_can_buy_exactly_the_remaining_inventory(client, make):
    user = make.user()
    vehicle = make.vehicle(total_shares=50)

    assert buy(client, user, vehicle.id, 50).status_code == 201
    assert available(vehicle.id) == 0


def test_sold_out_vehicle_rejects_any_purchase(client, make):
    user = make.user()
    vehicle = make.vehicle(total_shares=50)
    make.buy(user, vehicle, 50)
    before = snapshot()

    r = buy(client, user, vehicle.id, 1)

    assert r.status_code == 409
    assert snapshot() == before


def test_buying_more_than_available_is_rejected_without_side_effects(client, make):
    user = make.user()
    vehicle = make.vehicle(total_shares=50)
    make.buy(user, vehicle, 10)
    before = snapshot()

    r = buy(client, user, vehicle.id, 41)

    assert r.status_code == 409
    assert "40" in r.json()["detail"]
    assert snapshot() == before


def test_unknown_vehicle_is_404_without_side_effects(client, make):
    user = make.user()
    make.vehicle()
    before = snapshot()

    r = buy(client, user, 999, 1)

    assert r.status_code == 404
    assert snapshot() == before


@pytest.mark.parametrize("n", [0, -1, -100])
def test_non_positive_share_count_is_rejected(client, make, n):
    user = make.user()
    vehicle = make.vehicle()
    before = snapshot()

    r = buy(client, user, vehicle.id, n)

    assert r.status_code == 422
    assert snapshot() == before


@pytest.mark.parametrize(
    "body",
    [
        {"vehicle_id": 1},
        {"shares": 1},
        {"vehicle_id": 1, "shares": "many"},
        {"vehicle_id": 1, "shares": 1.5},
    ],
)
def test_malformed_request_is_rejected(client, make, body):
    user = make.user()
    make.vehicle()
    before = snapshot()

    r = client.post("/purchases/broker", json=body, auth=auth(user))

    assert r.status_code == 422
    assert snapshot() == before


def test_purchase_far_beyond_inventory_is_409_not_a_server_error(client, make):
    """A share count past the database's integer range is still just 'not enough shares'."""
    user = make.user()
    vehicle = make.vehicle()
    before = snapshot()

    r = buy(client, user, vehicle.id, 2**40)

    assert r.status_code == 409
    assert snapshot() == before


def test_vehicle_id_beyond_integer_range_is_404_not_a_server_error(client, make):
    user = make.user()

    r = buy(client, user, 2**40, 1)

    assert r.status_code == 404


def test_purchase_worth_more_than_int32_is_recorded(client, make):
    """A single trade worth more than 2**31 - 1 (here 2.5e9) must be logged, not crash."""
    user = make.user()
    vehicle = make.vehicle(total_shares=50_000, share_value=50_000)

    r = buy(client, user, vehicle.id, 50_000)

    assert r.status_code == 201
    assert r.json()["total_value"] == 50_000 * 50_000


def test_purchase_only_touches_the_buyer_and_the_vehicle(client, make):
    buyer, bystander = make.user(), make.user()
    target, other = make.vehicle(), make.vehicle()
    make.buy(bystander, target, 5)
    make.buy(bystander, other, 5)

    assert buy(client, buyer, target.id, 10).status_code == 201

    assert shares(bystander.id, target.id) == 5
    assert shares(bystander.id, other.id) == 5
    assert available(other.id) == 95
    assert shares(buyer.id, other.id) is None


def test_function_rejects_non_positive_shares_with_400(make):
    """The core function validates on its own, for callers that bypass the API (e.g. seeding)."""
    from fastapi import HTTPException
    from sqlmodel import Session

    from models import engine
    from transactions import purchase_from_broker

    user = make.user()
    vehicle = make.vehicle()
    with Session(engine) as session, pytest.raises(HTTPException) as e:
        purchase_from_broker(session, user, vehicle.id, 0)
    assert e.value.status_code == 400
