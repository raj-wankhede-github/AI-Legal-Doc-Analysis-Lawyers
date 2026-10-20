"""Languages and legal profile: firm profile, content languages, Hindi/Marathi UI locales, per-language FTS.

Revision ID: 0002
Revises: 0001
Create Date: 2026-10-20

Existing data is backfilled to today's behaviour: every firm becomes legal profile 'hu' with default content
language 'hu' and the per-firm vision-OCR switch on (the deployment setting still decides, as before); every
case, document and chunk gets content language 'hu' (they were OCR'd with hun+eng, labelled 'N. oldal' and
searched with the 'hungarian' configuration). No new tables, so no RLS/policy/grant changes: the new columns
live in tables that already have row policies (cases, documents, chunks, taxonomy_items, templates) or are
RLS-exempt by design (firms, users). Table-level grants cover new columns.

PostgreSQL only:

1. The database must use UTF-8 (``server_encoding = UTF8``): Hindi and Marathi text and the ``U&'...'``
   literals below cannot work otherwise. The check is the first statement and runs as a DO block, so it also
   appears in offline mode (``alembic upgrade --sql``) and aborts the migration transaction before any change.
2. Two partial GIN indexes, for English and for Devanagari (hi/mr) chunks. Their expressions must stay identical
   to services/search.py; ix_chunks_fts (hungarian) is unchanged. All three are hidden from autogenerate by
   alembic/env.py (MIGRATION_ONLY_INDEXES). ``CREATE INDEX`` locks ``chunks`` for writes while it builds, which
   is acceptable at today's sizes (``CONCURRENTLY`` cannot run inside the migration transaction).

Downgrade drops the new columns (the profile, languages and starter flags are lost) and moves users with the
locale 'hi' or 'mr' to 'en'.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LANGS = "('hu', 'en', 'hi', 'mr')"
OLD_LOCALES = "('hu', 'en')"
# Must equal verdictum.text.scripts.sql_unicode_literal(SEARCH_FOLD_FROM / SEARCH_FOLD_TO) (asserted by a test;
# this file never imports application code). The deleted character (nukta, 093C) is last in FOLD_FROM.
FOLD_FROM = r"U&'\0966\0967\0968\0969\096A\096B\096C\096D\096E\096F\0964\0965\0901\0929\0931\0934\093C'"
FOLD_TO = r"U&'0123456789  \0902\0928\0930\0933'"
FTS_EN = "ix_chunks_fts_en"
FTS_DEVA = "ix_chunks_fts_deva"
# (table, column, CHECK name) of the content-language columns.
LANGUAGE_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("cases", "content_language", "ck_cases_content_language"),
    ("documents", "content_language", "ck_documents_content_language"),
    ("chunks", "language", "ck_chunks_language"),
)

REQUIRE_UTF8 = """
DO $$
BEGIN
  IF current_setting('server_encoding') <> 'UTF8' THEN
    RAISE EXCEPTION 'Verdictum migration 0002 needs a UTF8 database (server_encoding is %). Hindi and Marathi text cannot be stored otherwise. Dump the database, recreate it with ENCODING ''UTF8'' and restore it; see docs/deployment.md (Database encoding).', current_setting('server_encoding');
  END IF;
END $$
"""  # noqa: E501 - one RAISE message


def _is_postgres() -> bool:
    return op.get_context().dialect.name == "postgresql"


def _recreate() -> str:
    # SQLite cannot ALTER a CHECK constraint: the users table is rebuilt. alembic/env.py connects without
    # PRAGMA foreign_keys, so the rebuild cannot cascade into child rows.
    return "auto" if _is_postgres() else "always"


def upgrade() -> None:
    if _is_postgres():
        op.execute(REQUIRE_UTF8)  # first statement: nothing has changed yet when it raises

    with op.batch_alter_table("firms") as batch:
        batch.add_column(sa.Column("legal_profile", sa.String(length=8), nullable=False, server_default="hu"))
        batch.add_column(
            sa.Column("default_content_language", sa.String(length=5), nullable=False, server_default="hu")
        )
        # Existing firms keep today's effective vision behaviour (the deployment switch decides).
        batch.add_column(
            sa.Column("ocr_vision_fallback", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch.create_check_constraint(op.f("ck_firms_legal_profile"), "legal_profile IN ('hu', 'in')")
        batch.create_check_constraint(
            op.f("ck_firms_default_content_language"), f"default_content_language IN {LANGS}"
        )

    with op.batch_alter_table("users", recreate=_recreate()) as batch:
        batch.drop_constraint(op.f("ck_users_locale"), type_="check")
        batch.create_check_constraint(op.f("ck_users_locale"), f"locale IN {LANGS}")

    with op.batch_alter_table("taxonomy_items") as batch:
        batch.add_column(sa.Column("label_hi", sa.String(length=200), nullable=True))
        batch.add_column(sa.Column("label_mr", sa.String(length=200), nullable=True))

    for table, column, name in LANGUAGE_COLUMNS:
        with op.batch_alter_table(table) as batch:
            batch.add_column(sa.Column(column, sa.String(length=5), nullable=False, server_default="hu"))
            batch.create_check_constraint(op.f(name), f"{column} IN {LANGS}")

    with op.batch_alter_table("templates") as batch:
        batch.add_column(sa.Column("is_starter", sa.Boolean(), nullable=False, server_default=sa.false()))
        batch.create_check_constraint(op.f("ck_templates_language"), f"language IN {LANGS}")

    if _is_postgres():
        op.execute(
            f"CREATE INDEX {FTS_EN} ON chunks USING GIN (to_tsvector('english', text)) WHERE language = 'en'"
        )
        op.execute(
            f"CREATE INDEX {FTS_DEVA} ON chunks USING GIN "
            f"(to_tsvector('simple', translate(text, {FOLD_FROM}, {FOLD_TO}))) WHERE language IN ('hi', 'mr')"
        )


def downgrade() -> None:
    if _is_postgres():
        op.execute(f"DROP INDEX IF EXISTS {FTS_DEVA}")
        op.execute(f"DROP INDEX IF EXISTS {FTS_EN}")

    with op.batch_alter_table("templates") as batch:
        batch.drop_constraint(op.f("ck_templates_language"), type_="check")
        batch.drop_column("is_starter")

    for table, column, name in reversed(LANGUAGE_COLUMNS):
        with op.batch_alter_table(table) as batch:
            batch.drop_constraint(op.f(name), type_="check")
            batch.drop_column(column)

    with op.batch_alter_table("taxonomy_items") as batch:
        batch.drop_column("label_mr")
        batch.drop_column("label_hi")

    # Data loss (documented): the old CHECK only allows hu/en, so Hindi and Marathi users fall back to English.
    op.execute("UPDATE users SET locale = 'en' WHERE locale IN ('hi', 'mr')")
    with op.batch_alter_table("users", recreate=_recreate()) as batch:
        batch.drop_constraint(op.f("ck_users_locale"), type_="check")
        batch.create_check_constraint(op.f("ck_users_locale"), f"locale IN {OLD_LOCALES}")

    with op.batch_alter_table("firms") as batch:
        batch.drop_constraint(op.f("ck_firms_default_content_language"), type_="check")
        batch.drop_constraint(op.f("ck_firms_legal_profile"), type_="check")
        batch.drop_column("ocr_vision_fallback")
        batch.drop_column("default_content_language")
        batch.drop_column("legal_profile")
