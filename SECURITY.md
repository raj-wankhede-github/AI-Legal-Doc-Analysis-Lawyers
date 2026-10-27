# Security Policy

Verdictum handles confidential client documents for law firms. This page explains how to report a
vulnerability and summarises the controls. The full threat model, control catalogue and known gaps are in
[docs/security.md](docs/security.md).

> **Status (v0.1.0, October 2026).** This repository is a showcase build. It is hardened by design and covered
> by automated security tests. It has **not** yet had an independent penetration test or a dedicated
> multi-lens security review. Treat it as pre-production software until those are done (see the
> [production hardening checklist](docs/security.md#production-hardening-checklist)).

## Supported versions

| Version | Supported |
|---|---|
| `main` branch / 0.1.x | Yes, best effort (showcase build) |
| Anything older | No |

## Reporting a vulnerability

Please report vulnerabilities **privately**. Do not open a public issue, pull request or discussion.

1. Use GitHub's private vulnerability reporting (**Security → Report a vulnerability**) if it is enabled for
   this repository. Otherwise, contact the repository owner directly through the channel through which you
   received access.
2. Include:
   - the affected component (backend API, worker, frontend, Caddy or compose configuration, CI);
   - the version or commit;
   - steps to reproduce, or a minimal proof of concept;
   - the impact you observed (for example, cross-tenant read or privilege escalation);
   - any suggested fix.
3. Use **synthetic data only**. Never put real client documents, personal data or live credentials in a
   report. The `samples/` folder contains fictitious documents that are safe to use.

What to expect: the report is acknowledged and triaged, and you are kept informed until it is fixed. Binding
response times are not offered for this showcase build. For a production deployment they belong in the
support agreement with the operator.

### Scope

In scope:

- the code in `backend/`, `frontend/` and `deploy/`, plus `docker-compose.yml`;
- the CI configuration in `.github/`.

Out of scope:

- vulnerabilities in third-party services (the Anthropic API, AWS Bedrock, hosting providers). Report those to
  the vendor;
- findings that need the **development** profile (`VERDICTUM_ENV=development`, plain HTTP, `/api/docs`
  exposed) to be reachable from a network. That profile is documented as local-only;
- volumetric denial of service, social engineering and physical attacks.

### Good-faith research

Research that respects the following rules is welcome:

- test only against your own local stack (`docker compose up`), never against a deployment you do not
  operate;
- stop at the smallest proof of impact, for example reading one row of a second test firm;
- do not access, change or keep data that is not yours;
- give a reasonable time to fix before any disclosure.

## Security summary

| Area | Controls (details in [docs/security.md](docs/security.md)) |
|---|---|
| Tenant isolation | Every query filters on `firm_id`. Cross-firm and non-member access returns `404`. PostgreSQL Row-Level Security (`ENABLE` + `FORCE`) covers 13 tenant tables as a second line of defence. The app connects as a least-privilege, `NOBYPASSRLS` role. |
| Authentication | Argon2id passwords with a NIST-style policy (12–128 characters, blocklist). Per-account lockout with doubling back-off, plus IP and unknown-account limits. Opaque server-side sessions (`HttpOnly`, `SameSite=Strict`, `Secure` in production). Idle (30 min) and absolute (12 h) expiry. |
| CSRF | Origin/Referer allow-list on every unsafe request, including login. Session-bound HMAC CSRF token in the `X-CSRF-Token` header. |
| MFA | TOTP (RFC 6238) with replay protection. Single-use recovery codes stored as HMAC. Firms can require MFA for all users. |
| Authorization | Firm roles (admin, lawyer, assistant) and case roles (owner, editor, viewer), with permission-matrix tests for the case, document, analysis, Q&A, draft and template routers, and a test that every `/api/admin/*` route is admin-only. |
| Encryption | AES-256-GCM for original files and MFA secrets, with HKDF-derived purpose keys. Each file is bound to its firm and document through AAD. Master-key rotation keeps old data readable (it invalidates CSRF tokens until the app is reloaded, and MFA recovery codes; there is no re-encryption tool yet). Extracted text, AI results and drafts in PostgreSQL are not encrypted by the application: use volume encryption and encrypted backups. |
| Uploads | PDF/DOCX only, checked by extension and magic bytes. Limits on size, pages and ZIP structure. Macros and remote templates are rejected. Uploads are parsed only after authorisation. |
| LLM | Documents are treated as untrusted evidence: escaped bundle, request-local refs, no tools. Every quote is verified on the server. Budgets and rate limits apply. Mapped to the OWASP Top 10 for LLM Applications (2025). |
| Audit and logging | Append-only audit log (database triggers). Structured JSON logs with request ids and secret redaction. Document text is never logged. |
| Deployment | Caddy TLS edge with Host validation and security headers; only Caddy publishes ports (bound to `127.0.0.1` by default). Read-only, non-root containers with all capabilities dropped. Internal database network without egress. Production refuses to start with the development key, insecure cookies, SQLite or non-HTTPS origins. |
| Supply chain | No strong-copyleft (GPL/AGPL) runtime dependencies; the one weak-copyleft runtime library, psycopg (LGPL-3.0), is used unmodified (see [docs/third-party.md](docs/third-party.md)). SHA-pinned CI actions, `npm ci --ignore-scripts`, wheels-only backend image. bandit, pip-audit, npm audit and Trivy run in CI. Dependabot proposes weekly updates. Python dependencies are not yet hash-locked. |

Known gaps and residual risks are listed openly in
[docs/security.md](docs/security.md#known-gaps-and-residual-risks). They include no malware scanning, no
e-mail delivery of invitations, no password-reset flow, no WebAuthn, and no evaluation against the real
Claude API or AWS Bedrock yet.

## Secrets

- Never commit `.env`. It is git-ignored, and only `.env.example` with placeholder values is tracked.
- `VERDICTUM_MASTER_KEY` decrypts every stored document and MFA secret. Keep it in a vault, separately from
  the backups.
- If a secret leaks, rotate it. Key rotation, including `VERDICTUM_PREVIOUS_MASTER_KEYS`, is described in
  [docs/security.md](docs/security.md#key-management-and-rotation) and
  [docs/operations.md](docs/operations.md).
