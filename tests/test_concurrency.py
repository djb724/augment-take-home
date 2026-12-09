"""
Purchases racing each other.

Most tests here hold a row lock from a separate connection, start several
purchases on threads, wait until every one of them is queued on a database lock,
then release. That reproduces the interleaving under test on every run instead
of hoping the threads happen to collide.
"""

import random
from concurrent.futures import ThreadPoolExecutor

from helpers import (
    available,
    outcome,
    row_locked,
    run_blocked_behind,
    shares,
    transactions,
    wait_for_lock_waiters,
)
from transactions import purchase_from_broker, purchase_from_user

VEHICLE_ROW = "SELECT id FROM specialpurposevehicle WHERE id = :vehicle_id"


def test_concurrent_broker_purchases_never_oversell(make):
    vehicle = make.vehicle(total_shares=10)
    buyers = [make.user() for _ in range(8)]

    results = run_blocked_behind(
        VEHICLE_ROW,
        [(purchase_from_broker, b, vehicle.id, 3) for b in buyers],
        vehicle_id=vehicle.id,
    )

    assert sorted(results, key=str) == [409] * 5 + ["ok"] * 3
    assert available(vehicle.id) == 1
    assert sum(shares(b.id, vehicle.id) or 0 for b in buyers) == 9


def test_concurrent_sales_never_oversell_the_seller(make):
    seller = make.user()
    vehicle = make.vehicle()
    make.buy(seller, vehicle, 10)
    buyers = [make.user() for _ in range(6)]

    results = run_blocked_behind(
        "SELECT id FROM holding WHERE user_id = :seller_id AND vehicle_id = :vehicle_id",
        [(purchase_from_user, b, seller.id, vehicle.id, 3) for b in buyers],
        seller_id=seller.id,
        vehicle_id=vehicle.id,
    )

    assert sorted(results, key=str) == [409] * 3 + ["ok"] * 3
    assert shares(seller.id, vehicle.id) == 1
    assert len([t for t in transactions() if t.from_user_id == seller.id]) == 3


def test_users_trading_with_each_other_simultaneously_do_not_deadlock(make):
    a, b = make.user(), make.user()
    vehicle = make.vehicle()
    make.buy(a, vehicle, 50)
    make.buy(b, vehicle, 50)

    for _ in range(10):
        results = run_blocked_behind(
            "SELECT id FROM holding WHERE vehicle_id = :vehicle_id",
            [
                (purchase_from_user, a, b.id, vehicle.id, 1),
                (purchase_from_user, b, a.id, vehicle.id, 1),
            ]
            * 2,
            vehicle_id=vehicle.id,
        )
        assert results == ["ok"] * 4

    assert (shares(a.id, vehicle.id), shares(b.id, vehicle.id)) == (50, 50)


def test_unrelated_trades_in_the_same_vehicle_run_in_parallel(make):
    """A trade between A and B, stuck waiting on A's holding, doesn't hold up C selling to D."""
    a, b, c, d = (make.user() for _ in range(4))
    vehicle = make.vehicle()
    make.buy(a, vehicle, 5)
    make.buy(c, vehicle, 5)

    with ThreadPoolExecutor(max_workers=2) as pool:
        with row_locked(
            "SELECT id FROM holding WHERE user_id = :a AND vehicle_id = :v", a=a.id, v=vehicle.id
        ):
            stuck = pool.submit(outcome, purchase_from_user, b, a.id, vehicle.id, 1)
            wait_for_lock_waiters(1)
            unrelated = pool.submit(outcome, purchase_from_user, d, c.id, vehicle.id, 1)
            assert unrelated.result(timeout=5) == "ok"
            assert not stuck.done()
        assert stuck.result(timeout=5) == "ok"

    assert (shares(a.id, vehicle.id), shares(b.id, vehicle.id)) == (4, 1)
    assert (shares(c.id, vehicle.id), shares(d.id, vehicle.id)) == (4, 1)


