"""
The consistency properties every reachable database state must satisfy.

assert_consistent() runs after every test (see conftest.clean_and_check) and
after every step of the stateful test, so any operation that leaves the ledger
inconsistent fails whichever test performed it.
"""

from sqlalchemy import text
from sqlmodel import Session


def _rows(session: Session, sql: str) -> list:
    return list(session.exec(text(sql)).all())


def assert_consistent(session: Session) -> None:
    problems: list[str] = []

    def check(name: str, sql: str) -> None:
        rows = _rows(session, sql)
        if rows:
            problems.append(f"{name}: {rows[:5]}{' ...' if len(rows) > 5 else ''}")

    # I1: the broker's inventory is within [0, total_shares].
    check(
        "vehicle available_shares out of range",
        "SELECT id, total_shares, available_shares FROM specialpurposevehicle "
        "WHERE available_shares < 0 OR available_shares > total_shares",
    )

    # I2: no holding is negative.
    check("negative holding", "SELECT id, user_id, vehicle_id, shares FROM holding WHERE shares < 0")

    # I3: conservation of shares. Every share of a vehicle is either still with the
    # broker or held by exactly one user.
    check(
        "shares not conserved (available + held != total)",
        """
        SELECT v.id, v.total_shares, v.available_shares, COALESCE(SUM(h.shares), 0) AS held
        FROM specialpurposevehicle v LEFT JOIN holding h ON h.vehicle_id = v.id
        GROUP BY v.id
        HAVING v.available_shares + COALESCE(SUM(h.shares), 0) != v.total_shares
        """,
    )

    # I4: shares sold by the broker are exactly the broker purchases in the log.
    check(
        "broker inventory does not match broker purchases in the log",
        """
        SELECT v.id, v.total_shares - v.available_shares AS sold, COALESCE(SUM(t.amount), 0) AS logged
        FROM specialpurposevehicle v
        LEFT JOIN "transaction" t ON t.vehicle_id = v.id AND t.from_user_id IS NULL
        GROUP BY v.id
        HAVING v.total_shares - v.available_shares != COALESCE(SUM(t.amount), 0)
        """,
    )

    # I5: every holding is exactly what the transaction log says it should be:
    # shares received minus shares sent. And there is no ledger balance without a row.
    check(
        "holding does not reconcile with the transaction log",
        """
        WITH flows AS (
            SELECT to_user_id AS user_id, vehicle_id, amount FROM "transaction"
            UNION ALL
            SELECT from_user_id, vehicle_id, -amount FROM "transaction"
            WHERE from_user_id IS NOT NULL
        ),
        ledger AS (
            SELECT user_id, vehicle_id, SUM(amount) AS shares FROM flows
            GROUP BY user_id, vehicle_id
        )
        SELECT COALESCE(h.user_id, l.user_id), COALESCE(h.vehicle_id, l.vehicle_id),
               h.shares AS held, l.shares AS logged
        FROM holding h FULL OUTER JOIN ledger l
          ON l.user_id = h.user_id AND l.vehicle_id = h.vehicle_id
        WHERE COALESCE(h.shares, 0) != COALESCE(l.shares, 0)
        """,
    )

    # I6: one holding row per (user, vehicle).
    check(
        "duplicate holding rows",
        "SELECT user_id, vehicle_id, COUNT(*) FROM holding "
        "GROUP BY user_id, vehicle_id HAVING COUNT(*) > 1",
    )

    # I7: every logged transfer moves a positive number of shares between two
    # different parties, with a non-negative value.
    check(
        "malformed transaction",
        'SELECT id, from_user_id, to_user_id, amount, total_value FROM "transaction" '
        "WHERE amount <= 0 OR total_value < 0 OR from_user_id = to_user_id",
    )

    assert not problems, "Ledger inconsistent:\n  " + "\n  ".join(problems)
