# Architecture Decision Records

An Architecture Decision Record (ADR) captures one significant decision: the situation that forced it, what was
decided, what it costs, and which alternatives were rejected and why. Together they explain *why* Verdictum is
built the way it is; [architecture.md](../architecture.md) explains *what* it looks like.

There are 18 records. All of them describe decisions that are implemented in this repository as of 2026-11-04:
ADRs 0001 to 0014 were recorded on 2026-10-17, and ADR 0015 (2026-10-20) added legal profiles and a content
language per document for the Hindi, Marathi and India work. ADR 0009 was amended on 2026-10-19: English became
the default UI language, with Hungarian kept as a full translation. It was amended again on 2026-10-20: Hindi and
Marathi became selectable UI languages (machine translations, lazy-loaded). ADR 0015 amends ADRs 0002, 0005, 0006,
0007, 0009, 0012 and 0014; each of them has a dated "Amendment (2026-10-20, ADR 0015)" section. After a UI test
campaign on 2026-10-27, ADRs 0002 (prefix match in the Hungarian and English search, migration `0003`), 0009
(localised theme, date fields, tab titles) and 0012 (demo fixes) got another dated amendment, and ADRs 0003, 0007,
0008 and 0015 were updated in place (a reload now repairs a `vd_csrf` cookie that no longer matches; the viewer's
page badge uses the per-language OCR threshold; the product owner confirmed the Hindi and Marathi threshold of 83;
the Hungarian search statement gained the prefix match). On 2026-10-28 ADR 0011 got a dated amendment: the
model and effort per AI feature, chosen per firm by its administrator (migration `0004`), and no server-side
fallback for Claude Haiku 5.5. ADR 0016 (2026-11-03) added batch drafting: draft generation through the Message
Batches API at half price, with jobs that wait for their batch (migration `0006`). ADR 0017 (2026-11-04) added
several signed-in accounts per browser (up to three, one active account for the whole browser, no migration); ADR
0003 got a dated amendment that points to it. ADR 0018 (2026-11-04) added the functional end-to-end journeys with
Playwright: a project of their own next to the screenshot specs, run serially against a freshly seeded stack with
the demo provider, not in CI at first; ADR 0009, whose Tests row said that no functional spec existed, got a dated
amendment that points to it. ADR 0018 got an amendment on 2026-11-05: the journeys run in CI weekly and by hand
(`.github/workflows/browser-journeys.yml`); and a second one the same day: 47 journeys after the product owner's
answers (a fresh user per journey on a test stack without rate limits, Firefox and WebKit by hand, axe-core as a new
development dependency, two phone sizes, a test-only CLI step through `E2E_CLI`); and a third on 2026-11-17: the
journeys run on every pull request that changes code, and every new feature ships with a journey or a journey step.

## Index

