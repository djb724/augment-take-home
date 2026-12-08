"""widen transaction.total_value to bigint

amount * share_value can exceed the int4 range.

Revision ID: c4f7a9b1d3e5
Revises: a3e6b8c0d2f4
Create Date: 2026-12-08 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4f7a9b1d3e5'
down_revision: Union[str, Sequence[str], None] = 'a3e6b8c0d2f4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column(
        'transaction', 'total_value', existing_type=sa.Integer(), type_=sa.BigInteger()
    )


def downgrade() -> None:
    """Downgrade schema."""
    # Fails if any row has a value outside the int4 range.
    op.alter_column(
        'transaction', 'total_value', existing_type=sa.BigInteger(), type_=sa.Integer()
    )
