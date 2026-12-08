"""rename ownership table to holding

Revision ID: 8b2e4d6f1a3c
Revises: 3f1a9c2b7e4d
Create Date: 2026-12-08 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = '8b2e4d6f1a3c'
down_revision: Union[str, Sequence[str], None] = '3f1a9c2b7e4d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _rename(old: str, new: str) -> None:
    op.rename_table(old, new)
    # Keep constraint, index and sequence names in step with the table name.
    for suffix in ('pkey', 'user_id_fkey', 'vehicle_id_fkey', 'user_id_vehicle_id_key'):
        op.execute(f'ALTER TABLE {new} RENAME CONSTRAINT {old}_{suffix} TO {new}_{suffix}')
    for col in ('user_id', 'vehicle_id'):
        op.execute(f'ALTER INDEX ix_{old}_{col} RENAME TO ix_{new}_{col}')
    op.execute(f'ALTER SEQUENCE {old}_id_seq RENAME TO {new}_id_seq')


def upgrade() -> None:
    """Upgrade schema."""
    _rename('ownership', 'holding')


def downgrade() -> None:
    """Downgrade schema."""
    _rename('holding', 'ownership')
