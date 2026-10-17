"""Documents, pages, chunks and search API.

Mounted by `verdictum.main` with prefix `/api`: declare FULL sub-paths in this router, e.g.
`/cases/{case_id}/documents` and `/documents/{document_id}`. Use the dependencies in `verdictum.api.deps`
(get_auth, get_case_for_user, load_case_scoped, rate_limit, …).
"""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(tags=["documents"])
