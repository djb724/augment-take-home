# augment-take-home

## Database migrations

Migrations are managed with [Alembic](https://alembic.sqlalchemy.org/) in `migrations/`.
The container runs `scripts/migrate.sh` (`alembic upgrade head`) on every start, before the API starts.

After changing `src/models.py`, generate a new revision with the database running:

```sh
uv run alembic revision --autogenerate -m "describe the change"
```

Review the generated file in `migrations/versions/`, then restart the container (or run `scripts/migrate.sh` locally) to apply it.
