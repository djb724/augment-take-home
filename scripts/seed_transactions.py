"""
Generate sample trading history on top of freshly seeded data (see src/seed.py).

Usage (DATABASE_URL selects the database), right after scripts/seed.py:

    uv run python scripts/seed_transactions.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from seed import BROKER_PURCHASES, USER_PURCHASES, seed_transactions  # noqa: E402

if __name__ == "__main__":
    seed_transactions()
    print(
        f"Ran {BROKER_PURCHASES} broker purchases and {USER_PURCHASES} user-to-user purchases."
    )
