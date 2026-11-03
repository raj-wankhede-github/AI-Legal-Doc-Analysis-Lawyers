"""Batch drafting: the firm setting and the batch flag of AI usage rows (follow-up FU-8).

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-03

Adds two boolean columns, both ``NOT NULL DEFAULT false``:

* ``firms.ai_batch_drafting``: a firm administrator lets draft generation use the Message Batches API (half
  price, results usually within an hour, at most 24 hours). Existing firms get false: drafting stays as before.
* ``ai_usage.batch``: the call ran through the Message Batches API, so its ``cost_usd`` is half the normal
  price. Existing rows get false, which is what they were.

No new table, so no RLS, policy or grant change: ``firms`` is RLS-exempt by design (the application filters it
by the caller's firm), ``ai_usage`` keeps its ``tenant_isolation`` policy of revision 0001, which covers every
column, and the table-level grants of revision 0001 cover the new columns.

Downgrade drops both columns: the firms' batch setting is lost (drafting runs on the normal API) and the usage
rows keep their recorded (halved) cost without the flag.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | Sequence[str] | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("firms") as batch:
        batch.add_column(
            sa.Column("ai_batch_drafting", sa.Boolean(), server_default=sa.false(), nullable=False)
        )
    with op.batch_alter_table("ai_usage") as batch:
        batch.add_column(sa.Column("batch", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("ai_usage") as batch:
        batch.drop_column("batch")
    with op.batch_alter_table("firms") as batch:
        batch.drop_column("ai_batch_drafting")
