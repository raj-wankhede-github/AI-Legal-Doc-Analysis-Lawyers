# Requirements traceability

This matrix maps every requirement of the engagement to three things:

- the code that implements it;
- the automated tests that verify it;
- its honest status.

It is written for the client evaluating the build and for anyone who needs to answer "where is X,
and how do we know it works?"

**Status as of 2026-10-17**, updated on 2026-10-19 for the demo seed (FR-31), the screenshot spec (NF-14, NF-22)
and the README screenshots (DH-06). Paths are relative to the repository root.

- Backend tests: `backend/tests/`, run with `pytest`.
- Frontend tests: `frontend/src/**/__tests__/`, run with Vitest.
- Sample-document tests: `samples/source/tests/`.

The test totals and how to run them are in [testing.md](testing.md).

## 1. Where the requirements come from

| Source | Content | Treatment here |
|---|---|---|
| **Client brief** (Upwork job post) | In our own words: a Hungarian legal-tech client is looking for a legal document platform with a Python backend, a React frontend and the Claude API. The platform is expected to: <br>- isolate every law firm in its **own protected workspace**; <br>- **ingest case documents, scanned ones included (OCR)**; <br>- **pull out and structure** the information in them; <br>- walk the lawyer through a **step-by-step AI analysis**; <br>- **answer questions and show where each answer comes from**; <br>- **draft documents from templates** picked by case type, procedural stage and goal; <br>- let lawyers **review and revise drafts in rounds**; <br>- **produce Word files that stay editable**; <br>- present its **interface in Hungarian**. <br>The client puts **security first**. | Paraphrased. The job post is deliberately not reproduced. Rows FR-*, AI-* and NF-01 to NF-12. |
| **Build specification** (internal contract for this build) | The order of priorities: security, then correctness and grounding, then tests, then maintainability, then UX polish. It also fixes the data model, the API, the AI contracts and the UI contract. | The non-functional rows NF-* and the detailed behaviour. Where the code deviates from the specification, this document follows the code. |
| **Handover expectations of the bid** | Architecture documentation that explains *why* the design fits, with diagrams. Security documentation. Strong testing. A README with screenshots of the login and the main features. | Rows DH-*. |

### Status legend

