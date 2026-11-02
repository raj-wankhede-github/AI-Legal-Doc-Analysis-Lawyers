"""Firm budget alerts: the moment a firm first reached 90% and 100% of its monthly AI budget in a UTC month.

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-02

Adds the tenant table ``firm_budget_alerts`` (follow-up FU-2). ``services/usage.py`` inserts one row per firm,
UTC month (``month`` = first day of the month) and threshold (90 or 100) with ``INSERT … ON CONFLICT DO
NOTHING`` on the unique key ``(firm_id, month, threshold)``, so concurrent requests and worker jobs create one
row; only the request whose insert created it writes the audit entry ``firm.ai_budget_threshold_reached`` and
queues the e-mail to the firm's administrators. ``budget_usd`` and ``spent_usd`` are the values at that moment
(US$); ``email_status``, ``emailed_at`` and ``emailed_user_ids`` record what the e-mail job did.

PostgreSQL: Row-Level Security ENABLE + FORCE with the ``tenant_isolation`` policy and SELECT/INSERT/UPDATE/
DELETE for the application role, exactly as revision 0001 does for its tenant tables (the role helpers below
repeat 0001's rules, because a migration never imports application code or another revision). Existing firms
get no rows: the first usage row of a firm above a threshold after the upgrade creates the alert.

Downgrade revokes the grants, drops the policy and the table (the alerts are lost; the audit entries stay).
"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import context, op

# revision identifiers, used by Alembic.
revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

logger = logging.getLogger("alembic.runtime.migration")

TABLE = "firm_budget_alerts"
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


def upgrade() -> None:
    op.create_table(
        TABLE,
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("firm_id", sa.Uuid(), nullable=False),
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("threshold", sa.SmallInteger(), nullable=False),
        sa.Column("budget_usd", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("spent_usd", sa.Numeric(precision=12, scale=6), nullable=False),
        sa.Column("email_status", sa.String(length=30), nullable=False),
        sa.Column("emailed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "emailed_user_ids",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=True,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("threshold IN (90, 100)", name=op.f("ck_firm_budget_alerts_threshold")),
        sa.CheckConstraint(
            "email_status IN ('pending', 'sent', 'skipped_no_smtp', 'skipped_no_recipients', 'superseded', "
            "'failed')",
            name=op.f("ck_firm_budget_alerts_email_status"),
        ),
        sa.ForeignKeyConstraint(
            ["firm_id"], ["firms.id"], name=op.f("fk_firm_budget_alerts_firm_id_firms"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_firm_budget_alerts")),
        sa.UniqueConstraint(
            "firm_id", "month", "threshold", name=op.f("uq_firm_budget_alerts_firm_id_month_threshold")
        ),
    )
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
    op.drop_table(TABLE)
