"""Each user's choice of the hearing reminder e-mails (follow-up FU-46, India profile).

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-16

Adds one boolean column, ``NOT NULL DEFAULT true``:

* ``users.hearing_reminders``: the user gets the e-mail the evening before a hearing of their cases
  (``services/hearing_reminders.py``). Existing users get true: everyone who was reminded before is reminded
  still, until they switch the e-mails off on *Account security*. In a firm without a hearing diary (Hungary)
  the column is never read.

No new table, so no RLS, policy or grant change: ``users`` is RLS-exempt by design (sign-in looks a user up
before the tenant is known; the application filters it by the caller's firm), and the table-level grants of
revision 0001 cover the new column.

Downgrade drops the column: the users' choices are lost, and every member is reminded again.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("hearing_reminders", sa.Boolean(), server_default=sa.true(), nullable=False))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("hearing_reminders")
