"""The current user's portfolio: GET /holdings."""

import pytest

from helpers import auth, set_share_value


def holdings(client, user, **params):
    r = client.get("/holdings", params=params, auth=auth(user))
    assert r.status_code == 200, r.text
    return r.json()


def sell(make, seller, buyer, vehicle, n):
    from sqlmodel import Session

    from models import engine
    from transactions import purchase_from_user

    with Session(engine) as session:
        purchase_from_user(session, buyer, seller.id, vehicle.id, n)


def test_empty_portfolio(client, make):
    user = make.user()

    assert holdings(client, user) == {"items": [], "total": 0, "total_value": 0}


def test_lists_each_holding_with_its_vehicle(client, make):
    user = make.user()
    a = make.vehicle(share_value=3)
    b = make.vehicle(share_value=11)
    make.buy(user, a, 10)
    make.buy(user, b, 4)

    page = holdings(client, user)

    assert [(h["vehicle_id"], h["shares"], h["user_id"]) for h in page["items"]] == [
        (a.id, 10, user.id),
        (b.id, 4, user.id),
    ]
    for h in page["items"]:
        assert h["vehicle"]["id"] == h["vehicle_id"]
    assert page["total"] == 2


def test_total_value_is_sum_of_shares_times_current_share_value(client, make):
    user = make.user()
    a = make.vehicle(share_value=3)
    b = make.vehicle(share_value=11)
    make.buy(user, a, 10)
    make.buy(user, b, 4)

    assert holdings(client, user)["total_value"] == 10 * 3 + 4 * 11


def test_total_value_follows_repricing(client, make):
    """Holdings are valued at today's price, unlike transactions, which keep the trade price."""
    user = make.user()
    vehicle = make.vehicle(share_value=3)
    make.buy(user, vehicle, 10)

    set_share_value(vehicle.id, 8)

    page = holdings(client, user)
    assert page["total_value"] == 80
    assert page["items"][0]["vehicle"]["share_value"] == 8


def test_only_shows_the_callers_holdings(client, make):
    me, other = make.user(), make.user()
    mine, theirs = make.vehicle(), make.vehicle()
    make.buy(me, mine, 5)
    make.buy(other, mine, 7)
    make.buy(other, theirs, 9)

    page = holdings(client, me)

    assert [(h["vehicle_id"], h["shares"]) for h in page["items"]] == [(mine.id, 5)]
    assert page["total"] == 1
    assert page["total_value"] == 5 * 10


def test_holding_sold_to_zero_disappears(client, make):
    seller, buyer = make.user(), make.user()
    kept, sold = make.vehicle(), make.vehicle()
    make.buy(seller, kept, 5)
    make.buy(seller, sold, 5)

    sell(make, seller, buyer, sold, 5)

    page = holdings(client, seller)
    assert [h["vehicle_id"] for h in page["items"]] == [kept.id]
    assert page["total"] == 1
    assert page["total_value"] == 50


def test_reflects_purchases_immediately(client, make):
    user = make.user()
    vehicle = make.vehicle()

    client.post("/purchases/broker", json={"vehicle_id": vehicle.id, "shares": 3}, auth=auth(user))

    assert holdings(client, user)["items"][0]["shares"] == 3


@pytest.fixture
def portfolio(make):
    """A user holding 7 vehicles with distinct shares and prices."""
    user = make.user()
    vehicles = [make.vehicle(share_value=i + 1) for i in range(7)]
    for i, v in enumerate(vehicles):
        make.buy(user, v, i + 1)
    expected_value = sum((i + 1) * (i + 1) for i in range(7))
    return user, vehicles, expected_value


def test_pages_partition_the_holdings_in_vehicle_order(client, portfolio):
    user, vehicles, _ = portfolio

    seen = []
    for offset in range(0, 7, 3):
        seen += [h["vehicle_id"] for h in holdings(client, user, offset=offset, limit=3)["items"]]

    assert seen == [v.id for v in vehicles]


def test_totals_cover_all_pages_not_just_the_current_one(client, portfolio):
    user, _, expected_value = portfolio

    for offset in (0, 3, 6, 50):
        page = holdings(client, user, offset=offset, limit=3)
        assert page["total"] == 7
        assert page["total_value"] == expected_value


def test_offset_past_the_end_is_an_empty_page(client, portfolio):
    user, _, _ = portfolio

    assert holdings(client, user, offset=7)["items"] == []


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 101}, {"offset": -1}, {"offset": 2**63}])
def test_invalid_pagination_is_rejected(client, make, params):
    r = client.get("/holdings", params=params, auth=auth(make.user()))

    assert r.status_code == 422


def test_position_worth_more_than_int32_is_valued_correctly(client, make):
    """
    A position worth more than 2**31 - 1 is ordinary for a fund (e.g. 100k shares
    at 50k each). Its value must still be reported, not overflow.
    """
    user = make.user()
    vehicle = make.vehicle(total_shares=50_000, share_value=50_000)
    # Two purchases of 1.25e9 each: every trade fits in int32, only the position doesn't.
    make.buy(user, vehicle, 25_000)
    make.buy(user, vehicle, 25_000)

    assert holdings(client, user)["total_value"] == 50_000 * 50_000
