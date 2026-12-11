# Verdictum documentation

This folder is the handover documentation for Verdictum v0.1.0. Verdictum is a secure, multi-tenant platform
for analysing and drafting legal documents for law firms in Hungary and India: built first for Hungarian law
firms, with a second legal profile for Indian firms (English, Hindi and Marathi documents). The documents
describe the code in this repository as of **2026-10-17**, with the demo seed and the screenshots added on
**2026-10-19**, the Hindi, Marathi and India legal profile work added from **2026-10-20 to 2026-10-27**, the
fixes of the UI test campaign of **2026-10-27**, and on **2026-10-28** the open-bug fixes, the rupee amounts and the
Claude model and effort per AI feature. Where something is not implemented, they say so plainly.

New here? Read the [project README](../README.md) first. It covers the overview, a quickstart and the status.

## Documents

### Product

| Document | What it covers |
|---|---|
| [screenshots.md](screenshots.md) | Screenshots of the running product with captions: 23 of the English interface (the default), 22 of the Hungarian interface, and 19 of the Indian demo firm with the India legal profile (13 in the English interface, three each in the Hindi and Marathi interfaces). The English and Hungarian galleries are in workflow order: sign-in, dashboard and cases, documents and OCR, guided analysis, Q&A, drafting, templates, administration and account security, plus, in the English set, the language menu with Hindi and Marathi. Captured from the local Docker stack in offline demo mode, with fictional data. |
| [vision.md](vision.md) | The product vision, personas, problems and principles. It walks through the finished product screen by screen with ASCII wireframes and a user journey. It also compares v1 with the full roadmap, and lists success metrics and non-goals. |
| [requirements-traceability.md](requirements-traceability.md) | Every client requirement (paraphrased), traced to the module that implements it, the tests that verify it, and its status (done, partial or planned). Ends with a consolidated "not yet implemented" list. |
| [workflows.md](workflows.md) | End-to-end user workflows, from creating a case to exporting a draft. State machines for documents, analysis runs, draft generation, review status, jobs, invitations, sessions and cases. Who may do what. Administrator routines. |
| [glossary.md](glossary.md) | The Hungarian legal and UI terms used in the product and the docs (for example *ügy*, *keresetlevél*, *ellenkérelem*, *Ptk.*, *tervezet*), with English explanations, and the Indian legal terms of the India profile (for example *plaint*, *vakalatnama*, *JMFC*), with Hindi and Marathi equivalents that still need review. |
| [translations.md](translations.md) | The interface translations (English, Hungarian, Hindi, Marathi): review status per language and namespace, translation rules, the fixed legal terms in Hindi and Marathi, the native-speaker review procedure, the checks in the test suite, fonts and number formats, and bundle sizes. |

### Architecture and design

| Document | What it covers |
|---|---|
| [architecture.md](architecture.md) | arc42 and C4 overview: quality goals, constraints, system context, containers, and sequence diagrams for login with MFA, ingestion and OCR, analysis, Q&A, drafting, revision and DOCX export. Also deployment, cross-cutting concepts, **why this architecture fits Verdictum** (with the alternatives considered), and risks and technical debt. |
| [building-blocks.md](building-blocks.md) | The building-block view at three levels: containers; backend and frontend packages; and the ingestion pipeline, AI layer, drafting and auth/security in detail. For each block: its responsibility, key files, interfaces, dependencies and owning tests. |
| [data-model.md](data-model.md) | ER diagrams for all 20 tables, a catalogue of every table, tenant scoping and Row-Level Security, the shapes of the JSON columns (analysis results, draft versions and more), and retention and deletion behaviour. |
| [adr/README.md](adr/README.md) | 18 Architecture Decision Records. Each gives the context, the decision, its consequences and the alternatives that were considered. |
| [design/indic/README.md](design/indic/README.md) | The design of the Hindi, Marathi and India legal profile work (decisions, schema, test plan, work packages) and its status per phase. A planning document: where it disagrees with the code or these docs, the code and these docs are right. |

### AI

