"""add share_value to specialpurposevehicle

Revision ID: 5c7d9e1f2a4b
Revises: 8b2e4d6f1a3c
Create Date: 2026-12-08 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '5c7d9e1f2a4b'
down_revision: Union[str, Sequence[str], None] = '8b2e4d6f1a3c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Existing rows get a random value in [1, 50], matching the seed data.
    op.add_column(
        'specialpurposevehicle',
        sa.Column('share_value', sa.Integer(), nullable=True),
    )
    op.execute("UPDATE specialpurposevehicle SET share_value = floor(random() * 50)::int + 1")
    op.alter_column('specialpurposevehicle', 'share_value', nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('specialpurposevehicle', 'share_value')
