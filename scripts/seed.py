"""
Reset the database to a fresh set of sample data (see src/seed.py).

Usage (DATABASE_URL selects the database):

    uv run python scripts/seed.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sqlmodel import Session  # noqa: E402

from models import engine  # noqa: E402
from seed import PASSWORD, USER_COUNT, VEHICLE_COUNT, reseed  # noqa: E402

if __name__ == "__main__":
    with Session(engine) as session:
        reseed(session)
    print(
        f"Seeded {USER_COUNT} users (user1..user{USER_COUNT}@example.com, "
        f"password '{PASSWORD}') and {VEHICLE_COUNT} vehicles."
    )
