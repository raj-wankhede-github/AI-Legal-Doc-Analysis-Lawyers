"""The morning-of-the-hearing reminder and each firm's reminder times (follow-up FU-51, India profile).

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-16

The owner, 2026-11-16: "yes also need morning of the hearing reminder and also reminder per firm for the admin."
Adds five columns (``services/hearing_reminders.py``):

* ``firms.hearing_reminder_hour`` (integer, null): the firm's local hour of the reminder the evening before;
  ``NULL`` is the deployment default (``VERDICTUM_HEARING_REMINDER_HOUR``, 18).
* ``firms.hearing_morning_reminder_hour`` (integer, null): the firm's local hour of the reminder on the morning of
  the day; ``NULL`` is the deployment default (``VERDICTUM_HEARING_MORNING_REMINDER_HOUR``, 8).
* ``firms.hearing_morning_reminders`` (boolean, ``NOT NULL DEFAULT true``): whether the firm sends the morning
  reminder at all.
* ``hearings.morning_reminder_queued_at`` (timestamptz, null): the morning reminder's claim, like
  ``reminder_queued_at`` for the evening one; moving a hearing clears both.
* ``users.hearing_reminders_morning`` (boolean, ``NOT NULL DEFAULT true``): the user gets the morning reminder
  (``users.hearing_reminders`` keeps meaning the evening one).

The hours' bounds (evening 14 to 22, morning 5 to 11) are checked by the application
(``services/admin/hearing_reminders.py``), not by the database, so that changing them needs no migration.
Existing firms and users get the defaults: every firm keeps its evening hour and gains the morning reminder at
08:00, every user who gets the evening reminder gets the morning one too. Existing hearings get ``NULL``, so the
hearings of the day the migration runs that have not started are reminded at the next pass from the morning hour.

No new table, so no RLS, policy or grant change: ``firms`` and ``users`` are RLS-exempt by design, ``hearings``
keeps its ``tenant_isolation`` policy of revision 0007, and the table-level grants cover the new columns.

Downgrade drops the five columns: the firms' hours and the morning choices are lost, and only the evening reminder
remains, at the deployment's hour.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("firms") as batch:
        batch.add_column(sa.Column("hearing_reminder_hour", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("hearing_morning_reminder_hour", sa.Integer(), nullable=True))
        batch.add_column(
            sa.Column("hearing_morning_reminders", sa.Boolean(), server_default=sa.true(), nullable=False)
        )
    with op.batch_alter_table("hearings") as batch:
        batch.add_column(sa.Column("morning_reminder_queued_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column("hearing_reminders_morning", sa.Boolean(), server_default=sa.true(), nullable=False)
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("hearing_reminders_morning")
    with op.batch_alter_table("hearings") as batch:
        batch.drop_column("morning_reminder_queued_at")
    with op.batch_alter_table("firms") as batch:
        batch.drop_column("hearing_morning_reminders")
        batch.drop_column("hearing_morning_reminder_hour")
        batch.drop_column("hearing_reminder_hour")
