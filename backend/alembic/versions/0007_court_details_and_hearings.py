"""Court details of a case and the hearing diary (India profile; the owner's decision of 2026-11-16).

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-16

Adds seven nullable columns to ``cases``, typed by hand in firms of the India legal profile and empty elsewhere:
``court_name``, ``court_case_number``, ``cnr_number`` (the 16-character CNR of eCourts), ``judge_name``,
``court_hall``, ``filing_date`` and ``opposing_advocate``. Existing cases get ``NULL``: nothing changes for them.
``cases`` keeps its ``tenant_isolation`` policy of revision 0001, which covers every column, and the table-level
grants of revision 0001 cover the new columns.

Adds the tenant table ``hearings``: one row per hearing of a case (day, optional time, purpose, outcome) and
``reminder_queued_at``, when the worker queued the e-mail reminder of the day before
(``services/hearing_reminders.py``). Deleting a case or firm deletes its hearings (``ON DELETE CASCADE``; the
case purge deletes them explicitly as well). The index ``(firm_id, hearing_date)`` serves the calendar and the
reminder query.

PostgreSQL: Row-Level Security ENABLE + FORCE with the ``tenant_isolation`` policy and SELECT/INSERT/UPDATE/
DELETE for the application role, exactly as revisions 0001 and 0005 do for their tenant tables (the role helpers
below repeat 0001's rules, because a migration never imports application code or another revision).

Downgrade revokes the grants, drops the policy and the table, then drops the seven case columns: the hearings and
court details are lost (their audit entries stay).
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

TABLE = "hearings"
APP_ROLE_ENV = "VERDICTUM_DB_APP_ROLE"
DEFAULT_APP_ROLE = "verdictum_app"
_ROLE_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_FORBIDDEN_ROLES = frozenset({"public", "none", "current_user", "current_role", "session_user", "user"})
TENANT = "NULLIF(current_setting('app.firm_id', true), '')::uuid"


def _is_postgres() -> bool:
    return op.get_context().dialect.name == "postgresql"


def _app_role() -> str:
    """Application role to grant to: ``config.attributes["app_role"]`` > ``-x app_role=`` > env > default."""
    role = context.config.attributes.get("app_role") if context.config is not None else None
    if not role:
        role = context.get_x_argument(as_dictionary=True).get("app_role")
    if not role:
        role = os.environ.get(APP_ROLE_ENV, "").strip() or DEFAULT_APP_ROLE
    role = str(role)
    if not _ROLE_RE.fullmatch(role) or role in _FORBIDDEN_ROLES or role.startswith("pg_"):
        raise ValueError(f"{APP_ROLE_ENV} must be a plain lowercase PostgreSQL role name, got {role!r}")
    return role


def _role_exists(role: str) -> bool | None:
    """True/False when connected; None in offline (--sql) mode."""
    if context.is_offline_mode():
        return None
    found = op.get_bind().execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": role})
    return found.scalar() is not None


def _if_role_exists(role: str, statement: str) -> str:
    # ``role`` passed _app_role() validation (lowercase identifier characters only, no reserved names), so it
    # is safe as both a string literal and an unquoted identifier; ``statement`` is fixed DDL of this module.
    return (
        "DO $grants$\n"  # noqa: S608 - fixed DDL + validated role name, see above
        "BEGIN\n"
        f"    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{role}') THEN\n"
        f"        {statement};\n"
        "    ELSE\n"
        f"        RAISE NOTICE 'role {role} does not exist; privileges unchanged';\n"
        "    END IF;\n"
        "END\n"
        "$grants$"
    )


CASE_COLUMNS: tuple[tuple[str, sa.types.TypeEngine[object]], ...] = (
    ("court_name", sa.String(length=300)),
    ("court_case_number", sa.String(length=100)),
    ("cnr_number", sa.String(length=16)),
    ("judge_name", sa.String(length=300)),
    ("court_hall", sa.String(length=100)),
    ("filing_date", sa.Date()),
    ("opposing_advocate", sa.String(length=300)),
)


def upgrade() -> None:
    with op.batch_alter_table("cases") as batch:
        for name, type_ in CASE_COLUMNS:
            batch.add_column(sa.Column(name, type_, nullable=True))
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("firm_id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("hearing_date", sa.Date(), nullable=False),
        sa.Column("hearing_time", sa.Time(), nullable=True),
        sa.Column("purpose", sa.String(length=300), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=True),
        sa.Column("reminder_queued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["firm_id"], ["firms.id"], name=op.f("fk_hearings_firm_id_firms"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["case_id"], ["cases.id"], name=op.f("fk_hearings_case_id_cases"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["created_by_id"], ["users.id"], name=op.f("fk_hearings_created_by_id_users")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_hearings")),
    )
    op.create_index(op.f("ix_hearings_firm_id"), TABLE, ["firm_id"], unique=False)
    op.create_index(op.f("ix_hearings_case_id"), TABLE, ["case_id"], unique=False)
    op.create_index("ix_hearings_firm_date", TABLE, ["firm_id", "hearing_date"], unique=False)
    if not _is_postgres():
        return
    op.execute(f"ALTER TABLE {TABLE} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABLE} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY tenant_isolation ON {TABLE} USING (firm_id = {TENANT}) WITH CHECK (firm_id = {TENANT})"
    )
    role = _app_role()
    if _role_exists(role) is False:
        logger.warning("application role %s does not exist; skipping grants", role)
        return
    op.execute(_if_role_exists(role, f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {TABLE} TO {role}"))


def downgrade() -> None:
    if _is_postgres():
        # Dropping the table would take its policy and grants along; spelled out as in revision 0001.
        role = _app_role()
        if _role_exists(role) is not False:
            op.execute(_if_role_exists(role, f"REVOKE ALL ON TABLE {TABLE} FROM {role}"))
        op.execute(f"DROP POLICY IF EXISTS tenant_isolation ON {TABLE}")
        op.execute(f"ALTER TABLE {TABLE} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {TABLE} DISABLE ROW LEVEL SECURITY")
    op.drop_index("ix_hearings_firm_date", table_name=TABLE)
    op.drop_index(op.f("ix_hearings_case_id"), table_name=TABLE)
    op.drop_index(op.f("ix_hearings_firm_id"), table_name=TABLE)
    op.drop_table(TABLE)
    with op.batch_alter_table("cases") as batch:
        for name, _type in reversed(CASE_COLUMNS):
            batch.drop_column(name)