| # | Title | Status | Area |
|---|---|---|---|
| [0001](0001-modular-monolith.md) | Modular monolith with an API process and a worker process | Accepted | Structure |
| [0002](0002-postgresql-system-of-record-fts-and-job-queue.md) | PostgreSQL as system of record, full-text search and job queue (no Redis or Celery) | Accepted (amended 2026-10-20, 2026-10-27) | Persistence, jobs |
| [0003](0003-server-side-sessions-and-csrf.md) | Server-side opaque sessions with signed CSRF tokens instead of JWTs | Accepted (amended 2026-11-04) | Security |
| [0004](0004-tenant-isolation-app-level-and-rls.md) | Tenant isolation in the application plus PostgreSQL Row-Level Security | Accepted | Security, data |
| [0005](0005-grounding-structured-outputs-quote-verification-citations.md) | Grounding through structured outputs and server-side quote verification; native citations for Q&A | Accepted (amended 2026-10-20) | AI |
| [0006](0006-full-context-first-passage-selection.md) | Full-context-first passage selection without embeddings in v1 | Accepted (amended 2026-10-20) | AI |
| [0007](0007-tesseract-ocr-with-vision-fallback.md) | Local Tesseract OCR with an optional Claude vision fallback | Accepted (amended 2026-10-20) | Ingestion |
| [0008](0008-aes-gcm-encryption-at-rest-hkdf-keys.md) | AES-256-GCM ciphertext envelope with HKDF-derived keys and key ids | Accepted | Security |
| [0009](0009-frontend-react-mantine-tanstack-i18next.md) | React, Mantine, TanStack Query and i18next, Hungarian first | Accepted (amended 2026-10-19, 2026-10-20, 2026-10-27) | Frontend |
| [0010](0010-pypdfium2-instead-of-pymupdf.md) | pypdfium2 instead of the AGPL-licensed PyMuPDF | Accepted | Ingestion, licensing |
| [0011](0011-claude-provider-abstraction-bedrock-eu.md) | Claude through a provider abstraction, with an Amazon Bedrock EU option | Accepted | AI |
| [0012](0012-offline-demo-provider.md) | Offline, deterministic demo provider | Accepted (amended 2026-10-20, 2026-10-27) | AI, development |
| [0013](0013-single-host-docker-compose-behind-caddy.md) | Single-host Docker Compose deployment behind Caddy | Accepted | Deployment |
| [0014](0014-section-based-drafting-with-immutable-versions.md) | Section-based drafting with immutable versions and optimistic concurrency | Accepted (amended 2026-10-20) | Drafting |
| [0015](0015-legal-profiles-and-per-document-content-language.md) | Legal profiles and a content language per document | Accepted | Languages, ingestion, search, AI |
| [0016](0016-batch-drafting-with-waiting-jobs.md) | Batch drafting through the Message Batches API, with jobs that wait | Accepted | AI, jobs, drafting |
| [0017](0017-multiple-signed-in-accounts-per-browser.md) | Several signed-in accounts per browser, with one active account for the whole browser | Accepted | Security, sessions, frontend |
| [0018](0018-functional-end-to-end-tests-with-playwright.md) | Functional end-to-end tests with Playwright | Accepted | Testing, frontend |

## How the decisions fit together

```mermaid
flowchart TB
    a1["0001 Modular monolith"] --> a2["0002 PostgreSQL for data,<br/>search and jobs"]
    a2 --> a4["0004 App filters plus RLS"]
    a3["0003 Cookie sessions and CSRF"] --> a4
    a4 --> a8["0008 AES-GCM with AAD<br/>bound to firm and document"]
    a11["0011 Provider abstraction"] --> a5["0005 Verified quotes and<br/>native citations"]
    a11 --> a12["0012 Demo provider"]
    a6["0006 Full-context-first selection"] --> a5
    a10["0010 pypdfium2"] --> a7["0007 Tesseract plus vision fallback"]
    a7 --> a6
    a5 --> a14["0014 Section-based drafting"]
    a1 --> a13["0013 Compose behind Caddy"]
    a9["0009 React, Mantine, TanStack, i18next"] --> a3
    a15["0015 Legal profiles and a<br/>content language per document"] --> a2
    a15 --> a5
    a15 --> a6
    a15 --> a7
    a16["0016 Batch drafting with<br/>jobs that wait"] --> a2
    a16 --> a14
    a17["0017 Several accounts<br/>per browser"] --> a3
    a17 --> a4
    a18["0018 Functional end-to-end<br/>tests with Playwright"] --> a12
    a18 --> a9
    a18 --> a13
    a15 --> a9
    a15 --> a12
    a15 --> a14
```

## Format

Each record uses the same sections:

- **Status** and date
- **Context**: the forces at play, including client needs and technical constraints
- **Decision**: what was decided, with pointers to the code that implements it
- **Consequences**: what becomes easier and what becomes harder
- **Alternatives considered**: options that were weighed, and why they lost
- **Revisit when**: observable triggers that would justify changing the decision
- **References**: code, tests and related documents

## Adding a record

1. Copy the structure of an existing record into `NNNN-short-title.md` with the next free number.
2. Start with status **Proposed**; change it to **Accepted** when the code implements it.
3. Never rewrite an accepted record to say something else. If a decision changes, add a new record and set the
   old one to **Superseded by NNNN**, so the history of the reasoning stays readable.
4. Add the record to the index above and, if it changes the big picture, to section 9 of
   [architecture.md](../architecture.md).
