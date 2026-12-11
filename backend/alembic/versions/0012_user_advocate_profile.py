"""The advocate's own details for court papers (India profile, DRT drafting templates).

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-11

The DRT drafting templates the owner asked for on 2026-12-10 (Vakil Patra, praecipe, service affidavit,
docket …) print the advocate's name, designation, Bar Council enrolment number, phone, e-mail and office
address. Adds one nullable JSON column (JSONB on PostgreSQL):

* ``users.advocate_profile``: ``{"name", "designation", "enrolment_no", "phone", "email", "office_address"}``,
  each a string or absent (``services/advocate_profile.py`` validates and normalises it). ``NULL`` means the user
  has not filled it in; the fixed-text placeholders ``{{advocate.…}}`` then become missing-data markers.

No new table, so no RLS, policy or grant change: ``users`` is RLS-exempt by design and the table-level grants
cover the new column. Existing users get ``NULL``.

Downgrade drops the column: every user's advocate details are lost.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(
            sa.Column(
                "advocate_profile",
                sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
                nullable=True,
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("advocate_profile")
