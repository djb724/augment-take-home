"""Buying shares from another user: POST /purchases/user."""

import pytest

from helpers import auth, available, set_share_value, shares, snapshot, transactions


def buy(client, buyer, seller_id, vehicle_id, n):
    return client.post(
        "/purchases/user",
        json={"vehicle_id": vehicle_id, "from_user_id": seller_id, "shares": n},
        auth=auth(buyer),
    )


@pytest.fixture
def market(make):
    """A seller holding 40 of a 100-share vehicle priced at 5, and a buyer with nothing."""
    seller, buyer = make.user("Seller"), make.user("Buyer")
    vehicle = make.vehicle(total_shares=100, share_value=5)
    make.buy(seller, vehicle, 40)
    return seller, buyer, vehicle


def test_moves_shares_from_seller_to_buyer(client, market):
    seller, buyer, vehicle = market

    r = buy(client, buyer, seller.id, vehicle.id, 15)

    assert r.status_code == 201
    assert shares(seller.id, vehicle.id) == 25
    assert shares(buyer.id, vehicle.id) == 15


def test_does_not_touch_broker_inventory(client, market):
    seller, buyer, vehicle = market

    buy(client, buyer, seller.id, vehicle.id, 15)

    assert available(vehicle.id) == 60


def test_logs_transfer_priced_at_current_share_value(client, market):
    seller, buyer, vehicle = market
    set_share_value(vehicle.id, 9)

    r = buy(client, buyer, seller.id, vehicle.id, 15)

    tx = transactions()[-1]
    assert (tx.from_user_id, tx.to_user_id, tx.vehicle_id, tx.amount, tx.total_value) == (
        seller.id, buyer.id, vehicle.id, 15, 135
    )
    body = r.json()
    assert body["id"] == tx.id
    assert body["from_user_id"] == seller.id
    assert body["to_user_id"] == buyer.id
    assert body["total_value"] == 135
    assert body["vehicle"]["id"] == vehicle.id


def test_past_transaction_values_are_not_repriced(client, market):
    """total_value records the price at trade time; later repricing must not rewrite history."""
    seller, buyer, vehicle = market
    buy(client, buyer, seller.id, vehicle.id, 10)

    set_share_value(vehicle.id, 1000)

    assert [t.total_value for t in transactions()] == [200, 50]


def test_seller_can_sell_entire_holding(client, market):
    seller, buyer, vehicle = market

    assert buy(client, buyer, seller.id, vehicle.id, 40).status_code == 201
    assert shares(seller.id, vehicle.id) == 0
    assert shares(buyer.id, vehicle.id) == 40


def test_shares_can_flow_back_and_forth(client, market):
    seller, buyer, vehicle = market

    assert buy(client, buyer, seller.id, vehicle.id, 40).status_code == 201
    assert buy(client, seller, buyer.id, vehicle.id, 25).status_code == 201

    assert shares(seller.id, vehicle.id) == 25
    assert shares(buyer.id, vehicle.id) == 15


def test_buying_more_than_seller_owns_is_rejected_without_side_effects(client, market):
    seller, buyer, vehicle = market
    before = snapshot()

    r = buy(client, buyer, seller.id, vehicle.id, 41)

    assert r.status_code == 409
    assert "40" in r.json()["detail"]
    assert snapshot() == before


def test_seller_without_holding_is_rejected_without_side_effects(client, make, market):
    _, buyer, vehicle = market
    stranger = make.user()
    before = snapshot()

    r = buy(client, buyer, stranger.id, vehicle.id, 1)

    assert r.status_code == 409
    assert snapshot() == before


def test_seller_who_sold_out_is_rejected(client, make, market):
    seller, buyer, vehicle = market
    buy(client, buyer, seller.id, vehicle.id, 40)
    latecomer = make.user()
    before = snapshot()

    r = buy(client, latecomer, seller.id, vehicle.id, 1)

    assert r.status_code == 409
    assert snapshot() == before


def test_seller_holding_in_another_vehicle_does_not_count(client, make, market):
    seller, buyer, _ = market
    other = make.vehicle()
    before = snapshot()

    r = buy(client, buyer, seller.id, other.id, 1)

    assert r.status_code == 409
    assert snapshot() == before


def test_cannot_buy_from_yourself(client, market):
    seller, _, vehicle = market
    before = snapshot()

    r = buy(client, seller, seller.id, vehicle.id, 1)

    assert r.status_code == 400
    assert snapshot() == before


def test_unknown_seller_is_404_without_side_effects(client, market):
    _, buyer, vehicle = market
    before = snapshot()

    r = buy(client, buyer, 999, vehicle.id, 1)

    assert r.status_code == 404
    assert snapshot() == before


def test_unknown_vehicle_is_404_without_side_effects(client, market):
    seller, buyer, _ = market
    before = snapshot()

    r = buy(client, buyer, seller.id, 999, 1)

    assert r.status_code == 404
    assert snapshot() == before


@pytest.mark.parametrize("field", ["from_user_id", "vehicle_id"])
def test_id_beyond_integer_range_is_404_not_a_server_error(client, market, field):
    seller, buyer, vehicle = market
    body = {"vehicle_id": vehicle.id, "from_user_id": seller.id, "shares": 1, field: 2**40}

    r = client.post("/purchases/user", json=body, auth=auth(buyer))

    assert r.status_code == 404


def test_share_count_beyond_integer_range_is_409_not_a_server_error(client, market):
    seller, buyer, vehicle = market
    before = snapshot()

    r = buy(client, buyer, seller.id, vehicle.id, 2**40)

    assert r.status_code == 409
    assert snapshot() == before


@pytest.mark.parametrize("n", [0, -1])
def test_non_positive_share_count_is_rejected(client, market, n):
    seller, buyer, vehicle = market
    before = snapshot()

    r = buy(client, buyer, seller.id, vehicle.id, n)

    assert r.status_code == 422
    assert snapshot() == before


def test_transfer_only_touches_buyer_and_seller_in_that_vehicle(client, make, market):
    seller, buyer, vehicle = market
    bystander = make.user()
    other = make.vehicle()
    make.buy(bystander, vehicle, 10)
    make.buy(seller, other, 10)

    buy(client, buyer, seller.id, vehicle.id, 5)

    assert shares(bystander.id, vehicle.id) == 10
    assert shares(seller.id, other.id) == 10
    assert shares(buyer.id, other.id) is None


def test_function_rejects_non_positive_shares_with_400(market):
    from fastapi import HTTPException
    from sqlmodel import Session

    from models import engine
    from transactions import purchase_from_user

    seller, buyer, vehicle = market
    with Session(engine) as session, pytest.raises(HTTPException) as e:
        purchase_from_user(session, buyer, seller.id, vehicle.id, -3)
    assert e.value.status_code == 400
