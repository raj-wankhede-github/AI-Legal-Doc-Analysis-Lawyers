"""Each user's own calendar of hearings: the cases they added (follow-up FU-50, India profile).

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-16

Adds one boolean column, ``NOT NULL DEFAULT false``:

* ``case_members.in_calendar``: the member put the case into their own calendar. The Calendar page, the
  ``.ics`` file of upcoming hearings, the calendar subscription link and the hearing reminder e-mails of a user
  hold the hearings of these cases only (``services/hearings.calendar_hearings``). Adding a hearing puts its
  case into the calendar of the member who added it; any member can add or remove a case on its Hearings tab.
  The flag belongs to the membership, so leaving a case drops it. In a firm without a hearing diary (Hungary)
  the column is never set.

Backfill: true for each membership whose user added a hearing of that case (``hearings.created_by_id``), so
whoever kept a case's diary keeps seeing it. Every other member starts with an empty calendar for that case
and adds it if they want it. ``case_members`` and ``hearings`` are under Row-Level Security with ``FORCE``,
which binds the table owner who runs the migration as well; on PostgreSQL the backfill therefore runs one
firm at a time inside one ``DO`` block, with ``app.firm_id`` set for the transaction (``set_config(…, true)``)
and cleared at the end, so it goes through the ``tenant_isolation`` policies instead of around them.

No new table, so no RLS, policy or grant change: the ``tenant_isolation`` policy and the table-level grants of
``case_members`` (revision 0001) cover the new column.

Downgrade drops the column: every user's calendar choices are lost, and the personal views show the hearings
of all of a user's cases again.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# The memberships whose user added a hearing of the case (the same condition on both databases).
_ADDED_A_HEARING = (
    "EXISTS (SELECT 1 FROM hearings h WHERE h.firm_id = case_members.firm_id "
    "AND h.case_id = case_members.case_id AND h.created_by_id = case_members.user_id)"
)
# PostgreSQL: one firm at a time under its own tenant (``FORCE ROW LEVEL SECURITY``, see the module docstring).
BACKFILL_POSTGRES = (
    "DO $backfill$\n"
    "DECLARE\n"
    "    firm uuid;\n"
    "BEGIN\n"
    "    FOR firm IN SELECT id FROM firms LOOP\n"
    "        PERFORM set_config('app.firm_id', firm::text, true);\n"
    "        UPDATE case_members SET in_calendar = true\n"
    f"        WHERE case_members.firm_id = firm AND {_ADDED_A_HEARING};\n"
    "    END LOOP;\n"
    "    PERFORM set_config('app.firm_id', '', true);\n"
    "END\n"
    "$backfill$"
)
BACKFILL_SQLITE = f"UPDATE case_members SET in_calendar = 1 WHERE {_ADDED_A_HEARING}"  # noqa: S608 - fixed SQL


def upgrade() -> None:
    with op.batch_alter_table("case_members") as batch:
        batch.add_column(sa.Column("in_calendar", sa.Boolean(), server_default=sa.false(), nullable=False))
    if op.get_context().dialect.name == "postgresql":
        op.execute(BACKFILL_POSTGRES)
    else:
        op.execute(BACKFILL_SQLITE)


def downgrade() -> None:
    with op.batch_alter_table("case_members") as batch:
        batch.drop_column("in_calendar")
