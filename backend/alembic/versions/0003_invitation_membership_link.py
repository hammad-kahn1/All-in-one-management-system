"""Bind pending organization invitations to their membership.

Revision ID: 0003_invitation_membership_link
Revises: 0002_auth_sessions
Create Date: 2026-12-03
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_invitation_membership_link"
down_revision: Union[str, None] = "0002_auth_sessions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "email_verification_tokens",
        sa.Column("membership_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_email_verification_tokens_membership_id_memberships",
        "email_verification_tokens",
        "memberships",
        ["membership_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index(
        "ix_email_verification_membership_expires",
        "email_verification_tokens",
        ["membership_id", "expires_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_email_verification_membership_expires",
        table_name="email_verification_tokens",
    )
    op.drop_constraint(
        "fk_email_verification_tokens_membership_id_memberships",
        "email_verification_tokens",
        type_="foreignkey",
    )
    op.drop_column("email_verification_tokens", "membership_id")
