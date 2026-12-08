"""drop transaction.modified_on

Transactions are immutable, so they have no modification timestamp.

Revision ID: 3f1a9c2b7e4d
Revises: d759e475d1cd
Create Date: 2026-12-08 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel


# revision identifiers, used by Alembic.
revision: str = '3f1a9c2b7e4d'
down_revision: Union[str, Sequence[str], None] = 'd759e475d1cd'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_column('transaction', 'modified_on')


def downgrade() -> None:
    """Downgrade schema."""
    op.add_column(
        'transaction',
        sa.Column(
            'modified_on',
            sqlmodel.sql.sqltypes.UTCDateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.alter_column('transaction', 'modified_on', server_default=None)
