"""add whatsapp_sessions and refresh_tokens tables

Revision ID: c2f9a4b81e10
Revises: a91cee7391fa
Create Date: 2026-12-20 20:32:00.000000
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c2f9a4b81e10"
down_revision: Union[str, Sequence[str], None] = "a91cee7391fa"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "whatsapp_sessions" not in existing_tables:
        op.create_table(
            "whatsapp_sessions",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("phone", sa.String(length=30), nullable=False),
            sa.Column("system", sa.String(length=20), server_default="bravo", nullable=False),
            sa.Column("contact_name", sa.String(length=120), nullable=True),
            sa.Column("stage", sa.String(length=30), server_default="menu", nullable=False),
            sa.Column("draft_data", sa.JSON(), nullable=False),
            sa.Column("paused_until", sa.DateTime(timezone=True), nullable=True),
            sa.Column("last_order_number", sa.String(length=20), nullable=True),
            sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("phone", "system", name="uq_whatsapp_session_phone_system"),
        )
        op.create_index("ix_whatsapp_sessions_phone", "whatsapp_sessions", ["phone"], unique=False)
        op.create_index("ix_whatsapp_sessions_system", "whatsapp_sessions", ["system"], unique=False)

    if "refresh_tokens" not in existing_tables:
        op.create_table(
            "refresh_tokens",
            sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("jti", sa.String(length=64), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("jti"),
        )
        op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"], unique=False)
        op.create_index("ix_refresh_tokens_jti", "refresh_tokens", ["jti"], unique=True)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "refresh_tokens" in existing_tables:
        op.drop_table("refresh_tokens")
    if "whatsapp_sessions" in existing_tables:
        op.drop_table("whatsapp_sessions")
