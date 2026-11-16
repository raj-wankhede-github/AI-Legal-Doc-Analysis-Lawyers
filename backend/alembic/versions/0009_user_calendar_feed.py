"""The private calendar subscription link of a user (follow-up FU-48, India profile).

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-16

Adds three nullable columns to ``users`` (``services/hearing_feed.py``):

* ``calendar_feed_token_hash``: the SHA-256 (hex) of the secret token of the user's subscription link
  ``/api/calendar/<token>.ics``, unique (``uq_users_calendar_feed_token_hash``). The token itself is never
  stored; ``NULL`` means the user has no link.
* ``calendar_feed_created_at``: when the current link was made.
* ``calendar_feed_used_at``: when a calendar last fetched it.

Existing users get ``NULL``: nobody has a link until they make one. No new table, so no RLS, policy or grant
change: ``users`` is RLS-exempt by design (the feed, like sign-in, finds the user before the tenant is known
and then scopes the session to the user's firm), and the table-level grants of revision 0001 cover the new
columns.

Downgrade drops the constraint and the columns: every subscription link stops working (its URL answers 404).
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UNIQUE = "uq_users_calendar_feed_token_hash"


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("calendar_feed_token_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("calendar_feed_created_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("calendar_feed_used_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_unique_constraint(UNIQUE, ["calendar_feed_token_hash"])


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint(UNIQUE, type_="unique")
        batch.drop_column("calendar_feed_used_at")
        batch.drop_column("calendar_feed_created_at")
        batch.drop_column("calendar_feed_token_hash")
