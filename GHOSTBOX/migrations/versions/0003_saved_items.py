"""saved items for .save

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-21 21:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.database.models

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "saved_items",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("chat_title", sa.String(length=256), nullable=False),
        sa.Column("author", sa.String(length=256), nullable=False),
        sa.Column("text", sa.Text(), nullable=True),
        sa.Column("media_type", sa.String(length=32), nullable=True),
        sa.Column("file_id", sa.String(length=256), nullable=True),
        sa.Column("tag", sa.String(length=32), nullable=True),
        sa.Column("message_date", app.database.models.UTCDateTime(timezone=True), nullable=False),
        sa.Column("created_at", app.database.models.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("saved_items", schema=None) as batch_op:
        batch_op.create_index("ix_saved_items_user_created", ["user_id", "created_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_saved_items_tag"), ["tag"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("saved_items", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_saved_items_tag"))
        batch_op.drop_index("ix_saved_items_user_created")
    op.drop_table("saved_items")