def test_sale_and_broker_purchase_by_the_same_holder_do_not_deadlock(make):
    """
    `holder` sells to `buyer` while also buying more of the same vehicle from the
    broker. Every holding row already exists. Both need the vehicle row and the
    holder's holding row; they must not each end up holding one and waiting for
    the other.
    """
    holder, buyer = make.user(), make.user()
    vehicle = make.vehicle()
    make.buy(holder, vehicle, 10)
    make.buy(buyer, vehicle, 1)

    results = run_blocked_behind(
        "SELECT id FROM holding WHERE user_id = :holder_id AND vehicle_id = :vehicle_id",
        [
            (purchase_from_user, buyer, holder.id, vehicle.id, 2),  # granted the lock first
            (purchase_from_broker, holder, vehicle.id, 3),
        ],
        holder_id=holder.id,
        vehicle_id=vehicle.id,
    )

    assert results == ["ok", "ok"]
    assert shares(holder.id, vehicle.id) == 11


def test_first_purchases_from_two_sellers_at_once_both_succeed(make):
    """
    A buyer with no holding in a vehicle buys from two sellers at the same time.
    Neither purchase finds a holding row to lock, so both try to create it.
    Both purchases are valid and must succeed.
    """
    buyer = make.user()  # lowest id: its (missing) holding is looked up first
    s1, s2 = make.user(), make.user()
    vehicle = make.vehicle()
    make.buy(s1, vehicle, 5)
    make.buy(s2, vehicle, 5)

    results = run_blocked_behind(
        "SELECT id FROM holding WHERE vehicle_id = :vehicle_id AND user_id IN (:s1, :s2)",
        [
            (purchase_from_user, buyer, s1.id, vehicle.id, 2),
            (purchase_from_user, buyer, s2.id, vehicle.id, 3),
        ],
        vehicle_id=vehicle.id,
        s1=s1.id,
        s2=s2.id,
    )

    assert results == ["ok", "ok"]
    assert shares(buyer.id, vehicle.id) == 5


def test_first_broker_and_user_purchases_at_once_both_succeed(make):
    """Same race as above, between a broker purchase and a user purchase."""
    buyer = make.user()
    seller = make.user()
    vehicle = make.vehicle()
    make.buy(seller, vehicle, 5)

    lock = (
        "SELECT 1 FROM specialpurposevehicle v, holding h "
        "WHERE v.id = :vehicle_id AND h.vehicle_id = :vehicle_id AND h.user_id = :seller_id"
    )
    results = run_blocked_behind(
        lock,
        [
            (purchase_from_broker, buyer, vehicle.id, 2),
            (purchase_from_user, buyer, seller.id, vehicle.id, 3),
        ],
        vehicle_id=vehicle.id,
        seller_id=seller.id,
    )

    assert results == ["ok", "ok"]
    assert shares(buyer.id, vehicle.id) == 5


def test_random_concurrent_trading_conserves_shares(make):
    """
    Many threads trading at random over a few users and vehicles. Every outcome
    must be a success or a clean rejection, and the ledger must stay consistent
    (checked after the test by the autouse invariant fixture).

    Every user starts with a holding row in every vehicle, so this test exercises
    the locking around existing rows; the races around creating a holding row are
    covered deterministically above.
    """
    rng = random.Random(1234)
    users = [make.user() for _ in range(4)]
    vehicles = [make.vehicle(total_shares=200) for _ in range(2)]
    for u in users:
        for v in vehicles:
            make.buy(u, v, 10)

    def trade(seed: int) -> list:
        r = random.Random(seed)
        results = []
        for _ in range(25):
            buyer = r.choice(users)
            vehicle = r.choice(vehicles)
            n = r.randint(1, 15)
            if r.random() < 0.3:
                results.append(outcome(purchase_from_broker, buyer, vehicle.id, n))
            else:
                seller = r.choice([u for u in users if u is not buyer])
                results.append(outcome(purchase_from_user, buyer, seller.id, vehicle.id, n))
        return results

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = [x for xs in pool.map(trade, [rng.random() for _ in range(8)]) for x in xs]

    assert set(results) <= {"ok", 409}, results
    assert results.count("ok") == len(transactions()) - len(users) * len(vehicles)
