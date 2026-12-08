"""Account creation: POST /signup."""

import pytest
from sqlmodel import Session, func, select

from models import User, engine

BODY = {"name": "Ada", "email": "ada@test.example", "password": "secret"}


def user_count() -> int:
    with Session(engine) as session:
        return session.exec(select(func.count()).select_from(User)).one()


def test_creates_a_user_without_echoing_the_password(client):
    r = client.post("/signup", json=BODY)

    assert r.status_code == 201
    body = r.json()
    assert (body["name"], body["email"]) == ("Ada", "ada@test.example")
    assert "password" not in body
    assert user_count() == 1


def test_new_user_starts_with_an_empty_portfolio_and_history(client):
    client.post("/signup", json=BODY)
    creds = (BODY["email"], BODY["password"])

    assert client.get("/holdings", auth=creds).json() == {"items": [], "total": 0, "total_value": 0}
    assert client.get("/transactions", auth=creds).json() == {"items": [], "total": 0}


def test_duplicate_email_is_409_and_creates_nothing(client):
    client.post("/signup", json=BODY)

    r = client.post("/signup", json={**BODY, "name": "Impostor"})

    assert r.status_code == 409
    assert user_count() == 1


@pytest.mark.parametrize(
    "override",
    [{"email": "not-an-email"}, {"name": ""}, {"password": ""}, {"email": None}],
)
def test_invalid_signup_is_rejected(client, override):
    r = client.post("/signup", json={**BODY, **override})

    assert r.status_code == 422
    assert user_count() == 0
