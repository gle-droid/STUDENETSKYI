"""chat days: the numbers of every chat by days, for .recap

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-28 23:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import app.database.models

revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "chat_days",
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("chat_id", sa.BigInteger(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("numbers", app.database.models.JSONObject(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "chat_id", "day"),
    )
    op.create_index("ix_chat_days_day", "chat_days", ["day"])


def downgrade() -> None:
    op.drop_index("ix_chat_days_day", table_name="chat_days")
    op.drop_table("chat_days")
