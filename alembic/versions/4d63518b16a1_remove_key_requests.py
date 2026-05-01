"""remove_key_requests

Revision ID: 4d63518b16a1
Revises: eda3599d37d8
Create Date: 2026-05-01 19:11:11.720524

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = '4d63518b16a1'
down_revision: Union[str, Sequence[str], None] = 'eda3599d37d8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_column('api_key_requests', 'description')
    op.drop_column('api_key_requests', 'rejected_at')
    op.drop_column('api_key_requests', 'retrieved_at')
    op.drop_column('api_key_requests', 'approved_at')

    op.execute("ALTER TABLE api_key_requests ALTER COLUMN status TYPE VARCHAR(20)")
    op.execute("""
        UPDATE api_key_requests SET status = CASE
            WHEN status IN ('pending', 'approved') THEN 'active'
            WHEN status = 'cancelled' THEN 'cancelled'
            WHEN status = 'revoked' THEN 'revoked'
            ELSE 'active'
        END
    """)
    op.execute("DROP TYPE apikeystatus")
    op.execute("CREATE TYPE apikeystatus AS ENUM ('active', 'cancelled', 'revoked')")
    op.execute(
        "ALTER TABLE api_key_requests ALTER COLUMN status TYPE apikeystatus USING status::apikeystatus"
    )
    op.execute("ALTER TABLE api_key_requests ALTER COLUMN status SET DEFAULT 'active'")


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("ALTER TABLE api_key_requests ALTER COLUMN status TYPE VARCHAR(20)")
    op.execute("""
        UPDATE api_key_requests SET status = CASE
            WHEN status = 'active' THEN 'approved'
            WHEN status = 'cancelled' THEN 'cancelled'
            WHEN status = 'revoked' THEN 'revoked'
            ELSE 'pending'
        END
    """)
    op.execute("DROP TYPE apikeystatus")
    op.execute(
        "CREATE TYPE apikeystatus AS ENUM ('pending', 'approved', 'rejected', 'revoked', 'cancelled')"
    )
    op.execute(
        "ALTER TABLE api_key_requests ALTER COLUMN status TYPE apikeystatus USING status::apikeystatus"
    )
    op.execute("ALTER TABLE api_key_requests ALTER COLUMN status SET DEFAULT 'pending'")

    op.add_column('api_key_requests', sa.Column('approved_at', postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=True))
    op.add_column('api_key_requests', sa.Column('retrieved_at', postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=True))
    op.add_column('api_key_requests', sa.Column('rejected_at', postgresql.TIMESTAMP(timezone=True), autoincrement=False, nullable=True))
    op.add_column('api_key_requests', sa.Column('description', sa.VARCHAR(length=500), autoincrement=False, nullable=True))