| Document | What it covers |
|---|---|
| [ai-pipeline.md](ai-pipeline.md) | The provider abstraction (Claude API, Amazon Bedrock, offline demo), models and effort, structured outputs, native citations, prompt caching, context selection and the token budget, prompt-injection defences, the quote-verification algorithm, review flags, cost tracking and budgets, error handling, and how demo mode behaves. |
| [ai-costs.md](ai-costs.md) | Which actions call Claude and cost money and which are free, the model and effort per feature (deployment defaults and the firm administrator's choice), failures, retries, caching and budgets (including what a lawyer can still do once the firm's budget is used up), the official prices of Opus 5.5, Sonnet 5.5 and Haiku 5.5, and a cost estimate in US$ and rupees for a sample workload, with the estimated cost of cheaper model mixes and how to replace the estimate with real numbers. |
| [prompts.md](prompts.md) | Every prompt file: its id, version, purpose, placeholders, where it is used and its output schema. Also prompt design rules, how to change and version a prompt, and evaluation guidance. |

### Building, running and operating

| Document | What it covers |
|---|---|
| [development.md](development.md) | Local setup on Windows, macOS and Linux; running the API, worker and web app; demo mode; creating the first firm and admin with the real CLI; Tesseract OCR on a developer machine (with the Hindi and Marathi models); project structure; coding conventions; i18n rules; checklists for common changes. |
| [api.md](api.md) | The HTTP API reference (78 operations) grouped by area, with the access level for each. Conventions for cookies, CSRF, the error envelope, pagination and rate limits. The error-code catalogue and the audit actions. |
| [testing.md](testing.md) | Test strategy, what each suite covers, the catalogue of security tests, and how to run everything (SQLite, PostgreSQL with RLS and migrations, frontend, the functional Playwright journeys in a browser, linters and scanners). Also the Hindi and Marathi OCR proof, the CI pipeline, test data, coverage and known gaps. |
| [open-bugs.md](open-bugs.md) | Open bugs and known defects whose fix was deferred, each with a stable id (OB-n), its status, impact, how to reproduce it, a workaround and the proposed fix. What is not tested yet is in [testing.md §13](testing.md#13-gaps-and-next-steps), planned work in the [roadmap](../README.md#status-and-roadmap). |
| [follow-ups.md](follow-ups.md) | Follow-ups of finished work: features, improvements and clean-ups that were proposed or found in a review or test but not built yet, each with a stable id (FU-n), what happens today, why it matters, a proposal, a rough size and how to check it once done. |
| [pull_request_template.md](pull_request_template.md) | The template GitHub fills into a pull request opened on the website: the title with its OB or FU ids, what changed, why, how it was tested, a checklist of this repository's rules (migrations and RLS, Hungarian behaviour, locale bundles, no paid AI calls) and the local checks, with and without make. |
| [deployment.md](deployment.md) | Production deployment with Docker Compose: every environment variable (including the OCR language allow-list), TLS with Caddy, database roles and migrations (the database must be UTF-8), choosing the Claude API or Bedrock (with notes for Indian firms on Bedrock regions and the DPDP Act), bootstrapping the first admin, scaling, and backup and restore. |
| [operations.md](operations.md) | The maintenance runbook: health and readiness (including the OCR language packs and self-test), logs and request ids, the job monitor, usage and budgets, user administration, key rotation, dependency updates, upgrades, data deletion requests, troubleshooting (including the document language warnings) and incident response basics. |
| [third-party.md](third-party.md) | Every runtime and build dependency with its version and licence, the system packages in the Docker images, fonts, and external services with their data flows and cost notes. Includes the results of the copyleft check. |

### Security

| Document | What it covers |
|---|---|
| [security.md](security.md) | Security principles, assets, actors and trust boundaries, a STRIDE threat model, and a control catalogue that names the code and test for each control. Also tenant isolation, authentication, the authorization matrix, upload hardening, encryption and key management, OWASP Top 10 for LLM Applications (2025), GDPR considerations and, for India-profile firms, a note on India's DPDP Act and Rules, audit, known gaps and a production hardening checklist. |
| [../SECURITY.md](../SECURITY.md) | How to report a vulnerability, with a summary of the controls. |

### Other READMEs in the repository

| File | What it covers |
|---|---|
| [../CLAUDE.md](../CLAUDE.md) | Guidance for AI coding agents: where the work lists and the product owner's decisions are, repository layout, commands, non-negotiable invariants, the languages model, AI settings and costs, the pull-request and merge flow, and local pitfalls. |
| [../frontend/README.md](../frontend/README.md) | Frontend commands, source layout and security rules for contributors. |
| [../frontend/e2e/README.md](../frontend/e2e/README.md) | How to run the Playwright specs against a seeded stack: the 51 functional journeys (`functional/`, `npm run e2e`; Firefox and WebKit by hand with `npm run e2e:browsers`) with the stack they need (rate limits off, `E2E_CLI` for the CLI step, `E2E_MAIL_API` for the mail catcher), their data policy (a freshly seeded stack of their own, never the one used for the screenshots), the branches of the scan journeys (Tesseract, none, or the demo provider's simulated AI vision), accessibility with axe, the phone sizes, and the defaults the product owner can change; and the specs that capture the screenshots (`screenshots.spec.ts` for the Hungarian demo firm, `screenshots-in.spec.ts` for the Indian one); the screenshot baselines of five key screens (`visual/`, `npm run e2e:visual`, by hand and in the CI workflow *Browser journeys*: masks, tolerance, when to update, one set per operating system, the Linux set written on the CI runner); the demo accounts, and the conventions for browser specs. |
| [../samples/README.md](../samples/README.md) | The fictional Hungarian sample case (five documents), in Hungarian and English. Covers its built-in evidence gaps and how to regenerate it. |
| [../samples/in/README.md](../samples/in/README.md) | The fictional Indian sample case (a cheque-dishonour matter; documents in English, Hindi and Marathi, one a scanned Marathi page), the name collision check, and how the files are generated and verified. |

## Reading order by audience

### Client and product owner

You are evaluating whether the build meets the brief and how the finished product will work.

1. [../README.md](../README.md): the pitch, highlights, screenshots, requirement coverage and status.
2. [screenshots.md](screenshots.md): every screen of the running product, with captions.
3. [vision.md](vision.md): what the product looks like, screen by screen, and what v1 delivers compared with the
   full product.
4. [requirements-traceability.md](requirements-traceability.md): each requirement, with its evidence and its
   honest status.
5. [workflows.md](workflows.md): how lawyers and administrators work in it day to day.
6. [architecture.md §10](architecture.md#10-why-this-architecture-fits-verdictum): why the technical choices fit
   a law firm.
7. [security.md, "At a glance"](security.md#at-a-glance) and
   [Privacy and GDPR considerations](security.md#privacy-and-gdpr-considerations) and, for Indian firms,
   [India: DPDP Act and Rules](security.md#india-dpdp-act-2023-and-dpdp-rules-2025).
8. [glossary.md](glossary.md), whenever a Hungarian or an Indian legal term needs explaining.

### Developer joining the project

1. [development.md](development.md): get the app running locally in demo mode.
2. [architecture.md](architecture.md), then [building-blocks.md](building-blocks.md): the big picture, then where
   each piece of code lives.
3. [adr/README.md](adr/README.md): the reasoning behind the main decisions. Read these before you change them.
4. [data-model.md](data-model.md) and [api.md](api.md): the contracts.
5. [ai-pipeline.md](ai-pipeline.md) and [prompts.md](prompts.md): before you touch anything under
   `backend/verdictum/ai/`.
6. [testing.md](testing.md): how to run and extend the suites.
7. [security.md](security.md): the controls your change must not weaken.
8. [open-bugs.md](open-bugs.md) and [follow-ups.md](follow-ups.md): the open defects (OB-n) and the follow-up work
   (FU-n); [design/indic/USER_DECISIONS.md](design/indic/USER_DECISIONS.md): the product owner's decisions,
   verbatim.

### Operator deploying and running it

1. [deployment.md](deployment.md): install, configure, enable TLS, bootstrap the first admin, back up.
2. [security.md, Production hardening checklist](security.md#production-hardening-checklist): work through it
   before go-live.
3. [operations.md](operations.md): the day-to-day runbook and troubleshooting.
4. [third-party.md](third-party.md): what runs in the images and which external services receive data.
5. [architecture.md §7](architecture.md#7-deployment-view): the deployment view.

### Security reviewer

1. [security.md](security.md): the threat model, controls (each with code and test), known gaps and residual
   risks.
2. [adr/0004](adr/0004-tenant-isolation-app-level-and-rls.md), [adr/0003](adr/0003-server-side-sessions-and-csrf.md),
   [adr/0008](adr/0008-aes-gcm-encryption-at-rest-hkdf-keys.md) and
   [adr/0005](adr/0005-grounding-structured-outputs-quote-verification-citations.md): the security-relevant
   decisions.
3. [data-model.md §5](data-model.md#5-tenant-isolation-and-row-level-security): RLS coverage and exemptions.
4. [api.md](api.md): the access level and error behaviour of every endpoint.
5. [ai-pipeline.md §7](ai-pipeline.md#7-prompt-injection-defences) and [§9](ai-pipeline.md#9-grounding-verification):
   prompt-injection defences and grounding verification.
6. [testing.md](testing.md): the security test catalogue and how to reproduce it, including the PostgreSQL RLS tests.
7. [third-party.md](third-party.md): dependencies, licences and supply-chain controls.
8. [../SECURITY.md](../SECURITY.md): how to report findings.

## How the documents relate

```mermaid
flowchart TB
    readme["README.md<br/>overview and quickstart"] --> vision["vision.md<br/>product"]
    readme --> shots["screenshots.md<br/>screen gallery"]
    readme --> arch["architecture.md<br/>why and how"]
    readme --> sec["security.md<br/>controls and gaps"]
    vision --> trace["requirements-traceability.md"]
    vision --> wf["workflows.md"]
    arch --> bb["building-blocks.md"]
    arch --> dm["data-model.md"]
    arch --> adr["adr/"]
    arch --> aip["ai-pipeline.md"]
    aip --> prompts["prompts.md"]
    bb --> dev["development.md"]
    dev --> api["api.md"]
    dev --> test["testing.md"]
    sec --> dep["deployment.md"]
    dep --> ops["operations.md"]
    dep --> tp["third-party.md"]
```

## Conventions used in these documents

- **Paths** are relative to the repository root (for example `backend/verdictum/api/deps.py`), unless a document
  says otherwise. Links between documents are relative, so they also work in a local checkout.
- **Status labels.** *Done* or *[Built]* means implemented and covered by automated tests. *Partial* means
  implemented with a stated limitation. *Planned* or *[Roadmap]* means not implemented yet. Most documents end
  with a "not yet implemented", "known gaps" or "risks" section. The consolidated list is
  [requirements-traceability.md §10](requirements-traceability.md#10-not-yet-implemented-consolidated-list).
- **Numbers** (test counts, coverage, the number of API operations, dependency versions) are as of
  2026-10-17 to 2026-10-27 and were checked against the code, local test runs and GitHub Actions runs. If the
  code changes, update the numbers in [../README.md](../README.md), [testing.md](testing.md),
  [requirements-traceability.md](requirements-traceability.md), [vision.md](vision.md), [api.md](api.md),
  [architecture.md](architecture.md), [building-blocks.md](building-blocks.md), [security.md](security.md) and
  [ADR 0009](adr/0009-frontend-react-mantine-tanstack-i18next.md) together.
- **Diagrams** are Mermaid code blocks, which GitHub renders. Keep them small and use conservative syntax.
- **The client's job post** is paraphrased, never quoted. The sample data in `samples/` is entirely fictional.
- **Legal content.** Hungarian and Indian legal terms and statutory references are explained to help readers,
  not to give legal advice. The bundled Hungarian legal content has not yet been reviewed by a Hungarian lawyer,
  and the India content (categories, starter templates, prompts, demo fixtures) not by an Indian advocate.

## Keeping the documentation current

| When you change… | Also update… |
|---|---|
| an endpoint, a role check or an error code | [api.md](api.md), [security.md](security.md) (authorization matrix), [workflows.md](workflows.md) |
| a table, column or JSON shape | [data-model.md](data-model.md) |
| a setting in `backend/verdictum/config.py` or `docker-compose.yml` | `.env.example`, the `x-verdictum-env` block of `docker-compose.yml`, [deployment.md](deployment.md) ([development.md §13.6](development.md#136-adding-or-changing-a-setting)) |
| a prompt file | [prompts.md](prompts.md) (version, placeholders), [ai-pipeline.md](ai-pipeline.md) if the request shape changes |
| an interface string in `frontend/src/i18n/locales/` | [translations.md](translations.md) (review status, fixed terms, key counts) |
| the India categories or starter templates in `backend/verdictum/legal_content/` | [glossary.md §10](glossary.md#10-indian-legal-terms-india-profile-all-verify), [translations.md §4](translations.md#4-fixed-legal-and-product-terms) if a fixed Hindi or Marathi term changes |
| a significant architectural choice | a new ADR in [adr/](adr/README.md); never rewrite an accepted one |
| a local check, a make target or a rule that every pull request must follow | the checklist and the local checks in [pull_request_template.md](pull_request_template.md), [development.md §14](development.md#14-before-you-open-a-pull-request) |
| a dependency in `backend/pyproject.toml` or `frontend/package.json` | [third-party.md](third-party.md), including the licence check |
| a security control or a known gap | [security.md](security.md), [../SECURITY.md](../SECURITY.md) if the summary changes |
| a defect you find but do not fix now, or the fix of a listed one | [open-bugs.md](open-bugs.md) (add an entry, or move it to "Closed" with the date and the change that fixed it) |
| a follow-up feature, improvement or clean-up you leave for later, or the completion of a listed one | [follow-ups.md](follow-ups.md) (add an entry, or move it to "Done" with the date and the pull request) |
| a feature's status | [requirements-traceability.md](requirements-traceability.md), [vision.md](vision.md), [../README.md](../README.md) (status and roadmap) |
| a screen shown in the screenshots, or the demo seed | re-capture with `npm run screenshots` (English set) or `npm run screenshots:in`, `screenshots:in:hi` and `screenshots:in:mr` (the Indian demo firm's set) against the seeded stack; the Hungarian set is kept as published and `npm run screenshots:hu` overwrites it only with `E2E_OVERWRITE_HU_SET=1` ([../frontend/e2e/README.md](../frontend/e2e/README.md)), then check the captions in [screenshots.md](screenshots.md) and [../README.md](../README.md#screenshots) |
| a new feature, or a screen, label, route or seed record that a functional journey uses (since 2026-11-17 the journeys run on every pull request that changes code, the owner's rule of 2026-11-17, [USER_DECISIONS.md](design/indic/USER_DECISIONS.md)) | a new feature ships with unit tests (pytest, Vitest) and a functional journey, or a step in an existing one, that drives it in the browser; a feature without a screen of its own (a worker job, an e-mail, a CLI testing aid) gets a step that checks its visible effect (an e-mail in the Mailpit catcher, a page that shows the result, an audit entry). Before the push, run the affected unit tests and `npm run e2e` against a freshly seeded stack of its own, started with `VERDICTUM_RATE_LIMIT_ENABLED=false`, and update `frontend/e2e/functional/`; the pull request's CI then runs the journeys again (a branch without a pull request: `gh workflow run browser-journeys.yml --ref <branch>`); a new default or owner's choice goes into the table *Defaults you can change* of [../frontend/e2e/README.md](../frontend/e2e/README.md#defaults-you-can-change); a new or changed journey goes into [testing.md §6.1](testing.md#61-functional-browser-journeys-playwright) and [../frontend/e2e/README.md](../frontend/e2e/README.md#functional-journeys) |
