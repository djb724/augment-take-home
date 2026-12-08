"""add total_value to transaction

Revision ID: a3e6b8c0d2f4
Revises: 5c7d9e1f2a4b
Create Date: 2026-12-08 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a3e6b8c0d2f4'
down_revision: Union[str, Sequence[str], None] = '5c7d9e1f2a4b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Existing rows are backfilled at the vehicle's current share_value, the only
    # price on record for them.
    op.add_column('transaction', sa.Column('total_value', sa.Integer(), nullable=True))
    op.execute(
        'UPDATE "transaction" t SET total_value = t.amount * v.share_value '
        'FROM specialpurposevehicle v WHERE v.id = t.vehicle_id'
    )
    op.alter_column('transaction', 'total_value', nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('transaction', 'total_value')
