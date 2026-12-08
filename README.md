# augment-take-home

## Setup

Requires Docker with Compose.

```sh
git clone https://github.com/djb724/augment-take-home.git
cd augment-take-home
```

## Run

```sh
docker compose up --build
```

The API is served at http://localhost:8000. All endpoints can be run from the docs page at http://localhost:8000/docs. Migrations run automatically on container start.

## Seed the database

In the docs page, run `POST /admin/seed`. This wipes all tables, then loads 50 users, 100 vehicles and random trading history.

Seeded users are `user1@example.com` through `user50@example.com`, password `password`.

You can impersonate any of these users by logging in as `user##@example.com` with password `password`.

## Create a test user

In the docs page, run `POST /signup` with a name, email and password.

Authenticated endpoints use HTTP Basic auth with the email and password: click **Authorize** in the docs page and enter them.

## Stack

- Python 3.12, FastAPI
- SQLModel / SQLAlchemy ORM, Alembic migrations
- PostgreSQL 17
- uv, Docker Compose

## Database models

- **User**: name, unique email, password.
- **SpecialPurposeVehicle**: unique name, total shares, shares still available from the broker.
- **Holding**: shares a user owns in a vehicle; one row per (user, vehicle).
- **Transaction**: immutable log of share transfers: from user (null for broker purchases), to user, vehicle, amount.

All tables have `id` and `created_on`; every table except `transaction` also has `modified_on`.

## Tests

With the database running (`docker compose up db`):

```sh
uv run pytest
```

Tests use a separate `app_test` database on the same server (override with `TEST_DATABASE_URL`), created and migrated automatically.

## Database migrations

Migrations are managed with [Alembic](https://alembic.sqlalchemy.org/) in `migrations/`.
The container runs `scripts/migrate.sh` (`alembic upgrade head`) on every start, before the API starts.

After changing `src/models.py`, generate a new revision with the database running:

```sh
uv run alembic revision --autogenerate -m "describe the change"
```

Review the generated file in `migrations/versions/`, then restart the container (or run `scripts/migrate.sh` locally) to apply it.
