"""roles

Revision ID: f9615a4ed388
Revises: ed8537fa8c54
Create Date: 2026-04-25 19:27:08.882517

"""

from typing import Sequence, Union

from uuid6 import uuid7
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM

from settings import get_settings


# revision identifiers, used by Alembic.
revision: str = "f9615a4ed388"
down_revision: Union[str, Sequence[str], None] = "ed8537fa8c54"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    settings = get_settings()
    ENUM("admin", "user", name="userrole").create(op.get_bind())

    op.add_column(
        "users",
        sa.Column(
            "role",
            sa.Enum("admin", "user", name="userrole", create_type=False),
            nullable=False,
            server_default="user",
        ),
    )

    op.execute(
        sa.text(
            """
            INSERT INTO users (id, email, password_hash, role, email_verified_at, created_at, updated_at)
            VALUES (:id, :email, :password_hash, 'admin', now(), now(), now())
            ON CONFLICT (email) DO UPDATE SET role = 'admin', email_verified_at = COALESCE(users.email_verified_at, now())
            """
        ).bindparams(
            id=uuid7(),
            email=settings.default_admin_email,
            password_hash=settings.default_admin_password_hash,
        )
    )

    op.execute(
        sa.text(
            "UPDATE users SET email_verified_at = now() WHERE email_verified_at IS NULL AND role = 'admin'"
        )
    )


def downgrade() -> None:
    op.drop_column("users", "role")
    ENUM(name="userrole").drop(op.get_bind())
