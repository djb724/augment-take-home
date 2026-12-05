#!/bin/sh
# Apply all pending database migrations (DATABASE_URL selects the database).
set -eu
cd "$(dirname "$0")/.."
exec alembic upgrade head
