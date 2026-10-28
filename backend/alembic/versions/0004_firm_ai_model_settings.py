"""Firm AI model settings: the Claude model and effort per AI feature chosen by a firm administrator.

Revision ID: 0004
Revises: 0003
Create Date: 2026-10-28

Adds the nullable JSON column ``firms.ai_model_settings`` (JSONB on PostgreSQL), for example
``{"qa": {"model": "claude-sonnet-5-5", "effort": "medium"}}``. Existing firms get NULL: every feature keeps
running on the deployment default, exactly as before. The application validates the content
(``verdictum.ai.model_choice``); the database stores it as given. No new table, so no RLS, policy or grant
change: ``firms`` is RLS-exempt by design (the application filters it by the caller's firm) and the
table-level grants of revision 0001 cover the new column.

Downgrade drops the column (the firms' choices are lost and every feature runs on the deployment default).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("firms") as batch:
        batch.add_column(
            sa.Column(
                "ai_model_settings",
                sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
                nullable=True,
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("firms") as batch:
        batch.drop_column("ai_model_settings")
