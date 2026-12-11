# Third-party components

This document lists everything Verdictum depends on that it did not write:

- Python and npm packages, with versions and licences;
- the system packages inside the Docker images;
- fonts;
- build and CI tooling;
- the external services that receive data at runtime.

It also records the copyleft check for this release.

> **Status (as of 2026-10-17).** The versions are the ones installed in the development environment
> (`backend/.venv` and `frontend/node_modules`). Licences were read from the installed package metadata,
> `frontend/package-lock.json` and the Debian copyright files. The entries for Hindi and Marathi (the Tesseract
> language packs, the Devanagari fonts and the Shree-Lipi test encoder) were checked on 2026-10-26 and 2026-10-27,
> and the frontend counts were taken again on 2026-10-27, after `@mantine/dates` was added. On 2026-11-03 the
> Hindi model of the backend image became the `tessdata_best` `script/Devanagari` model (Apache-2.0, §9). On
> 2026-12-11 the backend image added the `tessdata_best` `mar` model as `mar_best` (Apache-2.0, §9).
> On 2026-10-28 the npm versions were brought up to date after the Dependabot minor-version update
> (PR #20, 13 packages). It added or removed no package and changed no licence, so the package counts in §6
> and §12 still hold.
> The licence notes are engineering information to support the client's own review. **They are not legal advice.**

Related documents: [Security](security.md) (sub-processors, supply-chain controls) ·
[Deployment](deployment.md) · [Operations](operations.md) (dependency updates) ·
[ADR 0010: pypdfium2 instead of PyMuPDF](adr/0010-pypdfium2-instead-of-pymupdf.md) ·
[ADR 0011: Claude provider abstraction](adr/0011-claude-provider-abstraction-bedrock-eu.md)

## Contents

1. [Summary and licence policy](#1-summary-and-licence-policy)
2. [Backend runtime dependencies](#2-backend-runtime-dependencies)
3. [Backend transitive runtime dependencies](#3-backend-transitive-runtime-dependencies)
4. [Optional backend dependencies](#4-optional-backend-dependencies)
5. [Backend development and test tooling](#5-backend-development-and-test-tooling)
6. [Frontend runtime dependencies](#6-frontend-runtime-dependencies)
7. [Frontend development and build tooling](#7-frontend-development-and-build-tooling)
8. [Fonts](#8-fonts)
9. [Container images and system packages](#9-container-images-and-system-packages)
10. [CI, registries and host tools](#10-ci-registries-and-host-tools)
11. [External services](#11-external-services)
12. [Copyleft check: method and results](#12-copyleft-check-method-and-results)
13. [Obligations and open items](#13-obligations-and-open-items)

---

## 1. Summary and licence policy

**Verdictum's own licence.** Verdictum is proprietary. `backend/pyproject.toml` declares `license = { text =
"Proprietary" }`, `frontend/package.json` declares `"license": "UNLICENSED"`, and both images carry the label
`org.opencontainers.image.licenses="Proprietary"`. The repository has no `LICENSE` file yet; it is to be agreed
with the client.

**Policy.** Because Verdictum is delivered as proprietary software that users reach over a network, the runtime
follows three rules:

- no strong-copyleft (GPL, AGPL, SSPL) library may be **linked into or imported by** Verdictum's code;
- weak copyleft is acceptable when it is used unmodified as a separate, replaceable library (LGPL), or when it
  is confined to development and build tooling (MPL-2.0);
- AGPL-licensed PyMuPDF was deliberately avoided in favour of `pypdfium2`
  ([ADR 0010](adr/0010-pypdfium2-instead-of-pymupdf.md)).

**Results of the check:**

| Scope | Packages | Copyleft found | Assessment |
|---|---|---|---|
| Backend runtime (closure of `verdictum`'s dependencies, as resolved on the Windows development machine; see §3 for the Linux differences) | 48 Python distributions (17 direct) | `psycopg` 3.3.6 and `psycopg-binary` 3.3.6: **LGPL-3.0-only** | Used unmodified, as a separately installed and replaceable Python package |
| Backend dev environment (all of `backend/.venv`) | 92 distributions | `certifi` 2026.7.22 and `pathspec` 1.1.1: **MPL-2.0** | Development and test tooling only, not in the runtime closure (see §5) |
| Frontend production closure (`package-lock.json`, non-dev) | 122 npm packages | none | All permissive, plus the OFL-1.1 Inter and Noto Sans Devanagari fonts |
| Frontend installed tree (`node_modules`) | 363 installed packages (348 top-level, plus 15 nested copies; the two axe packages of 2026-11-05 added to the scan of 2026-10-27) | `lightningcss` 1.33.0 and its platform binary, `@axe-core/playwright` 4.14.0 and `axe-core` 4.14.0: **MPL-2.0** | Build-time and test-time only (Vite; the browser journeys). Not shipped in the bundle. |
| Backend image system packages | Debian 12 base + 58 packages from the Tesseract install, plus the `tessdata_best` Hindi model file and (since 2026-12-11) the `tessdata_best` Marathi model file `mar_best` | LGPL libraries and `libgomp` (GPL-3+ with the GCC Runtime Library Exception) | Unmodified distribution packages used by the separate `tesseract` program, not by Verdictum's code (see §9) |

**No GPL or AGPL package is in the Python or npm runtime dependencies.**

---

## 2. Backend runtime dependencies

These are the direct dependencies from `[project.dependencies]` in `backend/pyproject.toml`. "Installed" means the
version in the development virtualenv on 2026-10-17.

| Package | Requirement | Installed | Licence | Used for |
|---|---|---|---|---|
| fastapi | `>=0.143` | 0.143.3 | MIT | HTTP API framework (`backend/verdictum/api/`) |
| uvicorn | `[standard]>=0.54` | 0.54.0 | BSD-3-Clause | ASGI server for the `api` container |
| sqlalchemy | `>=2.1` | 2.1.5 | MIT | ORM and SQL (`backend/verdictum/models/`, `db.py`) |
| alembic | `>=1.20` | 1.20.0 | MIT | Schema migrations (`backend/alembic/`) |
| psycopg | `[binary]>=3.3` | 3.3.6 | **LGPL-3.0-only** | PostgreSQL driver. The binary wheel bundles `libpq`. |
| pydantic | `>=2.14` | 2.14.1 | MIT | Request and response schemas, AI output schemas |
| pydantic-settings | `>=2.16` | 2.16.0 | MIT | `Settings` from `VERDICTUM_*` environment variables (`backend/verdictum/config.py`) |
| python-multipart | `>=0.0.32` | 0.0.32 | Apache-2.0 | Multipart parsing of document uploads |
| argon2-cffi | `>=25.1` | 25.1.0 | MIT | Argon2id password hashing (`backend/verdictum/security/passwords.py`) |
| pyotp | `>=2.10` | 2.10.0 | MIT | TOTP two-step verification (`backend/verdictum/security/mfa.py`) |
| cryptography | `>=50.0` | 50.0.2 | Apache-2.0 OR BSD-3-Clause | AES-256-GCM and HKDF (`backend/verdictum/security/crypto.py`, `config.py`) |
| anthropic | `>=1,<2` | 1.15.0 | MIT | Claude API and Amazon Bedrock client (`backend/verdictum/ai/anthropic_provider.py`) |
| pypdfium2 | `>=5.14` | 5.14.0 | BSD-3-Clause, Apache-2.0, plus the licences of its bundled components | PDF text extraction and page rendering for OCR. It bundles a PDFium build. |
| pillow | `>=13.0` | 13.0.0 | MIT-CMU | Image handling for OCR |
| pytesseract | `>=0.3.13` | 0.3.13 | Apache-2.0 | Runs the `tesseract` program as a separate process |
| python-docx | `>=1.2` | 1.2.0 | MIT | DOCX text extraction and the Word exports (`backend/verdictum/services/docx_export.py`, `docx_export_results.py`) |
| rapidfuzz | `>=3.14` | 3.14.6 | MIT | Fuzzy quote matching in grounding verification (`backend/verdictum/ai/verification.py`) |

**Components bundled in pypdfium2.** The wheel ships the licence texts of its PDFium build in its `dist-info`
folder. In the Windows x64 wheel that was inspected, they cover:

- PDFium and pdfium-binaries;
- abseil, AGG 2.3, fast_float, FreeType (used under the FreeType License), ICU, Little CMS, libjpeg-turbo,
  OpenJPEG, libpng, llvm-libc, simdutf and zlib.

All of these are permissive. The Linux wheel that the Docker image installs ships its own equivalent list.

**Reproducibility.** The backend image installs the newest wheels that satisfy these lower bounds when the image
is built (`backend/Dockerfile`, wheels only: `--only-binary=:all:`). Versions inside an image can therefore be
newer than this table. A hashed lock file is a recommended next step ([security.md](security.md#known-gaps-and-residual-risks), gap 14).

---

## 3. Backend transitive runtime dependencies

This is the closure of the dependencies above, as resolved in the development environment, without the
direct packages. The last column names the package that brings each one in.

| Package | Installed | Licence | Required by |
|---|---|---|---|
| annotated-doc | 0.0.5 | MIT | fastapi |
| annotated-types | 0.8.0 | MIT | pydantic |
| anyio | 4.15.1 | MIT | starlette, anthropic |
| argon2-cffi-bindings | 26.1.0 | MIT | argon2-cffi |
| cffi | 2.1.1 | MIT-0 | argon2-cffi-bindings, cryptography |
| click | 8.5.0 | BSD-3-Clause | uvicorn |
| docstring_parser | 0.18.0 | MIT | anthropic |
| h11 | 0.16.0 | MIT | uvicorn, httpcore2 |
| httpcore2 | 2.13.1 | BSD-3-Clause | httpx2 |
| httptools | 0.9.0 | MIT | uvicorn `[standard]` |
| httpx2 | 2.13.1 | BSD-3-Clause | anthropic |
| idna | 3.20 | BSD-3-Clause | anyio, httpx2 |
| jiter | 0.17.0 | MIT | anthropic |
| lxml | 6.1.3 | BSD-3-Clause | python-docx |
| Mako | 1.4.3 | MIT | alembic |
| MarkupSafe | 3.0.4 | BSD-3-Clause | Mako |
| opentelemetry-api | 1.45.1 | Apache-2.0 | fastapi, anthropic |
| packaging | 26.3 | Apache-2.0 OR BSD-2-Clause | pytesseract |
| psycopg-binary | 3.3.6 | **LGPL-3.0-only** | psycopg `[binary]` |
| pycparser | 3.11 | BSD-3-Clause | cffi |
| pydantic_core | 2.50.1 | MIT | pydantic |
| python-dotenv | 1.2.4 | BSD-3-Clause | pydantic-settings, uvicorn `[standard]` |
| PyYAML | 6.0.3 | MIT | uvicorn `[standard]` |
| sniffio | 1.3.1 | MIT OR Apache-2.0 | anthropic |
| starlette | 1.8.0 | BSD-3-Clause | fastapi |
| truststore | 0.10.5 | MIT | httpx2, httpcore2 |
| typing_extensions | 4.16.0 | PSF-2.0 | anyio, pydantic and others |
| typing-inspection | 0.4.4 | MIT | pydantic |
| tzdata | 2026.5 | Apache-2.0 | psycopg (Windows only) |
| watchfiles | 1.3.0 | MIT | uvicorn `[standard]` |
| websockets | 17.2 | BSD-3-Clause | uvicorn `[standard]` |

Notes:

- **Platform differences.** On Linux, `uvicorn[standard]` also installs `uvloop` (MIT OR Apache-2.0), so it is in
  the Docker image but not in the Windows development environment. `tzdata` works the other way round: `psycopg`
  requires it only on Windows (`sys_platform == "win32"`), so it is not in the image.
- **No telemetry.** `opentelemetry-api` is only the no-op tracing API. No OpenTelemetry SDK or exporter is
  installed, so nothing is exported.

---

## 4. Optional backend dependencies

| Package | Licence | When it is needed | Status |
|---|---|---|---|
| `boto3` and `botocore`, for example through the SDK's `anthropic[bedrock]` extra | Apache-2.0 | `VERDICTUM_LLM_PROVIDER=bedrock` with AWS credentials (`make_bedrock_client` in `backend/verdictum/ai/anthropic_provider.py` creates an `AnthropicBedrockMantle` client, which signs each request with SigV4 through `botocore`) | **Not part of the default install or the image.** Without them the Bedrock client is still created, but the first request fails with `ModuleNotFoundError: No module named 'botocore'`. That error is not mapped to an AI error, so a job fails with `internal_error` and Q&A returns HTTP 500. A Bedrock API key (`AWS_BEARER_TOKEN_BEDROCK`) avoids `boto3`, but `docker-compose.yml` does not pass that variable yet. The Bedrock path has not been exercised against AWS. See [ai-pipeline.md §2](ai-pipeline.md#2-provider-abstraction). |

---

## 5. Backend development and test tooling

This is the `[dev]` extra (`pip install -e ".[dev]"`). None of it is installed in the Docker image.

| Package | Installed | Licence | Used for |
|---|---|---|---|
| pytest | 9.1.1 | MIT | Test runner |
| pytest-cov | 7.1.0 | MIT | Coverage (`coverage` 7.16.2, Apache-2.0) |
| httpx | 0.28.1 | BSD-3-Clause | The FastAPI/Starlette `TestClient` |
| ruff | 0.17.1 | MIT | Lint and formatting |
| mypy | 2.4.0 | MIT | Static typing (`--strict`) |
| bandit | 1.9.4 | Apache-2.0 | Python security linter |
| pip-audit | 2.10.1 | Apache-2.0 | Known-vulnerability scan of the installed packages |
| reportlab | 5.0.1 | BSD | Builds test PDFs in `backend/tests/fixtures/ingestion/builders.py` |

**MPL-2.0 packages in the development environment.** The full virtualenv has 92 distributions. Two of them are
MPL-2.0, and both are development-only:

- `certifi` 2026.7.22, required by `httpx`, `httpcore` and `requests` (the last comes in through `pip-audit`);
- `pathspec` 1.1.1, required by `mypy`.

Neither is in the runtime closure (§3). The runtime HTTP stack of the Anthropic SDK (`httpx2`, `httpcore2`)
depends on `truststore` (MIT), not on `certifi`.

**Sample-document tooling.** `samples/source/requirements.txt` holds tooling that is used only to regenerate
and verify the files in `samples/`. It is not an application dependency.

| Package | Pinned version |
|---|---|
| python-docx | 1.2.0 |
| pypdf | 6.21.0 |
| pypdfium2 | 5.14.0 |
| pillow | 13.0.0 |
| numpy | 2.5.4 |
| pytest | 9.1.1 |

The generator also needs Google Chrome or Chromium, for headless printing, and the Times New Roman and Arial
fonts. On Linux the Liberation fonts can stand in (see [§8](#8-fonts)). The Indian set (`samples/source/in/build_in.py`)
also needs the Noto Serif Devanagari v2.006 font files, which it checks against pinned SHA-256 values (§8).

**Shree-Lipi test encoder (provenance).** `backend/tests/fixtures/ingestion/shree_lipi.py` turns Hindi and
Marathi sentences into Shree-Dev-0714 glyph codes, so that the tests can build synthetic legacy-font PDF text
layers. Shree-Lipi is a font family of Modular Infotech (Pune); no Shree-Lipi font is used, embedded or
shipped. The codes were written by hand for this repository following two public descriptions of the layout, a
"SHREE DEV 0714 to Unicode" converter page and the Shree-Lipi map of libindic's `unicode-conversion-maps`. Neither
source states a licence, so no table was copied and the module keeps only the codes that the fixtures use
(73 table entries and 5 single codes; a test fails when an entry is unused). It is test code only and is not in
any image.

---

## 6. Frontend runtime dependencies

These are the `dependencies` in `frontend/package.json`. They are bundled into the static SPA that Caddy serves.

| Package | Requirement | Installed | Licence | Used for |
|---|---|---|---|---|
| @fontsource/inter | `^5.3.0` | 5.3.0 | OFL-1.1 | Self-hosted Inter font (see [§8](#8-fonts)) |
| @fontsource/noto-sans-devanagari | `^5.3.0` | 5.3.0 | OFL-1.1 | Self-hosted Noto Sans Devanagari font for Hindi and Marathi text (see [§8](#8-fonts)) |
| @mantine/core | `^9.7.3` | 9.7.3 | MIT | UI component library |
| @mantine/hooks | `^9.7.3` | 9.7.3 | MIT | UI hooks |
| @mantine/charts | `^9.7.3` | 9.7.3 | MIT | Charts on the usage and costs page (built on recharts) |
| @mantine/dates | `^9.7.3` | 9.7.3 | MIT | Calendar day fields of the audit log and usage filters, which write the day in the interface language (`frontend/src/features/admin/DayInput.tsx`) |
| @mantine/dropzone | `^9.7.3` | 9.7.3 | MIT | Upload drop zone |
| @mantine/modals | `^9.7.3` | 9.7.3 | MIT | Dialogs and confirmations |
| @mantine/notifications | `^9.7.3` | 9.7.3 | MIT | Toast notifications |
| @tabler/icons-react | `^3.49.0` | 3.49.0 | MIT | Icons |
| @tanstack/react-query | `^5.104.5` | 5.104.5 | MIT | Server state, caching and polling of job-backed resources |
| dayjs | `^1.11.23` | 1.11.23 | MIT | Dates (required by @mantine/dates: month and weekday names of the calendar), with the Hungarian, Hindi and Marathi locales (`frontend/src/i18n/index.ts`; English is built in) |
| diff | `^9.0.0` | 9.0.0 | BSD-3-Clause | Word diff between draft versions |
| i18next | `^26.5.10` | 26.5.10 | MIT | Internationalisation (English, Hungarian, Hindi and Marathi) |
| react-i18next | `^17.1.8` | 17.1.8 | MIT | React bindings for i18next |
| qrcode | `^1.5.4` | 1.5.4 | MIT | Renders the TOTP enrolment QR code in the browser (`frontend/src/features/account/qr.ts`); no external QR service is used |
| react | `^19.3.1` | 19.3.1 | MIT | UI library |
| react-dom | `^19.3.1` | 19.3.1 | MIT | DOM renderer |
| react-router | `^7.18.7` | 7.18.7 | MIT | Routing |
| recharts | `^3.10.1` | 3.10.1 | MIT | Chart engine used by @mantine/charts |

**Production dependency closure.** `frontend/package-lock.json` resolves these 20 packages to **122 packages**.
Entries marked `dev` or `devOptional` are excluded from that count. Their licences are:

| Licence | Packages |
|---|---:|
| MIT | 96 |
| ISC | 18 |
| BSD-3-Clause | 3 (`d3-ease`, `diff`, `react-transition-group`) |
| 0BSD | 1 (`tslib`) |
| OFL-1.1 | 2 (`@fontsource/inter`, `@fontsource/noto-sans-devanagari`) |
| MIT OR CC0-1.0 | 1 (`type-fest`) |
| MIT AND ISC | 1 (`victory-vendor`) |

`typescript` appears in the lockfile as an optional peer of `i18next` and `react-i18next` (`devOptional`). It is a
build tool and does not reach the browser bundle.

---

## 7. Frontend development and build tooling

These are the `devDependencies` in `frontend/package.json`. They are used to build, lint and test the SPA, and
none of them is shipped to the browser.

| Package | Requirement | Installed | Licence | Used for |
|---|---|---|---|---|
| vite | `^8.3.5` | 8.3.5 | MIT | Dev server and production build |
| @vitejs/plugin-react | `^6.1.2` | 6.1.2 | MIT | React support for Vite |
| typescript | `~6.0.3` | 6.0.3 | Apache-2.0 | Type checking (`tsc -b`) |
| vitest | `^5.0.5` | 5.0.5 | MIT | Unit and component test runner |
| jsdom | `^30.1.3` | 30.1.3 | MIT | DOM environment for Vitest |
| @testing-library/react | `^16.3.3` | 16.3.3 | MIT | Component tests |
| @testing-library/dom | `^10.4.2` | 10.4.2 | MIT | Component tests |
| @testing-library/jest-dom | `^7.0.1` | 7.0.1 | MIT | DOM assertions |
| @testing-library/user-event | `^14.6.8` | 14.6.8 | MIT | Simulated user input |
| @playwright/test | `^1.64.1` | 1.64.1 | Apache-2.0 | End-to-end runs against a live stack: the functional journeys in `frontend/e2e/functional/` (since 2026-11-04; 47 since 2026-11-05, 49 since 2026-11-12), the two screenshot specs in `frontend/e2e/` (Hungarian and Indian demo firm), and since 2026-11-12 the screenshot baselines of five key screens in `frontend/e2e/visual/` (`toHaveScreenshot()`). It downloads its own Chromium build (and Firefox and WebKit builds for `npm run e2e:browsers`, by hand). In CI the functional journeys (since 2026-11-05) and the screenshot baselines (since 2026-11-13) run, in Chromium, weekly and by hand, and since 2026-11-17 on every pull request that changes code (`.github/workflows/browser-journeys.yml`). |
| @axe-core/playwright | `^4.14.0` | 4.14.0 | MPL-2.0 | Since 2026-11-05 (the product owner's answer "11a"): the accessibility journeys 47 and 48 in `frontend/e2e/functional/a11y.spec.ts` run axe-core's WCAG 2.0 to 2.2 A and AA rules on the rendered pages. It brings `axe-core` 4.14.0 (MPL-2.0), which it injects into the page under test. Loaded at run time and required: if it cannot be loaded, journeys 47 and 48 fail at their start (`REQUIRE_AXE` in `a11y.spec.ts`). |
| eslint | `^10.13.0` | 10.13.0 | MIT | Lint |
| @eslint/js | `^10.0.1` | 10.0.1 | MIT | ESLint base rules |
| typescript-eslint | `^8.72.0` | 8.72.0 | MIT | TypeScript lint rules |
| eslint-plugin-react-hooks | `^7.1.1` | 7.1.1 | MIT | React hooks rules |
| eslint-plugin-react-refresh | `^0.5.7` | 0.5.7 | MIT | Fast-refresh rules |
| globals | `^17.13.0` | 17.13.0 | MIT | Global variable definitions for ESLint |
| postcss | `^8.5.31` | 8.5.31 | MIT | CSS processing |
| postcss-preset-mantine | `^1.18.0` | 1.18.0 | MIT | Mantine CSS helpers |
| postcss-simple-vars | `^7.0.1` | 7.0.1 | MIT | CSS variables (breakpoints) |
| @types/node | `^24.19.2` | 24.19.2 | MIT | Type definitions |
| @types/qrcode | `^1.5.6` | 1.5.6 | MIT | Type definitions |
| @types/react | `^19.3.0` | 19.3.0 | MIT | Type definitions |
| @types/react-dom | `^19.3.0` | 19.3.0 | MIT | Type definitions |

**MPL-2.0 at build time.** Vite 8 uses `lightningcss` 1.33.0 (MPL-2.0), with a platform-specific binary such as
`lightningcss-win32-x64-msvc`, to process CSS during the build. The tool runs only on the build machine. Its
output, the processed CSS, is not covered by its licence, and the tool itself is not part of the delivered SPA.

**MPL-2.0 at test time.** `@axe-core/playwright` 4.14.0 and `axe-core` 4.14.0 (both MPL-2.0, development
dependencies since 2026-11-05) run only in the browser journeys: Playwright injects axe-core into the page under
test in a test browser. Neither is imported by the application's code or included in the SPA bundle; the web
image's build stage installs them with the other development dependencies (`npm ci --ignore-scripts`), but its final
stage holds only the built SPA. Both are used unmodified. MPL-2.0 is file-level copyleft: it would
matter only if their files were changed and distributed.
The web image installs dependencies with `npm ci --ignore-scripts`, so dependency install scripts are not run.

---

## 8. Fonts

| Font | Where | Licence | How it is used |
|---|---|---|---|
| **Inter** (`@fontsource/inter` 5.3.0) | Web UI | SIL Open Font License 1.1 | Self-hosted: the `latin` and `latin-ext` subsets, weights 400, 500, 600 and 700, imported in `frontend/src/styles/global.css` and bundled into the build. It is served from the same origin (CSP `font-src 'self' data:`), so no font CDN is contacted. |
| **Noto Sans Devanagari** (`@fontsource/noto-sans-devanagari` 5.3.0) | Web UI, Hindi and Marathi text | SIL Open Font License 1.1 | Self-hosted: the `devanagari` subset only, weights 400, 500, 600 and 700 (woff2 about 53 kB per weight), declared with its `unicode-range` in `frontend/src/styles/global.css`, so the browser fetches it only for text that contains Devanagari characters. Second in the font stack after Inter (`frontend/src/theme.ts`), and named in the monospace stack and in the serif stack of the document viewer's page text (`frontend/src/features/documents/DocumentViewer.module.css`) before the generic family, so no system font is needed for Devanagari anywhere (`frontend/src/__tests__/fontStacks.test.ts`). Same origin, so CSP `font-src 'self'` holds. |
| Serif fonts of the document viewer (Georgia, Iowan Old Style, Palatino Linotype, Book Antiqua, Palatino, Times New Roman) | Web UI, page text in the document viewer | n/a | Referenced by name only. Not bundled; a font is used only if it is installed on the viewer's device. |
| System fonts (`system-ui`, Segoe UI, Roboto, Helvetica Neue, Arial; monospace `JetBrains Mono`, `ui-monospace`, …) | Web UI fallbacks (`frontend/src/theme.ts`) | n/a | Referenced by name only. Not bundled; a font is used only if it is installed on the viewer's device. |
| Calibri (body text), Cambria (headings) | Exported DOCX (`BODY_FONT` and `HEADING_FONT` in `backend/verdictum/services/docx_export.py`) | n/a | Referenced by name only and **not embedded**. Word uses the installed fonts or substitutes others. |
| DejaVu (`fonts-dejavu-core`) | Backend image | Bitstream Vera-derived licence (free) | Pulled in by `fontconfig` as a dependency of the Tesseract install. Never served to users. |
| Times New Roman (body text), Nirmala UI (Devanagari) | The filing copy of a draft (`backend/verdictum/services/docx_filing.py`, since 2026-12-11) | n/a | Referenced by name only and **not embedded** in the Word file; Word uses the fonts installed on the reader's computer. |
| Liberation Serif, Sans and Mono 2 (`fonts-liberation2` 2.1.5), Carlito (`fonts-crosextra-carlito`), Caladea (`fonts-crosextra-caladea`) | Backend image, since 2026-12-11 | SIL Open Font License 1.1; Caladea's Debian copyright file also names Apache-2.0 | Metric-compatible stand-ins for Times New Roman, Calibri and Cambria when LibreOffice converts a draft to PDF (`backend/fontconfig/60-verdictum-fonts.conf`). LibreOffice **embeds subsets** of them in the PDF, as the licences allow. |
| Noto Sans Devanagari and Noto Serif Devanagari (`fonts-noto-core` 20201225, only these four files kept) | Backend image, since 2026-12-11 | SIL Open Font License 1.1 | The stand-in for Nirmala UI in the PDF of Hindi and Marathi text; subsets are embedded in the PDF. |
| Times New Roman (subsets) | `samples/*.pdf`, `samples/in/01_legal_notice_s138_en.pdf` | Font vendor's terms | The sample PDFs were printed with headless Chrome and **embed subsets** of Times New Roman, as PDF printing normally does. If the sample files are to be distributed more widely, consider regenerating them with the metric-compatible Liberation fonts (SIL OFL 1.1), which `samples/README.md` already names as the Linux substitute. |
| Noto Serif Devanagari v2.006 (subsets) | `backend/tests/fixtures/ingestion/deva/deva_text_layer_mr.pdf` (embedded subset); named as the complex-script font in `samples/in/*.docx` (not embedded) | SIL Open Font License 1.1 | The only Devanagari font of the Indian samples. Downloaded from the official [notofonts release](https://github.com/notofonts/devanagari/releases/tag/NotoSerifDevanagari-v2.006), pinned by SHA-256 in `samples/source/in/build_in.py` and `samples/in/README.md`, and inlined into the generator's HTML (never installed system-wide). The scanned and OCR-proof PDFs are images and embed no font. |
| Nirmala UI (Windows system font) | Exported DOCX of English, Hindi and Marathi drafts (`COMPLEX_SCRIPT_FONT` in `backend/verdictum/services/docx_export.py`) | n/a | Referenced by name only as the complex-script font and **not embedded**. Word uses the installed font or substitutes another Devanagari font. |

Fonts embedded in the committed sample PDFs (checked on 2026-10-27 by listing each file's `/BaseFont` entries):
`samples/in/01_legal_notice_s138_en.pdf` embeds subsets of Times New Roman (regular, bold, italic);
`backend/tests/fixtures/ingestion/deva/deva_text_layer_mr.pdf` embeds a subset of Noto Serif Devanagari; the
scanned memo `samples/in/03_cheque_return_memo_scanned.pdf` and the OCR proof pages in `samples/ocr-smoke/` are
images and embed no font. The sample DOCX files name Noto Serif Devanagari as their complex-script font and embed
none. Nirmala UI, a Windows system font whose licence does not allow redistributing it with other software
(verify), is in none of them.

---

## 9. Container images and system packages

| Image or stage | Base image | Contents | Licence notes |
|---|---|---|---|
| Backend build stage (discarded) | `python:3.12-slim-bookworm` | Builds a virtualenv from wheels only | Not shipped |
| **Backend runtime** (`api`, `worker`, `migrate`) | `python:3.12-slim-bookworm` (Debian 12, CPython 3.12) | The virtualenv from the build stage and the application source. Tesseract is installed with `apt-get install --no-install-recommends tesseract-ocr tesseract-ocr-hun tesseract-ocr-eng tesseract-ocr-mar`; the Hindi model, and since 2026-12-11 the Marathi cross-check model `mar_best`, are added as files (`ADD --checksum`, see the licence notes). Since 2026-12-11 also LibreOffice Writer without a desktop (`libreoffice-writer-nogui`), `fontconfig` and the fonts of the PDF export (`fonts-liberation2`, `fonts-crosextra-carlito`, `fonts-crosextra-caladea`, and of `fonts-noto-core` only its four Devanagari files), with `--no-install-recommends`, for the PDF export of drafts (§9, "LibreOffice"). `pip` is removed. The image runs as uid 10001. | Python: PSF-2.0. Tesseract 5.3.0 (Debian 5.3.0-2): Apache-2.0. Language data: Debian packages `tesseract-ocr-hun`, `tesseract-ocr-eng` and `tesseract-ocr-mar` (each 1:4.1.0-2, tessdata "fast" models), plus `osd`: Apache-2.0. Hindi (since 2026-11-03, OB-1): `script/Devanagari.traineddata` of [tesseract-ocr/tessdata_best](https://github.com/tesseract-ocr/tessdata_best), commit `e12c65a915945e4c28e237a9b52bc4a8f39a0cec`, SHA-256 `7ffe34c3cf6d512d2713a83c1f7ca580ae19e2e17d2b71c3f70e225652f907ce`, 28,561,664 bytes, saved unmodified as `hin.traineddata`: Apache-2.0. Marathi cross-check (since 2026-12-11, OB-33): `mar.traineddata` of the same repository and commit, SHA-256 `799405456528ffd688bc8173ea9179c0646120436ac35099dccb175c4c70f652`, 13,437,670 bytes, saved unmodified as `mar_best.traineddata`: Apache-2.0. The `hin`, `mar` and `mar_best` models add about 44.1 MB (30.7 MB before 2026-12-11). Leptonica (`liblept5` 1.82.0): BSD-style Leptonica licence. Other libraries: see below. |
| Frontend build stage (discarded) | `node:24-alpine` | `npm ci --ignore-scripts`, then `npm run build` | Not shipped |
| **Web runtime** (`web`) | `caddy:2-alpine` | Caddy, `deploy/Caddyfile` and the built SPA. Alpine packages are upgraded at build time (`apk upgrade`), for security fixes not yet in the base tag. `libcap` is installed only to strip Caddy's file capability (`setcap -r`), then removed in the same layer. The image runs as uid 10002. | Caddy: Apache-2.0. The SPA: see §6. |
| **Database** (`db`) | `postgres:17-alpine` (official image, unmodified) | PostgreSQL 17 and the role script `deploy/postgres/init/01-roles.sh`, mounted read-only | PostgreSQL License (permissive) |
| Mail catcher (`mailpit`, compose profile `mail`; test stacks only, since 2026-11-12) | `axllent/mailpit:v1.32.0`, pinned by digest (the upstream image, unmodified) | Mailpit, which receives the stack's e-mail for the browser journeys and delivers none; not started by a plain `docker compose up` (only with `--profile mail` or when named), run as `nobody`, and not part of a production deployment | Mailpit: MIT. Not built or shipped by Verdictum |

**Libraries that come with Tesseract.** A simulated install on the same base image resolves **58 Debian packages**
in total (the Marathi language data package has no dependencies of its own; `tesseract-ocr-hin`, which had none
either and nothing depends on, was dropped on 2026-11-03, so the 59 of before became 58). Apart from Tesseract
itself and Leptonica, they fall into these groups:

- **image codecs:** libjpeg-turbo, libpng, libtiff, libwebp, OpenJPEG, giflib, JBIG-KIT, LERC, libdeflate;
- **text rendering:** FreeType, fontconfig, HarfBuzz, Pango, Cairo, Pixman, FriBidi, Graphite2, libthai and
  libdatrie;
- **general libraries:** GLib, ICU, libxml2, libarchive, Expat, Brotli, libbsd;
- **networking libraries pulled in through libarchive and libcurl:** libcurl, libssh2, librtmp, nghttp2, libpsl,
  OpenLDAP and Cyrus SASL client libraries;
- **X11 client libraries;**
- **libgomp** (the OpenMP runtime);
- **the DejaVu fonts.**

Most of these are permissive. Several are LGPL-2.1+, among them GLib, Pango, FriBidi, libthai, libdatrie, librtmp
and Cairo (LGPL-2.1 or MPL-1.1). `libgomp` is GPL-3+ with the GCC Runtime Library Exception. Three facts matter
for the assessment:

- these are **unmodified Debian packages**;
- they are loaded by the `tesseract` and Leptonica binaries, which `pytesseract` runs as a **separate process**.
  Verdictum's Python code does not link against them;
- their full licence texts ship inside the image under `/usr/share/doc/<package>/copyright`.

**LibreOffice (since 2026-12-11).** The PDF export of drafts runs Debian's LibreOffice 7.4.7
(`libreoffice-writer-nogui` 4:7.4.7-1+deb12u14 with `libreoffice-core-nogui`, `libreoffice-common`, `ure`, the
`libuno-*` libraries and `fonts-opensymbol`) as a **separate process** (`backend/verdictum/services/pdf_export.py`):
Verdictum's code does not link against it. LibreOffice is MPL-2.0, with parts under Apache-2.0 and other permissive
or weak-copyleft licences, as its Debian copyright file lists; the packages are unmodified, and their licence texts
ship inside the image under `/usr/share/doc/<package>/copyright`. The program takes about 197 MB
(`/usr/lib/libreoffice`), and the backend image holds 244 Debian packages in all (counted on 2026-12-11 in an image
built from the branch of the PDF export). The fonts it uses are in [§8](#8-fonts).

**Operating-system userland.** Like any Linux base image, the Debian and Alpine bases contain GPL-licensed
operating-system tools, for example Bash and coreutils on Debian, and BusyBox on Alpine. These are separate programs,
not part of Verdictum. If the operator builds the images from this repository, nothing is redistributed. If built
images are handed to third parties, the source-availability terms of those distributions apply, as they would
for any container image.

**Not produced today: a software bill of materials (SBOM).** CI scans both images with Trivy for known
vulnerabilities (CRITICAL with a fix available fails the build) but does not publish an SBOM. Generating a
CycloneDX or SPDX SBOM per release, for example with `trivy image --format cyclonedx`, is a recommended next step.

---

## 10. CI, registries and host tools

| Component | Licence | Role |
|---|---|---|
| GitHub Actions in `.github/workflows/ci.yml` and `browser-journeys.yml`: `actions/checkout` v7.0.1, `actions/setup-python` v7.0.0, `actions/setup-node` v7.1.0, `actions/upload-artifact` v7.0.2, `docker/setup-buildx-action` v4.4.1, `docker/build-push-action` v7.4.0, `aquasecurity/trivy-action` v0.36.0 | Publishers' licences | CI. Every action is pinned to a full commit SHA, with the version in a comment. The workflow token is read-only. |
| Trivy (via `trivy-action`) | Apache-2.0 | Container vulnerability scan. It downloads its vulnerability database in CI. |
| Dependabot (`.github/dependabot.yml`) | GitHub service | Weekly update PRs for pip, npm, GitHub Actions, the Dockerfile base images and the compose `postgres` image |
| Docker Hub, PyPI, the npm registry and Debian mirrors | n/a | Package sources at build time only. A running stack does not contact them. |
| Docker Engine with Compose v2 | Apache-2.0 | Runs the stack. Docker Desktop, which developers typically use on Windows and macOS, has its own subscription terms for larger organisations. A Linux server running Docker Engine does not need it. |
| GNU make (optional) | GPL-3.0 | Developer task runner (`Makefile`). It is a separate host tool and is not distributed. |
| `openssl` or Python `secrets` | Apache-2.0 / PSF-2.0 | Generating secrets (`.env.example`) |
| `age` (optional) | BSD-3-Clause | Encrypting backups (`VERDICTUM_BACKUP_AGE_RECIPIENT`, `deploy/scripts/backup.sh`) |
| Google Chrome or Chromium | Vendor licences | Regenerating `samples/` only |

---

## 11. External services

A running Verdictum stack contacts at most two kinds of external service, and only when it is configured to.

```mermaid
flowchart LR
    browser["Browser"] -->|"HTTPS"| caddy["web: Caddy"]
    caddy --> api["api"]
    api -->|"Q and A"| ai["Claude API or<br/>Amazon Bedrock"]
    worker["worker"] -->|"analysis, drafting,<br/>vision OCR"| ai
    caddy -->|"certificate issuance<br/>domain name only"| acme["ACME CA<br/>Let's Encrypt or ZeroSSL"]
```

| Service | When it is used | Who calls it | Data sent | Cost notes |
|---|---|---|---|---|
| **Anthropic Claude API** | `VERDICTUM_LLM_PROVIDER=anthropic` | `api` for Q&A; `worker` for analysis, drafting, revision and the optional vision OCR | The system prompt; the case metadata (title, reference number, case type, procedural stage, client and opposing party, description up to 4,000 characters); the selected passages of **one** case, within `VERDICTUM_AI_CONTEXT_TOKEN_BUDGET`, labelled with their document's file name and page label; the lawyer's question, guidance or revision feedback; and earlier verified results. For drafting, also the template's outline and section instructions; for a revision, also the current section text. With `VERDICTUM_OCR_VISION_FALLBACK=true` and the firm's own switch on (off for new India-profile firms), rendered page images of poorly scanned pages are sent as well, one page per request with a fixed prompt. User names and e-mail addresses are not included in AI requests. | Billed per token. The default model `claude-opus-5-5` is priced in `backend/verdictum/ai/pricing.py` at USD 4.00 (input), 20.00 (output), 5.00 (5-minute cache write), 8.00 (1-hour cache write, used by Q&A) and 0.20 (cache read) per million tokens. A firm administrator can put a feature on Claude Sonnet 5.5 or Claude Haiku 5.5 instead; each call is priced at the rates of the model that answered (all rows, including Haiku 5.5's higher price above 100,000 prompt tokens, in [ai-costs.md §4](ai-costs.md#4-prices)). Prompt caching lowers the cost of repeated input. Every call is recorded in `ai_usage`, and firms can set a monthly budget. |
| **Amazon Bedrock** | `VERDICTUM_LLM_PROVIDER=bedrock`, region `VERDICTUM_BEDROCK_REGION` (default `eu-central-1`) | Same as above | Same as above, sent to AWS in the configured region. A region that offers Claude only on the Global endpoint type, such as Mumbai (`ap-south-1`), routes requests across regions. The default model, Claude Opus 5.5, is listed on the Global endpoint type, so confirm with AWS that requests from `eu-central-1` stay in the EU before relying on EU residency (status 2026-10-27, verify; [deployment.md §8](deployment.md#8-choosing-the-ai-provider-claude-api-or-amazon-bedrock)) | Billed by AWS at Bedrock prices. Verdictum's cost tracking uses the Anthropic list prices in `pricing.py` unless they are overridden with `set_price`, so recorded costs can differ from the AWS invoice. There is no server-side refusal fallback on Bedrock. |
| **ACME certificate authority** (Let's Encrypt or ZeroSSL, through Caddy) | `VERDICTUM_SITE_ADDRESS` is a public domain name | `web` | The domain name and the ACME account. No case data. | Free |
| **Mail server** (the firm's own or an e-mail provider, over SMTP with STARTTLS or TLS) | `VERDICTUM_SMTP_HOST` is set (off by default) | `worker` | The AI budget alert, once per threshold (90%, 100%) and month: the administrator's name and e-mail address, the firm's name, the month, the spend and the budget, links to the instance. Since 2026-11-03 also the batch-draft e-mail, once per draft started in batch mode, to the lawyer who started it: their name and e-mail address, the firm's name, the day the draft was started and a link to the draft built from ids (no case or draft title). No case data or document content. Sent with the standard library's `smtplib` (no extra dependency) | The provider's terms |

**What is never contacted.** There are no analytics, telemetry, error-tracking or advertising services. There is
no CDN and no external font. E-mail is sent only for the AI budget alerts and batch drafts, and only when SMTP is
configured (row above); invitation links are copied by the administrator. With the default `demo` provider and e-mail
off, **no request leaves the host at all**.

**Development mode only.** When `VERDICTUM_ENV` is not `production`, the interactive API docs at `/api/docs`
(FastAPI's Swagger UI) load their JavaScript and CSS from `cdn.jsdelivr.net` and an icon from
`fastapi.tiangolo.com`. The middleware allows these origins only on the docs paths
(`backend/verdictum/security/middleware.py`). Production disables the docs.

**Provider terms.** Data retention and processing terms for Anthropic and AWS, any data-processing agreements, and
the choice of region are decisions for the firm. See [security.md, Privacy and GDPR
considerations](security.md#privacy-and-gdpr-considerations) and
[security.md, What leaves the host](security.md#what-leaves-the-host). Prompt caching uses ephemeral
cache entries on the provider side: 5 minutes for analysis and drafting, 1 hour for Q&A
(`VERDICTUM_AI_QA_CACHE_TTL`).

**Network egress.** In `docker-compose.yml` the database network is `internal: true`, so it has no route out. The
`api` container (on the `edge` network) and the `worker` container (on the `egress` network) can reach the
internet. They are not yet restricted to the provider endpoints and, for the worker, the mail server
([security.md](security.md#known-gaps-and-residual-risks), gap 15).

---

## 12. Copyleft check: method and results

| Ecosystem | Method (2026-10-17) | Findings |
|---|---|---|
| Python runtime | Walked the dependency closure of the installed `verdictum` distribution through `importlib.metadata`, evaluating environment markers and extras, and read each distribution's `License-Expression`, `License` or classifier metadata. | 48 distributions. Copyleft: `psycopg` and `psycopg-binary` (LGPL-3.0-only). |
| Python, whole dev environment | Licence metadata of every distribution in `backend/.venv` | Additionally `certifi` and `pathspec` (MPL-2.0), both development-only (§5) |
| npm runtime | `frontend/package-lock.json`, with entries marked `dev` or `devOptional` excluded | 122 packages, all permissive or OFL (§6; recounted on 2026-10-27) |
| npm, whole tree | A licence scan of the installed `node_modules`: 361 packages (346 top-level, plus 15 nested copies; again on 2026-10-27), and on 2026-11-05 the two packages the lockfile gained (`@axe-core/playwright`, `axe-core`, read from `package-lock.json`). The 25 lockfile entries for other platforms' optional binaries are not installed. | `lightningcss` and its platform binary (MPL-2.0), build-time only; `@axe-core/playwright` and `axe-core` (MPL-2.0), test-time only (§7) |
| Backend image OS packages | Simulated `apt-get install --no-install-recommends tesseract-ocr tesseract-ocr-hun tesseract-ocr-eng` on `python:3.12-slim-bookworm`, followed by reading `/usr/share/doc/*/copyright` after a real install in a throwaway container; `tesseract-ocr-hin` and `tesseract-ocr-mar` (no dependencies, `dpkg-query` in the built image, 2026-10-26) added; `tesseract-ocr-hin` removed again on 2026-11-03 (the Hindi model is the `tessdata_best` file of §9) | 58 packages (59 until 2026-11-03). The LGPL and GCC-exception libraries listed in §9 are used by the separate `tesseract` process. |

**No licence check runs in CI yet.** Adding an automated licence gate (for example a licence-report tool for pip
and npm that fails on GPL or AGPL) is a recommended next step. Until then, repeat the checks above whenever
`backend/pyproject.toml`, `frontend/package.json` or the base images change. Dependabot pull requests are the
usual trigger.

---

## 13. Obligations and open items

These are practical notes for the client's own licence review. They are not legal advice.

| Topic | Note | Status |
|---|---|---|
| Attribution in the SPA bundle | MIT, ISC and BSD licences require the copyright notice to accompany copies. A local production build that was inspected (`frontend/dist/assets/*.js`) contained no preserved licence comments. | **Open.** Generate a third-party notices file for the SPA during the build, and serve or ship it with the product. |
| Python packages in the image | Each installed distribution keeps its licence files in its `dist-info` folder inside the virtualenv. | In place |
| Debian packages in the image | Licence texts live in `/usr/share/doc/<package>/copyright`. | In place |
| LGPL `psycopg` | Used unmodified; a user can replace it with another build of the same library, since it is a separate Python package. Keep its licence text, which is shipped in its `dist-info`. | In place |
| OFL-1.1 fonts (Inter, Noto Sans Devanagari) | Bundling with software is permitted. The font may not be sold on its own, and its licence must be kept. | Keep the licence with the third-party notices |
| Apache-2.0 `NOTICE` files | Include any `NOTICE` content of Apache-2.0 components in the third-party notices. | **Open**, together with the notices file above |
| Project `LICENSE` | Verdictum's own licence terms | **Open.** To be agreed with the client. |
| SBOM | CycloneDX or SPDX per release | **Open** (see §9) |
| Sample PDFs embed Times New Roman subsets | Normal for printed PDFs; can be regenerated with Liberation fonts | Optional (see §8) |
| Shree-Lipi test encoder | Glyph codes written by hand after two public layout descriptions that state no licence; only the codes the fixtures use are kept; test code only (see §5) | Noted. Replace the synthetic fixtures with a real Shree-Lipi PDF when one is available |