| Status | Meaning |
|---|---|
| **Done** | Implemented and covered by automated tests. Limitations are stated in the notes. |
| **Partial** | Implemented in part, or implemented but not verified in the target environment. The note says what is missing. |
| **Planned** | Not implemented. It is listed as a next step in [vision.md](vision.md#9-v1-this-repository-compared-with-the-full-product) and in section 10 below. |

### Summary

| Area | Rows | Done | Partial | Planned |
|---|---:|---:|---:|---:|
| A. Functional requirements (FR) | 32 | 31 | 0 | 1 |
| B. AI integration (AI) | 6 | 4 | 1 | 1 |
| C. Non-functional requirements (NF) | 23 | 15 | 5 | 3 |
| D. Documentation and handover (DH) | 6 | 6 | 0 | 0 |
| **Total** | **67** | **56** | **6** | **5** |

---

## 2. A. Functional requirements

### 2.1 Workspaces, accounts and access

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| FR-01 | Each law firm works in its own **secure, isolated workspace**. No firm can see another firm's data. | **App level:** a `firm_id` on every tenant table (`backend/verdictum/models/*.py`) and scoping helpers in `backend/verdictum/api/deps.py` (`get_case_for_user`, `load_case_scoped`). <br>**Database level:** the tenant setting (`set_tenant`) in `backend/verdictum/db.py`, and PostgreSQL RLS policies in `backend/alembic/versions/0001_initial.py`. <br>**Responses:** another firm's ids return `404`, so the response does not reveal that the object exists. | `test_deps.py`; `test_cases_api.py::test_get_case_permission_matrix`; `test_documents_api.py::test_other_firm_ids_never_leak`; `test_drafts_api.py::test_cross_firm_draft_ids_are_not_found`; `test_admin_access.py`; `test_postgres_rls.py` (marked `postgres`). | Done |
| FR-02 | **Invite-only onboarding** with firm roles (administrator, lawyer, assistant). | `backend/verdictum/api/admin.py` (invitations), `backend/verdictum/api/invitations.py`, `backend/verdictum/services/admin.py`; `frontend/src/features/admin/InvitationsPanel.tsx`, `frontend/src/pages/InviteAcceptPage.tsx`. The first administrator is created with `python -m verdictum.cli create-admin` (`backend/verdictum/cli.py`). | `test_admin_invitations.py`; `test_invitations.py`; `test_cli_worker.py`; `pages/__tests__/InviteAcceptPage.test.tsx`; `pages/__tests__/AdminUsersPage.test.tsx`. | Done. The administrator copies the one-time link; for e-mail delivery see FR-32. |
| FR-03 | **Strong sign-in**: <br>- passwords hashed with Argon2id, checked against an NIST-style policy and a common-password list; <br>- server-side sessions with idle and absolute expiry; <br>- account lockout; <br>- **TOTP two-step verification** with recovery codes; <br>- an MFA requirement the firm can switch on. | `backend/verdictum/security/passwords.py`, `sessions.py`, `mfa.py`, `rate_limit.py`; `backend/verdictum/api/auth.py`; `frontend/src/pages/LoginPage.tsx`, `MfaPage.tsx`; `frontend/src/auth/`. | `test_auth_login.py` (lockout with doubling; unknown e-mails indistinguishable); `test_passwords.py`; `test_mfa.py` (replay protection, single-use recovery codes, firm enforcement); `test_sessions_csrf.py`; `pages/__tests__/LoginPage.test.tsx`, `MfaPage.test.tsx`; `auth/__tests__/RequireAuth.test.tsx`. | Done |
| FR-04 | **Case management**: <br>- create, edit, close and archive cases; <br>- case metadata: name, reference number, client, opposing party, description; <br>- classification by the firm's own **case types and procedural stages**. | `backend/verdictum/api/cases.py`, `services/cases.py`, `schemas/cases.py`, `services/taxonomy.py`; `frontend/src/pages/CasesPage.tsx`, `CaseDetailPage.tsx`; `frontend/src/features/cases/` (`CreateCaseModal.tsx`, `OverviewTab.tsx`, `WorkflowProgress.tsx`). | `test_cases_api.py`; `test_taxonomy_service.py`; `pages/__tests__/CasesPage.test.tsx`, `CaseDetailPage.test.tsx`, `DashboardPage.test.tsx`; `features/cases/__tests__/caseUtils.test.ts`. | Done |
| FR-05 | **Case team and permissions**: <br>- each case has members with the roles owner, editor or viewer; <br>- firm administrators manage members but **cannot read case content without membership**. | `CASE_ROLE_RANK` and `get_case_for_user` in `backend/verdictum/api/deps.py`; the member endpoints in `backend/verdictum/api/cases.py`; `frontend/src/features/cases/MembersTab.tsx`, `NonMemberNotice.tsx`. | `test_cases_api.py::test_member_management_permission_matrix`, `::test_admin_without_membership_manages_members_and_adds_self`, `::test_last_owner_cannot_be_removed_or_demoted`; the permission-matrix tests in `test_documents_api.py`, `test_drafts_api.py`, `test_qa_api.py`; `features/cases/__tests__/MembersTab.test.tsx`. | Done |

### 2.2 Documents: intake, OCR, extraction and organisation

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| FR-06 | **Upload case documents** (PDF and Word), safely. | `backend/verdictum/services/ingestion/validate.py` (byte cap, magic bytes plus extension, PDF and DOCX/ZIP checks, filename sanitising) and `services/ingestion/pipeline.py` (`accept_upload`); `backend/verdictum/api/documents.py`; `frontend/src/features/documents/UploadPanel.tsx`, `useUploadQueue.ts`. | `test_ingestion_validate.py` (macros, zip bombs, remote templates, encrypted PDFs, disguised files, all repository samples accepted); `test_documents_api.py`; `features/documents/__tests__/DocumentsTab.test.tsx`; `api/__tests__/documents.test.ts`. | Done. Accepted formats are PDF and DOCX; other formats are in section 10. |
| FR-07 | **OCR for scanned documents**, with Hungarian language support. | `backend/verdictum/services/ingestion/ocr.py` and `extract_pdf.py`. A page with fewer than 25 non-whitespace characters is rendered at 300 DPI and read by Tesseract with the models of the document's language (`hun+eng` for Hungarian) within the allow-list `VERDICTUM_OCR_LANGUAGES` (default `hun+eng+hin+mar`). There is an optional Claude vision fallback (`VERDICTUM_OCR_VISION_FALLBACK`, prompt `backend/verdictum/ai/prompts/ocr_transcribe.md`). Tesseract with `hun`, `eng`, `hin` and `mar` data is installed in `backend/Dockerfile`. | `test_ingestion_extract.py`: the Tesseract tests are mocked and cover missing Tesseract, timeouts, low confidence, the vision fallback and the render cap. `test_real_tesseract_reads_the_scanned_invoice` runs only when Tesseract is installed; the CI backend job installs it, and it is skipped on machines without it. | Done. OCR read the scanned sample invoice in the Docker image at 89.6% confidence. Accuracy on a wider set of real scans has not been benchmarked. |
| FR-08 | **Extract and organise** the documents: <br>- text per page, with Hungarian page labels; <br>- passages (chunks) with exact character offsets; <br>- a document viewer that jumps to a cited passage. | `backend/verdictum/services/ingestion/extract_pdf.py`, `extract_docx.py`, `normalize.py`, `chunking.py`, `pipeline.py` (job `document.ingest`); the pages and chunks endpoints in `backend/verdictum/api/documents.py`; `frontend/src/pages/DocumentPage.tsx`, `frontend/src/features/documents/DocumentViewer.tsx`. | `test_ingestion_chunking.py`; `test_ingestion_normalize.py`; `test_ingestion_pipeline.py`; `test_ingestion_extract.py::test_hungarian_sample_pdf_page_references`; `pages/__tests__/DocumentPage.test.tsx`; `features/documents/__tests__/documentUtils.test.ts`. | Done. The viewer shows extracted text, not a rendered page image. |
| FR-09 | **Search the case documents**, with Hungarian-aware matching. | `backend/verdictum/services/search.py`: PostgreSQL full-text search with the `hungarian` configuration and a GIN index created in the migration; a stem-matching fallback on SQLite. `frontend/src/features/documents/DocumentSearch.tsx`. | `test_search_service.py`, including `test_postgres_full_text_search` (marked `postgres`) and `test_hungarian_inflections_match_by_stem`; `test_snippet_contains_no_markup_and_html_is_literal`. | Done. Under RLS, PostgreSQL does not use the GIN index for this query (see NF-23). |

### 2.3 Guided AI analysis

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| FR-10 | Analysis step 1, **facts**: <br>- parties; <br>- timeline; <br>- amounts; <br>- each side's claims; <br>- a document overview; <br>- open questions. | `backend/verdictum/services/analysis.py` (job `analysis.run`); `FactsOutput` in `backend/verdictum/ai/schemas/analysis.py`; prompt `backend/verdictum/ai/prompts/analysis_facts.md`; `frontend/src/features/analysis/results/FactsResultView.tsx`. | `test_analysis_job.py::test_all_three_steps_succeed_in_demo_mode`; `test_analysis_api.py`; `test_demo_analysis.py`; `test_demo_sample_fixtures.py`; `features/analysis/__tests__/AnalysisTab.test.tsx`, `normalize.test.ts`. | Done |
| FR-11 | Analysis step 2, **legal issues**: <br>- the legal basis; <br>- the strength of the client's position; <br>- arguments for and against; <br>- the evidence needed. | `IssuesOutput` and `analysis_issues.md`; `frontend/src/features/analysis/results/IssuesResultView.tsx`. | As FR-10, plus `test_analysis_job.py::test_later_steps_get_earlier_results_as_verified_quotes_only`. | Done. The legal basis is suggested by the model; there is no statute database, so the UI asks the lawyer to check every cited provision. |
| FR-12 | Analysis step 3, **evidence and gaps**: <br>- how well each assertion is supported; <br>- missing evidence; <br>- contradictions between documents. | `EvidenceOutput` and `analysis_evidence.md`; `frontend/src/features/analysis/results/EvidenceResultView.tsx`. | As FR-10. On the sample case, `test_demo_sample_fixtures.py` checks that the expected gaps and contradictions are flagged. | Done |
| FR-13 | The lawyer can **steer and reproduce** analyses: <br>- optional guidance per run; <br>- re-runs; <br>- run history; <br>- model, prompt version, cost and author recorded for each run. | `backend/verdictum/api/analysis.py` (guidance of up to 4,000 characters, the in-progress guard, `started_at`); the `AnalysisRun` model in `backend/verdictum/models/analysis.py`; `frontend/src/features/analysis/StepRunForm.tsx`, `RunHistorySelect.tsx`, `RunFooter.tsx`, `runs.ts`. | `test_analysis_api.py`; `test_analysis_job.py::test_succeeded_runs_are_never_rerun_but_failed_ones_can_be_retried`; `features/analysis/__tests__/AnalysisTab.test.tsx`. | Done |

### 2.4 Answers with sources, and grounding

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| FR-14 | **Answers with source references.** The lawyer asks questions about the case, and every answer cites the document and page it came from. | `backend/verdictum/services/qa.py` and `api/qa.py`. Claude's native citations (`answer_with_citations` in `backend/verdictum/ai/anthropic_provider.py`) are resolved to stored passages. The prompt is `qa_answer.md`. `frontend/src/features/qa/QATab.tsx`, `QAExchangeView.tsx`, `citations.ts`. | `test_qa_api.py`; `test_qa_citations.py` (out-of-range citations are dropped, uncited content is detected); `test_demo_qa.py`; `test_ai_anthropic_provider.py::test_citation_response_parsing_drops_out_of_range_citations`; `features/qa/__tests__/QATab.test.tsx`, `citations.test.ts`. | Done |
| FR-15 | **Grounding.** Every AI statement is checked against the sources, and the unverifiable ones are **visibly flagged** for the lawyer. | `backend/verdictum/ai/verification.py`: exact and fuzzy matching, guards for numbers and negations, and `annotate`, which adds the support status to every sourced item. `backend/verdictum/ai/context.py`: the passage references (`S1…Sn`) map to chunk ids on the server. UI: `frontend/src/components/SupportBadge.tsx`, `SourceChip.tsx`, `SourceDrawer.tsx`, `frontend/src/features/analysis/ReviewBanner.tsx`. | `test_ai_verification.py`: `test_fabricated_quote_is_rejected`, `test_changed_amount_is_rejected_even_with_high_similarity`, `test_dropped_or_inserted_negation_is_rejected`, `test_real_text_with_appended_fabrication_is_rejected`. Also `test_analysis_job.py::test_unverifiable_model_output_is_flagged_not_trusted`; `components/__tests__/SupportBadge.test.tsx`, `SourceDrawer.test.tsx`, `highlight.test.ts`. | Done. Verification proves that a quote exists in the cited passage, not that the quote supports the statement; that is why the review flags matter. |

### 2.5 Template-based drafting, review and export

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| FR-16 | **Configurable templates**, selected by **case type, procedural stage and objective**, mixing AI-written sections and fixed text. | `backend/verdictum/services/templates.py`: CRUD, validation, and allow-listed placeholder rendering with no template engine. `backend/verdictum/api/templates.py`. Four Hungarian default templates are stored as data in `backend/verdictum/services/template_library.py`. Frontend: `frontend/src/pages/TemplatesPage.tsx`, `TemplateEditorPage.tsx`; `frontend/src/features/templates/`. | `test_templates_api.py`; `test_templates_render.py` (`test_unknown_placeholders_are_never_evaluated`, `test_statement_of_claim_follows_pp_170_structure`, `test_default_templates_pass_api_validation`); `pages/__tests__/TemplatePages.test.tsx`; `features/templates/__tests__/templateModel.test.ts`. | Done. A new firm starts with no templates unless its profile's defaults are installed; see FR-31. |
| FR-17 | **Generate a draft** from a template and the case documents, section by section, with sources. Missing facts are marked `[[HIÁNYZÓ: …]]` instead of being invented. | `backend/verdictum/services/drafting.py` (job `draft.generate`; progress is saved after each section and the job resumes after a retry); `DraftSectionOutput` in `backend/verdictum/ai/schemas/drafting.py`; prompt `draft_section.md`; `frontend/src/features/drafts/DraftsTab.tsx`, `NewDraftModal.tsx`, `TemplatePicker.tsx`, `GenerationIndicator.tsx`. | `test_drafts_jobs.py`; `test_drafts_api.py`; `test_drafts_demo.py::test_payment_demand_sections_on_the_sample_case`, `::test_statement_of_claim_marks_court_and_fee_as_missing`; `test_drafts_lifecycle.py::test_full_lifecycle`, `::test_payment_demand_from_sample_case`; `features/drafts/__tests__/DraftsTab.test.tsx`. | Done |
| FR-18 | **Lawyer review and manual editing.** <br>- Flagged paragraphs are highlighted and can be navigated. <br>- Edits are saved as new, immutable versions. <br>- Concurrent edits are detected. | `POST /api/drafts/{id}/versions` in `backend/verdictum/api/drafts.py` and `services/drafting.py` (optimistic concurrency, `version_conflict`); `frontend/src/features/drafts/DraftEditor.tsx`, `ParagraphCard.tsx`, `ReviewPanel.tsx`, `UnsavedChangesDialog.tsx`. | `test_drafts_api.py::test_manual_edit_optimistic_concurrency`, `::test_manual_edit_review_flags`, `::test_manual_edit_validation`; `pages/__tests__/DraftEditorPage.test.tsx`; `features/drafts/__tests__/draftUtils.test.ts`. | Done |
| FR-19 | **Iterative AI revision.** The lawyer gives feedback, the AI revises the selected sections, and a new version is created. | Job `draft.revise` in `backend/verdictum/services/drafting.py`; prompt `draft_revise.md`; `frontend/src/features/drafts/RevisionBox.tsx`. | `test_drafts_jobs.py::test_revision_prompt_and_section_targeting`; `test_drafts_api.py::test_revise_validation`, `::test_revise_conflicts`, `::test_stale_revision_fails_with_version_conflict`. | Done |
| FR-20 | **Version history and comparison.** | `frontend/src/features/drafts/VersionHistory.tsx`, `VersionDiffModal.tsx`, `DiffText.tsx` (word diff with the `diff` package); `GET /api/drafts/{id}/versions/{n}`. | `pages/__tests__/DraftEditorPage.test.tsx`; `features/drafts/__tests__/draftUtils.test.ts`. | Done |
| FR-21 | **Draft status workflow**: draft, in review, final. Only the case owner can finalise, and a final draft is locked. | `PATCH /api/drafts/{id}` in `backend/verdictum/api/drafts.py`; `frontend/src/features/drafts/DraftStatusControl.tsx`. | `test_drafts_api.py::test_status_transitions`, `::test_status_requires_a_version`. | Done |
| FR-22 | **Export an editable Word (DOCX) document.** | `backend/verdictum/services/docx_export.py`: an A4 layout, an AI-review notice, citation markers with a sources list, flagged paragraphs highlighted and commented, and missing-data markers in bold red. The endpoint `GET /api/drafts/{id}/versions/{n}/export.docx` is audited. | `test_docx_export.py` (`test_untrusted_text_is_literal_and_xml_safe`, `test_core_properties_carry_no_email_addresses`, …); `test_drafts_lifecycle.py::test_full_lifecycle`. | Done. The export contains paragraphs only (no tables) and uses built-in styles, not the firm's letterhead. |

### 2.6 Administration, cost control and operations features

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| FR-23 | **Track AI usage and cost** per firm, user, case and purpose, with an optional **monthly budget**. | `backend/verdictum/services/usage.py` (`record_usage`, `check_budget`); `backend/verdictum/ai/pricing.py`; `GET /api/admin/usage`; `frontend/src/pages/AdminUsagePage.tsx`; `frontend/src/features/admin/UsageSummary.tsx`, `UsageCharts.tsx`, `UsageTables.tsx`; `frontend/src/features/cases/AiCostTile.tsx`. | `test_ai_usage.py`; `test_ai_pricing.py`; `test_admin_usage.py` (exact sums, UTC day buckets); `test_admin_settings.py::test_budget_values_drive_check_budget`; `test_analysis_api.py`, `test_drafts_api.py::test_create_checks_the_ai_budget`; `pages/__tests__/AdminUsagePage.test.tsx`; `features/admin/__tests__/adminUtils.test.ts`. | Done. Prices are kept in code (`DEFAULT_PRICES`). The budget is a soft limit: it is checked before AI work starts, so work admitted before the limit was reached still completes and is recorded. |
| FR-24 | **Audit trail** of security-relevant and case actions, with an export. | `backend/verdictum/services/audit.py` (sensitive detail keys are redacted); an append-only trigger in `backend/alembic/versions/0001_initial.py`; `GET /api/admin/audit` and `/api/admin/audit/export.csv`; `frontend/src/pages/AdminAuditPage.tsx`. | `test_audit.py`; `test_admin_audit.py` (`test_csv_export_neutralizes_formulas`, firm scoping); `test_postgres_rls.py::test_audit_events_are_append_only_for_the_app_role`, `::test_audit_events_are_append_only_even_for_the_owner`; `pages/__tests__/AdminAuditPage.test.tsx`. | Done |
| FR-25 | **Firm administration**: <br>- users: role, deactivate, reset MFA, revoke sessions, unlock; <br>- firm settings: name, mandatory MFA, budget; <br>- categories (taxonomy). | `backend/verdictum/api/admin.py`, `services/admin.py`; `frontend/src/pages/AdminUsersPage.tsx`, `AdminSettingsPage.tsx`; `frontend/src/features/admin/UsersPanel.tsx`, `FirmSettingsCard.tsx`, `TaxonomyManager.tsx`. | `test_admin_users.py` (last-admin protection); `test_admin_settings.py::test_enabling_mfa_requirement_gates_the_admin_until_enrolment`; `test_admin_taxonomy.py`; `test_admin_access.py`; `pages/__tests__/AdminUsersPage.test.tsx`, `AdminSettingsPage.test.tsx`. | Done |
| FR-26 | **Background processing** of documents, analyses and drafts, with retries and an **admin job monitor**. | `backend/verdictum/jobs.py` (PostgreSQL as the queue: `FOR UPDATE SKIP LOCKED`, backoff, re-queueing of stale jobs); `backend/verdictum/worker.py`; `GET /api/admin/jobs`, `POST /api/admin/jobs/{id}/retry`; `frontend/src/pages/AdminJobsPage.tsx`. | `test_jobs.py`; `test_cli_worker.py`; `test_admin_jobs.py`; `pages/__tests__/AdminJobsPage.test.tsx`. | Done |
| FR-27 | **Account self-service**: <br>- profile and language; <br>- password change; <br>- MFA setup and removal; <br>- active sessions. | `backend/verdictum/api/auth.py`; `frontend/src/pages/AccountSecurityPage.tsx`; `frontend/src/features/account/`. | `test_account.py`; `test_mfa.py`; `test_sessions_csrf.py::test_list_and_revoke_sessions`; `pages/__tests__/AccountSecurityPage.test.tsx`; `features/account/__tests__/accountUtils.test.ts`. | Done |
| FR-28 | **Delete data.** Deleting a case or a document removes its content and its encrypted files. | `delete_case` and `purge_case_rows` in `backend/verdictum/services/cases.py`; `delete_document` in `services/ingestion/pipeline.py`. Blobs are deleted after the commit. | `test_cases_api.py::test_case_deletion_purges_content_and_blobs`; `test_documents_api.py::test_owner_deletes_document_rows_blob_and_pending_jobs`. | Done. Audit events are kept, because the log is append-only. AI usage rows survive with the case reference removed. |
| FR-29 | **Evaluation without an API key**: an offline demo mode that is clearly labelled. | `backend/verdictum/ai/demo/` (deterministic generators and the sample-case fixtures in `fixtures/*.json`); `demo_mode` in `GET /api/meta`; the *DEMÓ MÓD* badge in `frontend/src/layout/AppLayout.tsx`. | `test_ai_demo.py`; `test_demo_analysis.py`; `test_demo_qa.py`; `test_drafts_demo.py`; `test_demo_sample_fixtures.py` (every fixture quote is verified against the real sample documents); `test_users_api.py::test_meta_in_demo_mode`; `layout/__tests__/AppLayout.test.tsx`. | Done |
| FR-30 | **A realistic Hungarian sample case** for demos and tests. The data is fictional. | `samples/`: five documents (two text PDFs, one scanned image-only PDF and two DOCX files) and `samples/manifest.json`. The generator and verifier are in `samples/source/`. | `samples/source/tests` (39 tests): fiction markers, identifiers that cannot be valid, no active content. Backend tests that use the samples: `test_ingestion_validate.py::test_all_repository_samples_are_positive_controls`, `test_demo_sample_fixtures.py`. | Done |
| FR-31 | **One-command demo data**: a demo firm, users, categories, templates and the sample case. | `backend/verdictum/seed.py` (`python -m verdictum.seed`; `make seed`, `make stack-seed`, the compose `seed` service in the `demo` profile). It creates two fictional firms (*Kovács & Társai Ügyvédi Iroda* with an admin, a lawyer, an assistant and a pending invitation; *Horváth Legal Kft.* for tenant-isolation checks), the categories, the four default templates (`services.templates.install_default_templates`), five cases in the first firm and one in the second, and the sample case of `samples/manifest.json` with its five documents through `services.ingestion.pipeline.accept_upload`. With the `demo` provider only, it adds three analysis steps, three questions and two drafts (one with versions 1 to 3). It refuses `VERDICTUM_ENV=production` unless `--allow-production` and a non-default `VERDICTUM_SEED_PASSWORD` are given, is idempotent, refuses to take over existing accounts and checks the sample files' SHA-256. See [development.md §7.1](development.md#71-demo-data). | `test_seed.py` (14 tests: the full demo contract, isolation of the seeded firms through the API, `--skip-ai`, idempotency, no AI content with another provider, the production refusal, the password policy, tampered samples, existing accounts, the `--timeout` bounds, the `.example` domain). On 2026-10-19 it also ran in the Docker stack on PostgreSQL 17, with Tesseract OCR of the scanned invoice. | Done. A firm created with `create-admin` starts without categories or templates unless `--install-defaults` is given; an administrator can also install its legal profile's defaults with `POST /api/admin/settings/install-defaults` (no button yet; see §10). |
| FR-32 | **E-mail delivery** of invitations (and notifications). | Not implemented; there is no mail infrastructure. The administrator copies the one-time `invite_url`, which is shown once. | None. | Planned |

---

## 3. B. AI integration

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| AI-01 | **Use the Claude API** in a robust, cost-aware way. | `backend/verdictum/ai/provider.py` defines the provider protocol, the error hierarchy and `get_provider`. `backend/verdictum/ai/anthropic_provider.py` covers: <br>- structured outputs through `output_config.format`, with effort set per task (`VERDICTUM_AI_EFFORT_*`); <br>- native citations for Q&A; <br>- prompt caching of the system prompt and the passage bundle; <br>- `stop_reason` handling for refusals and truncation; <br>- the server-side refusal fallback (`VERDICTUM_AI_FALLBACKS`); <br>- SDK error mapping to `ai_unavailable`, `ai_refused`, … <br>The default model is `claude-opus-5-5` (`VERDICTUM_ANTHROPIC_MODEL`). | `test_ai_anthropic_provider.py`: the request shape, the wire format with and without the fallback, refusal before parsing, truncation, error mapping, `test_failures_are_logged_with_request_id_but_never_the_key`. Also `test_ai_provider.py`, `test_ai_schemas.py`. | Done. Tested against fake SDK clients that assert the exact request shape; live verification is AI-06. |
| AI-02 | An **EU data-residency option** for model calls. | `VERDICTUM_LLM_PROVIDER=bedrock` uses `AnthropicBedrockMantle` with `VERDICTUM_BEDROCK_REGION` (default `eu-central-1`), via `make_bedrock_client` in `backend/verdictum/ai/anthropic_provider.py`. The refusal fallback is disabled on Bedrock. | `test_ai_anthropic_provider.py::test_bedrock_uses_prefixed_model_and_never_fallbacks`, `::test_bedrock_client_errors_become_configuration_errors`. | Partial. The code path is unit-tested, but it was **not run against AWS**. The AWS SDK dependencies (`boto3`/`botocore`) are not part of the default install and must be added together with AWS credentials. |
| AI-03 | **Manage prompts** as versioned, reviewable artefacts. | `backend/verdictum/ai/prompts/*.md` (front matter with `id`, `version`, `purpose` and placeholders) and `loader.py`, with strict placeholder checks and XML-escaped values. Each analysis run stores `prompt_version` (e.g. `analysis_facts@2026-10-17.1`); each draft version stores it in `content.generation`. See [prompts.md](prompts.md). | `test_ai_prompts.py`. | Done |
| AI-04 | **Defend against prompt injection and unsafe output handling.** | **Input:** documents are wrapped as escaped passages (`render_bundle` in `backend/verdictum/ai/context.py`), and the system prompt (`system_legal_analyst.md`) treats document text as evidence only. **Model:** it has no tools and no agency, and its output is schema-validated. **Output:** quotes are verified on the server, and the frontend renders AI output as plain text only. An eslint rule in `frontend/eslint.config.js` forbids `dangerouslySetInnerHTML` and `innerHTML`. | `test_ai_context.py::test_bundle_escapes_content_so_structure_cannot_be_forged`; `test_analysis_job.py::test_prompt_injection_in_a_document_cannot_change_the_pipeline`; `test_qa_api.py::test_injected_document_text_is_only_cited`, `::test_question_markup_is_escaped_in_the_prompt`; frontend analysis and Q&A tests that render `<script>` and `<img onerror>` payloads as text. | Done. Mapped to the OWASP Top 10 for LLM Applications in [security.md](security.md). |
| AI-05 | **Respect the context budget and disclose truncation.** | `select_passages` in `backend/verdictum/ai/context.py` uses `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET` (default 150,000 estimated tokens) as a hard cap. If every passage fits, all are sent. Otherwise each document's first passage is kept, the remaining passages are ranked by lexical relevance to the step's focus terms and added while they fit, and the result is restored to document order. `context_info.truncated` is stored with each run, answer and draft. The UI shows *Részleges elemzés* or a truncation note. | `test_ai_context.py::test_budget_truncation_keeps_first_passages_and_most_relevant`, `::test_budget_smaller_than_first_passages_is_never_exceeded`; `test_analysis_job.py::test_truncated_selection_is_recorded`; `test_drafts_jobs.py::test_truncated_context_uses_focused_selection`. | Done |
| AI-06 | **Evaluate quality with the real Claude API** on representative Hungarian cases. | Not done. **No live Claude call was made during development.** All AI behaviour was exercised through the offline demo provider and fake SDK clients. | None. | Planned |

---

## 4. C. Non-functional requirements

### 4.1 Security (the client's top priority)

The full threat model and the control catalogue are in [security.md](security.md).

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| NF-01 | **Encrypt documents and secrets at rest**, with key rotation. | `backend/verdictum/security/crypto.py`: AES-256-GCM, with the firm and document ids bound in as AAD. Keys are derived with HKDF from `VERDICTUM_MASTER_KEY` (`Settings.derived_key` in `backend/verdictum/config.py`). Old keys are kept readable through `VERDICTUM_PREVIOUS_MASTER_KEYS`. Storage is `backend/verdictum/services/storage.py`. TOTP secrets are encrypted the same way (`encrypt_secret` in `backend/verdictum/security/mfa.py`); recovery codes are stored as keyed HMAC-SHA256 hashes. | `test_crypto.py` (`test_tampering_is_detected`, `test_aad_binds_blob_to_firm_and_document`, `test_key_rotation_keeps_old_blobs_readable`); `test_storage.py` (path traversal); `test_config.py` (production refuses the development key). | Done for the uploaded files and the MFA secrets. Extracted text, analysis results and drafts are stored in the database without application-level encryption; encrypting the database volume is a deployment measure (see [deployment.md](deployment.md)). |
| NF-02 | **Harden sessions and the web layer**: CSRF, Origin checks, security headers and CSP, body limits, and errors that leak nothing. | `backend/verdictum/security/sessions.py`, `csrf.py`, `middleware.py`, `backend/verdictum/errors.py`; `deploy/Caddyfile` (TLS, Host validation, headers, edge body limits). | `test_sessions_csrf.py` (`test_csrf_cookie_tossing_does_not_help`, `test_cross_origin_unsafe_requests_are_rejected`); `test_middleware.py` (`test_unhandled_exception_returns_generic_500_without_internals`); `api/__tests__/client.test.ts`. | Done |
| NF-03 | **Protect against abuse**: brute force and runaway AI or upload usage. | `backend/verdictum/security/rate_limit.py` (database-backed); `rate_limit(...)` in `backend/verdictum/api/deps.py`. AI calls are limited to 30 per hour per user, uploads to 100 per hour per user; there are login and MFA limits and account lockout. | `test_auth_login.py::test_ip_rate_limit_after_twenty_failures`, `::test_account_lockout_after_five_failures_with_doubling`; `test_mfa.py::test_mfa_verify_is_rate_limited_per_session`; `test_documents_api.py::test_upload_rate_limit`; `test_drafts_api.py::test_ai_endpoints_are_rate_limited`. | Done |
| NF-04 | **Harden upload and parsing** against malicious files. | `backend/verdictum/services/ingestion/validate.py`: magic bytes; rejection of encrypted PDFs, macros, remote templates and zip bombs; a hardened lxml parser; filename sanitising. Downloads are served as attachments with `nosniff`. | `test_ingestion_validate.py` (29 test functions); `test_documents_api.py::test_content_disposition_is_safe_for_hostile_names`, `::test_upload_rejects_without_parsing_for_unauthorised_users`. | Done. Malware scanning is NF-08. |
| NF-05 | **Defence in depth in the database**: RLS, least-privilege roles, an append-only audit log. | `backend/alembic/versions/0001_initial.py`: RLS with `ENABLE` and `FORCE` on 13 tenant tables, triggers, grants. `deploy/postgres/init/01-roles.sh`: separate owner and app roles with `NOBYPASSRLS`. | `test_postgres_rls.py` (`test_no_tenant_means_zero_rows`, `test_cross_tenant_writes_are_rejected`, `test_api_rejects_cross_tenant_write_even_if_app_filter_were_missing`, …); `test_migrations.py`. These tests need PostgreSQL (`VERDICTUM_TEST_DATABASE_URL`) and run in the CI `backend` and `backend-postgres` jobs. | Done |
| NF-06 | **Keep secrets and document content out of logs and job payloads.** | `backend/verdictum/logging.py` writes JSON logs that carry ids only. Audit details are redacted (`backend/verdictum/services/audit.py`). The SQL engine uses `hide_parameters=True` (`backend/verdictum/db.py`). Invitation tokens are redacted from access logs, and job payloads carry ids only. | `test_audit.py`; `test_middleware.py::test_access_log_redacts_invitation_tokens`; `test_analysis_job.py::test_job_payload_and_run_rows_hold_ids_only`; `test_ai_anthropic_provider.py::test_failures_are_logged_with_request_id_but_never_the_key`. | Done |
| NF-07 | **Supply-chain and static security checks.** | `.github/workflows/ci.yml` runs bandit, `pip-audit`, `npm audit --omit=dev` and a Trivy image scan; its actions are pinned by SHA. `.github/dependabot.yml` covers pip, npm, Actions, Docker and Compose. | The CI configuration. As of 2026-10-17: bandit reports no findings and `pip-audit` reports no known vulnerabilities. | Done |
| NF-08 | **Malware/antivirus scanning** of uploaded files. | Not implemented. | None. | Planned |
| NF-09 | **Independent security review / penetration test.** | Not done. The controls are covered by automated tests, but no external or multi-lens review has taken place. | None. | Planned |
| NF-10 | **Privacy and GDPR considerations**: residency, minimisation, retention, deletion, sub-processors. | **Residency:** self-hosted deployment, and the Bedrock EU option (AI-02). **Minimisation:** ids-only logs and job payloads. **Deletion:** case and document deletion (FR-28). **Retention:** ended sessions are purged after 30 days (`backend/verdictum/worker.py`); the audit log is kept indefinitely. The considerations are written up in [security.md](security.md). | Indirect: the FR-28 and NF-06 tests. | Partial. There is no data-subject export, no configurable retention policy, and no DPA or sub-processor documentation pack. Legal review is the client's responsibility. |

### 4.2 Language, quality and engineering

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| NF-11 | A **Hungarian user interface**, plus English. | Every screen is fully translated into Hungarian: i18next with 11 namespaces in `frontend/src/i18n/locales/{en,hu,hi,mr}/`. Users pick *Magyar* or *English* in the language dropdown (`frontend/src/components/LanguageSwitch.tsx`) on the sign-in page and in the header, or in their profile. The choice is saved on the account (`users.locale`) and on the device. English is the default for the sign-in page and for new accounts (`DEFAULT_LOCALE` in `backend/verdictum/models/tenancy.py`), and the fallback language. Hindi and Marathi are selectable too (`frontend/src/i18n/languages.ts`), as machine translations awaiting native review, marked *MT* in the dropdown ([translations.md](translations.md)); the interface language does not change the language of documents, OCR or AI output. In the Hungarian interface, dates and numbers use Hungarian formats (`frontend/src/i18n/format.ts`). The backend returns machine-readable error codes, which the frontend translates. The prompts ask for answers in Hungarian. Page labels are stored as *3. oldal* and *¶ 12–18*; the English interface shows *3. oldal* as *Page 3* (`frontend/src/i18n/pageLabel.ts`), while prompts and citations keep the stored label. A language picked on the sign-in or invitation page is kept after sign-in and saved to the account (an invitation is accepted with it). | `i18n/__tests__/parity.test.ts` (the keys and placeholders of all four languages are identical; English is the default and fallback); `components/__tests__/LanguageSwitch.test.tsx` (English first; Magyar, Hindi and Marathi selectable and saved to the account; Hindi and Marathi with the *MT* badge); `components/__tests__/ErrorAlert.test.tsx`; `auth/__tests__/AuthProvider.test.tsx`, `pages/__tests__/LoginPage.test.tsx` and `pages/__tests__/InviteAcceptPage.test.tsx` (a language picked before sign-in is kept and saved); `i18n/__tests__/pageLabel.test.ts`; `test_invitations.py` (an invitation accepted in Magyar gives `hu`, without a language `en`), `test_cli_worker.py` and `test_seed.py` (new accounts start in English); `test_templates_render.py::test_hungarian_dates_follow_the_budapest_calendar`; both screenshot galleries ([screenshots.md](screenshots.md)). | Done. Hungarian is fully supported; since 2026-10-19 the interface opens in English until a user picks Magyar. |
| NF-12 | The **Hungarian legal content** (templates, prompts, demo fixtures, glossary) is reviewed by a Hungarian lawyer. | Not done. The content was drafted carefully, and uncertain provisions in the demo fixtures are tagged "(ellenőrizendő)". | None. | Planned |
| NF-13 | **Strong automated testing.** | Backend: about 1,600 pytest tests pass on SQLite. The PostgreSQL-only tests (RLS, migrations, full-text search) and the local-Tesseract test are skipped there; the suite also runs in a PostgreSQL mode. Frontend: 651 Vitest tests in 48 files. Samples: 92 tests (39 Hungarian, 53 Indian set). The CI workflow has the jobs `backend`, `backend-postgres`, `samples`, `frontend` and `docker`. On GitHub Actions all five jobs pass (2026-10-18), including `backend` (95% backend coverage) and `docker` (image builds, Trivy, compose smoke test). | See [testing.md](testing.md). | Done |
| NF-14 | **End-to-end browser tests.** | `frontend/playwright.config.ts` (Chromium; browser locale `en-GB` or `hu-HU` from `E2E_LANG`; Europe/Budapest) and one spec, `frontend/e2e/screenshots.spec.ts` with helpers in `frontend/e2e/support/`. It signs in through the real login form against a seeded stack, opens 23 screens in an English run (22 in a Hungarian run) and checks the seeded content with soft assertions before each screenshot. See [`frontend/e2e/README.md`](../frontend/e2e/README.md). | English set: 23 passed against the local Docker stack (2026-10-19). The Hungarian set was captured earlier that day, before the language dropdown (22 passed). Not run in CI. | Partial. The spec is a screenshot capture, not a functional test suite: no browser test drives upload, analysis, Q&A, drafting, revision or the Word export, and none runs in CI. |
| NF-15 | **Code-quality gates.** | ruff and `mypy --strict` (`backend/pyproject.toml`); eslint and strict `tsc` (`frontend/eslint.config.js`, `tsconfig*.json`). | As of 2026-10-17 all of them are clean (see [testing.md](testing.md)). | Done |
| NF-16 | **Deployable on the firm's own infrastructure**, with TLS. | `docker-compose.yml` with the services `db` (PostgreSQL 17), `migrate`, `api`, `worker` and `web`, plus a `seed` service in the `demo` profile. `backend/Dockerfile`, `frontend/Dockerfile`, `deploy/Caddyfile`, `deploy/postgres/init/01-roles.sh`. Containers run read-only, with `cap_drop: ALL` and as non-root users. | The CI `docker` job runs a compose smoke test in production mode. The stack was also brought up locally in production mode. | Done. The ACME/Let's Encrypt flow with a real public domain was not exercised. The `seed` service (FR-31) ran in the local evaluation profile on 2026-10-19. See [deployment.md](deployment.md). |
| NF-17 | **Operability**: health checks, logs, backups, job and cost monitoring. | `GET /api/health` and `GET /api/ready`; JSON logs with request ids; `deploy/scripts/backup.sh` (`pg_dump` plus the storage, checksummed, optionally encrypted); the job monitor (FR-26); the usage report (FR-23). | `test_middleware.py::test_ready_and_health`, `::test_ready_reports_database_outage`. | Done. See [operations.md](operations.md). |
| NF-18 | A **maintainable architecture** with documented decisions. | A modular monolith (`backend/verdictum/{api,services,ai,security,models,schemas}`), typed contracts, a provider abstraction; the ADRs in [adr/](adr/README.md). | Covered by the test suites per module. | Done |
| NF-19 | The **technology stack** the client asked for: Python, React and the Claude API. | Backend: Python 3.12, FastAPI and SQLAlchemy. Frontend: React 19 with TypeScript, Mantine and TanStack Query. AI: the `anthropic` Python SDK. | `backend/pyproject.toml`; `frontend/package.json`. | Done |
| NF-20 | **Licensing disclosure**, with no copyleft code in the runtime. | No GPL or AGPL in the runtime dependencies. `pypdfium2` was chosen over the AGPL-licensed PyMuPDF. The LGPL `psycopg` is used unmodified and linked dynamically, and the MPL-licensed packages are disclosed. See [third-party.md](third-party.md). | The dependency licence scan recorded for this release (see [third-party.md](third-party.md)). | Done. The repository has **no `LICENSE` file** for Verdictum's own code yet; the licence terms are to be agreed with the client. |
| NF-21 | **Accessibility.** | A skip link, landmark and `aria-*` labels, keyboard shortcuts (Ctrl+Enter to send a question), visually hidden cues in the diff, and `role="status"` / `role="note"` on notices. | Component tests that query by role and accessible name. | Partial. No formal WCAG audit has been done. |
| NF-22 | A **responsive layout** and visual polish. | Mantine grid breakpoints, scroll containers for tables, and a page picker for small screens in the viewer. | Unit and component tests; the screenshots ([screenshots.md](screenshots.md): 23 English, 22 Hungarian), captured in Chromium at 1440 px wide and reviewed by eye. | Partial. Badges keep their full text (theme default), and long legal citations wrap inside their badge; the pages of the case, analysis, Q&A, drafts, templates, account and admin areas were checked at 390 px width for horizontal overflow and cut-off badges (2026-10-19, scripted check, no findings). There has been no broader visual QA on small screens or in other browsers. |
| NF-23 | **Performance and scale.** | Case-scoped indexes; a PostgreSQL job queue with `SKIP LOCKED`; prompt caching; a full-context passage budget with truncation disclosed. | Functional tests only. | Partial. There has been no load testing. Q&A is synchronous inside the request. On SQLite, search scans the case's passages in Python (development only). Under RLS, PostgreSQL uses the case index instead of the full-text GIN index (see [architecture.md](architecture.md)). |

---

## 5. D. Documentation and handover

| ID | Requirement (paraphrased) | Implementation | Verification | Status |
|---|---|---|---|---|
| DH-01 | **Architecture documentation** that explains *why* the design fits, with diagrams. | [architecture.md](architecture.md), [building-blocks.md](building-blocks.md), [data-model.md](data-model.md), [adr/](adr/README.md). | Review. | Done |
| DH-02 | **Security documentation** and a vulnerability reporting policy. | [security.md](security.md) and [`SECURITY.md`](../SECURITY.md). | Review. | Done |
| DH-03 | **Documentation for operators.** | [deployment.md](deployment.md), [operations.md](operations.md). | Review. | Done |
| DH-04 | **Documentation for developers.** | [development.md](development.md), [api.md](api.md), [testing.md](testing.md), [prompts.md](prompts.md), [ai-pipeline.md](ai-pipeline.md). | Review. | Done |
| DH-05 | **Product documentation.** | [vision.md](vision.md), [workflows.md](workflows.md), [glossary.md](glossary.md), and this document. | Review. | Done |
| DH-06 | A **README with screenshots** of the login and the major features. | The [README's Screenshots section](../README.md#screenshots) shows the English interface (the default): the login page first, then eleven main features in workflow order and the language menu. [screenshots.md](screenshots.md) has two galleries with captions: 23 screenshots of the English interface in `docs/images/screenshots-en/` and 22 of the Hungarian interface in `docs/images/screenshots/` (captured before the language dropdown replaced the HU/EN switch). Both were captured from the local Docker stack in offline demo mode with the fictional demo data, by `frontend/e2e/screenshots.spec.ts` (`npm run screenshots` for English, `npm run screenshots:hu` for Hungarian). | Review; the spec runs of 2026-10-19 (English 23 passed, Hungarian 22 passed). | Done |

---

## 6. Behaviour that goes beyond the build specification

These changes from the original build specification are intentional. Each one makes the product
safer or more correct:

- **Stricter quote verification.** A fuzzy match is accepted only if the matched region contains
  every number of the quote (digit-group separators ignored) and the same number of negation words.
  Quotes shorter than 12 or longer than 1,000 normalised characters must match exactly. A quote longer
  than its passage is scored against the whole passage, so that "real sentence plus invented tail" is
  rejected. (`backend/verdictum/ai/verification.py`)
- **Keyed recovery-code hashes.** MFA recovery codes are stored as HMAC-SHA256 hashes rather than
  plain SHA-256, which resists offline brute force.
- **Per-user MFA attempt budget.** The MFA attempt limit applies per user as well as per session.
- **No account-existence oracle.** Unknown e-mail addresses get the same lockout treatment as real
  accounts.
- **Fewer false lockouts.** The per-IP login limit counts only failed attempts, so a whole office
  behind one NAT address is not locked out.
- **Owner-password PDFs.** PDFs that carry only an owner password (print or copy restrictions, common
  in court documents) are accepted. PDFs that need a password to open are still rejected.
- **Upload parsed after authentication.** The upload endpoint parses the multipart body itself, after
  authentication and authorisation, so anonymous clients cannot make the server buffer large files.
- **Truncation and failures are not billed silently.** The structured AI calls use
  `messages.create` with an output format instead of the SDK's `parse()`. This keeps `stop_reason`
  and the usage data, so truncated or refused outputs are detected and their cost is recorded.
- **Final drafts are locked.** Edits and revisions of a final draft return `409 draft_final`.

More detail is in [architecture.md](architecture.md) and [ai-pipeline.md](ai-pipeline.md).

## 7. How to re-verify this matrix

```bash
# Backend (from backend/, using the project venv)
.venv/Scripts/python.exe -m pytest -q                       # Windows; use .venv/bin/python on Linux/macOS
VERDICTUM_TEST_DATABASE_URL=postgresql+psycopg://USER:PASS@HOST:PORT/DB .venv/Scripts/python.exe -m pytest -q -m postgres
# or, from the repository root with Docker: a throwaway PostgreSQL 17 container
make test-pg ARGS="-m postgres"                            # runs deploy/scripts/test-pg.sh

# Frontend (from frontend/)
npm test && npm run lint && npm run typecheck

# Sample documents (from the repository root, with samples/source/requirements.txt installed)
python -m pytest samples/source/tests -q
```

To check a single requirement, run the test files named in its row, e.g.
`.venv/Scripts/python.exe -m pytest tests/test_ai_verification.py -q`.

## 8. Requirement-to-screen map

| Requirement area | Where the client sees it in the product |
|---|---|
| Workspaces, roles, MFA | Login, *Fiók biztonsága*, *Adminisztráció → Felhasználók / Beállítások* |
| Documents, OCR, search | The case's *Dokumentumok* tab and the document viewer |
| Guided analysis | The case's *Elemzés* tab (three steps) |
| Answers with sources | The case's *Kérdések és válaszok* tab and the source drawer |
| Templates and drafting | *Sablonok*; the case's *Tervezetek* tab; the draft editor |
| Word export | *Exportálás Word-be* in the draft editor |
| Cost control and audit | *Használat és költségek*, *Naplózás*, *Feladatok*; the AI-cost tile on the dashboard |

Screenshots of these screens are in [screenshots.md](screenshots.md). A screen-by-screen description is in
[vision.md](vision.md#8-screen-by-screen-walkthrough).

## 9. Traceability conventions

- Every requirement has a stable ID (`FR-`, `AI-`, `NF-`, `DH-`). The IDs never change; if a
  requirement is withdrawn, its row says so.
- Test references give the file and, where useful, the function (`file.py::test_name`). The backend
  test files are in `backend/tests/`; the frontend test paths are relative to `frontend/src/`.
- When the status of a requirement changes, update its row and the summary table in the same commit.

## 10. Not yet implemented: consolidated list

| Item | Rows | Notes |
|---|---|---|
| A button for installing the default categories and templates | FR-31 | The defaults of the firm's legal profile are installed by `python -m verdictum.cli create-admin --install-defaults` or by an administrator with `POST /api/admin/settings/install-defaults` (idempotent, audited `firm.defaults_installed`). The settings screen has no button for it yet (planned for phase 3 of the Hindi/Marathi work). Without them, create the categories in *Settings → Categories* (required before the first case) and build templates in *Templates*. |
| E-mail delivery of invitations | FR-32 | The administrator copies the link instead. |
| Password reset (self-service, or by an administrator or the CLI) | (product backlog) | A user who forgets their password has no supported recovery path: re-inviting fails with `409 email_in_use`, and users cannot be deleted. Today only a manual database change by the operator helps (see [security.md](security.md#known-gaps-and-residual-risks), gap 4). |
| Live evaluation with the real Claude API | AI-06 | All AI behaviour so far was exercised offline. |
| Bedrock verified against AWS | AI-02 | Needs the AWS SDK extras and credentials. |
| Automatic TLS certificates (ACME / Let's Encrypt) with a real public domain | NF-16 | Only the local and internal-CA TLS paths were exercised. |
| Malware scanning of uploads | NF-08 | |
| Independent security review / penetration test | NF-09 | |
| Data-subject export, configurable retention, DPA pack | NF-10 | |
| Review of the Hungarian legal content by a lawyer | NF-12 | |
| Functional Playwright E2E tests, run in CI | NF-14 | Only the screenshot spec exists. |
| Formal accessibility audit, visual QA on small screens and other browsers, load testing | NF-21, NF-22, NF-23 | The 390 px overflow check of 2026-10-19 is a scripted spot check, not a QA pass. |
| Streaming responses for long outputs and Q&A | (product backlog) | All calls are non-streaming. The SDK accepts non-streaming requests up to about 21k `max_tokens`; the default `VERDICTUM_AI_MAX_OUTPUT_TOKENS` is 16,000. |
| AI price and OCR-effort overrides without code changes | (product backlog) | Prices live in `DEFAULT_PRICES` in `backend/verdictum/ai/pricing.py` (`set_price` overrides them from code only); the vision-OCR effort is the constant `OCR_EFFORT` in `backend/verdictum/ai/anthropic_provider.py`. |
| Re-process a document; regenerate a failed draft from the UI | (product backlog) | Today an administrator can retry a *failed* ingest or draft job in *Feladatok*; a document that processed successfully cannot be re-processed. |
| Rendered page previews; `.doc`, image and e-mail inputs; DOCX tables and firm letterhead | (product backlog) | |
| Project `LICENSE` file | NF-20 | To be agreed with the client. |
