"""Prefix search: GIN index on the ``simple`` vector of every chunk.

Revision ID: 0003
Revises: 0002
Create Date: 2026-10-27

The hungarian and english search branches match a query word by the Snowball stemmer OR by the prefix of its
stem on the ``simple`` vector (services/search.py, the rule SQLite already used): the Snowball stemmer turns
``kötbért`` into ``kötb`` but ``kötbér`` into ``kötbér``, and puts a hyphenated word before its parts
(``átadás-átvételi``), so ``kötbér`` and the phrase ``"műszaki átadás"`` missed passages. The expression must
stay identical to ``search._prefix_vector()``; like the other FTS indexes it is hidden from autogenerate by
alembic/env.py (MIGRATION_ONLY_INDEXES). The index is not partial: the statement of a case whose documents
are all Hungarian has no language predicate that could prove one. Under row-level security the application
reaches chunks through the case and firm indexes as before (``@@`` is not LEAKPROOF); the index serves
queries outside RLS, like ``ix_chunks_fts``. PostgreSQL only; nothing changes on SQLite.

Downgrade drops the index.
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FTS_SIMPLE = "ix_chunks_fts_simple"


def _is_postgres() -> bool:
    return op.get_context().dialect.name == "postgresql"


def upgrade() -> None:
    if _is_postgres():
        op.execute(f"CREATE INDEX {FTS_SIMPLE} ON chunks USING GIN (to_tsvector('simple', text))")


def downgrade() -> None:
    if _is_postgres():
        op.execute(f"DROP INDEX IF EXISTS {FTS_SIMPLE}")
