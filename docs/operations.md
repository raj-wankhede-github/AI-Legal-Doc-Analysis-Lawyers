# Operations runbook

> **Status:** describes the repository as of 2026-10-17 (v0.1.0 showcase build), with the document languages and
> legal profiles added up to 2026-10-27 (OCR language packs, language warnings, changing a document's language,
> profile settings). Everything here uses what
> the code and the compose stack actually provide. Verdictum v1 ships **no** metrics endpoint, alerting,
> e-mail notifications or central log shipping; where an operator needs them, this runbook says so and suggests
> how to add them outside the application.

This runbook is for the person who keeps a Verdictum installation healthy after it has been deployed with
[Deployment](deployment.md). It covers health checks, logs, background jobs, AI costs, user administration,
key rotation, updates and upgrades, data deletion requests, troubleshooting and incident response.

**Contents**

1. [At a glance](#1-at-a-glance)
2. [Routine checks](#2-routine-checks)
3. [Health and readiness](#3-health-and-readiness)
4. [Logs and request ids](#4-logs-and-request-ids)
5. [AI usage, costs and budgets](#5-ai-usage-costs-and-budgets)
6. [Background jobs](#6-background-jobs)
7. [User administration and the audit log](#7-user-administration-and-the-audit-log)
8. [Key rotation](#8-key-rotation)
9. [Dependency and image updates](#9-dependency-and-image-updates)
10. [Upgrades and migrations](#10-upgrades-and-migrations)
11. [Data deletion requests](#11-data-deletion-requests)
12. [Troubleshooting](#12-troubleshooting)
13. [Incident response basics](#13-incident-response-basics)
14. [Known operational gaps](#14-known-operational-gaps)

---

## 1. At a glance

| Service | What to watch | Where |
|---|---|---|
| `web` (Caddy) | Container healthy; certificate renewals; edge `4xx/5xx` | `docker compose ps`, `docker compose logs web` |
| `api` | `/api/ready` returns 200; error rate; latency (`duration_ms` in the access log) | Compose healthcheck, `docker compose logs api` |
| `worker` | Running; queued jobs do not age; failed jobs | `docker compose ps`, Admin → Jobs (Feladatok), `docker compose logs worker` |
| `db` | Healthy; disk usage; connection count | `docker compose ps`, `docker compose exec db psql -U postgres` |
| `migrate` | Exited with code 0 after each deploy | `docker compose ps -a` |
| Backups | New files every night; restore drill done | `VERDICTUM_BACKUP_DIR`, backup log |
| AI spend | Month-to-date spend against the firm budget | Admin → Usage and costs (Használat és költségek); from 90% of the budget, and once it is used up, firm administrators also see a notice above every page |

Useful commands (from the repository directory on the host; `make` equivalents in brackets):

```bash
docker compose ps -a                 # (make ps)    service status, including the one-shot migrate
docker compose logs -f --tail=200    # (make logs)  follow all logs
docker compose logs -f api worker    # only the backend
docker compose up -d                 # apply .env changes / restart changed services
docker compose restart api worker    # restart without recreating
```

## 2. Routine checks

| When | Check |
|---|---|
| Daily | `docker compose ps -a` shows `db`, `api`, `web` healthy and `worker` running. The nightly backup produced three files (or `.age` files) and the log shows `backup.sh: done`. No failed jobs in Admin → Jobs |
| Weekly | Review Dependabot pull requests ([§9](#9-dependency-and-image-updates)). Look at `ERROR` lines in the logs. Check disk usage of the Docker volumes (`docker system df -v`) |
| Monthly | AI spend against the budget per firm, and the `firm.ai_budget_threshold_reached` entries of the month (90% and 100% reached). Audit log review of administrative actions (`user.*`, `settings.updated`, `firm.legal_profile_changed`, `firm.defaults_installed`, `firm.ai_model_settings_changed`, `job.retried`, `audit.exported`, `usage.exported`). Rebuild the images to pick up base-image security fixes, then run the OCR self-test ([§3.1](#31-ocr-language-packs-and-the-self-test)) |
| Quarterly | Restore drill from backup on a separate host. Review user accounts (leavers deactivated, MFA enrolled). Review the master-key custody |

## 3. Health and readiness

| Probe | Checks | Used by |
|---|---|---|
| `GET /api/health` | The API process answers (`{"status":"ok"}`); does not touch the database | Backend image `HEALTHCHECK` (every 30 s). In the compose stack it is not used: `api` overrides the image check with `/api/ready`, and `worker` and `migrate` disable it. Useful as a liveness probe elsewhere |
| `GET /api/ready` | The API can run `SELECT 1` (`{"status":"ok","db":"ok"}`); otherwise `503 service_unavailable` | Compose healthcheck of `api` (every 15 s); `web` starts only after it passes |
| `http://127.0.0.1:9180/healthz` (inside `web`) | Caddy is running | Web image `HEALTHCHECK` |
| `pg_isready` | PostgreSQL accepts connections | Compose healthcheck of `db` |
| `worker` | **No healthcheck** | Watch the container state, its `worker started` log line and whether queued jobs are picked up ([§6](#6-background-jobs)) |

Both API probes are unauthenticated and reveal nothing internal. For external monitoring, probe
`https://your.domain.tld/api/ready` from outside the host and alert on anything but HTTP 200. Through Caddy, an
unreachable API is reported as `503` with the error code `service_unavailable`.

`GET /api/meta` (any signed-in user) returns the version, the AI provider and model, whether demo mode is on,
the OCR engine, the upload limit, the content languages whose scans the deployment can read with Tesseract
(`ocr_content_languages`, derived from `VERDICTUM_OCR_LANGUAGES`; it does not prove that the models are installed)
and whether the deployment's vision fallback is on (`ocr_vision_fallback`, `VERDICTUM_OCR_VISION_FALLBACK` as set;
with the demo provider a simulated reading since 2026-11-12; each firm has its own switch as well). It is a quick
way to confirm the running configuration.

### 3.1 OCR language packs and the self-test

The backend image contains the Tesseract models `hun`, `eng`, `hin`, `mar` and `mar_best` (`hin` is the
`tessdata_best` `script/Devanagari` model and `mar_best` the `tessdata_best` `mar` model, both pinned by commit and
SHA-256; [Deployment §5.9](deployment.md#59-ocr-languages-and-language-packs)), and its build fails without one of
them. `mar_best` serves only the Marathi cross-check (`VERDICTUM_OCR_CROSS_CHECK`, on by default,
[OB-33](open-bugs.md#ob-33-marathi-ocr-reads-the-letter-va-as-ba-on-photocopied-scans)): a scanned Marathi page is read
a second time with it, and only a ब that it reads as व is corrected. Without `mar_best` (outside the image) Marathi
pages are read once and the worker logs `ocr cross-check model unavailable; the cross-check is skipped`;
`VERDICTUM_OCR_CROSS_CHECK=false` turns the check off. Pages it corrected log `ocr cross-check corrected letters` with
the number of letters, never the text. A model can still be missing when Tesseract runs outside the image or in a custom
image. Tesseract 5.3.0 does not fail then: it reads the page with the remaining model (`eng`). For a Hindi or Marathi
document that gives unusable Latin text with a low confidence, which ingestion stores with the warning
`ocr_low_confidence`. Two checks catch it:

- **At worker start-up** the worker compares the allow-list (`VERDICTUM_OCR_LANGUAGES`) with the installed models
  and logs a warning `ocr.language_pack_missing` with the fields `missing` and `allowed` when one is missing
  (`mar_best` too while the cross-check is on and `mar` is allowed; nothing when OCR is off or Tesseract is absent):

  ```bash
  docker compose logs worker | grep ocr.language_pack_missing
  ```

- **The OCR self-test** reads the Hindi and Marathi proof pages of `samples/ocr-smoke` exactly as ingestion reads a
  scan and compares the text with the ground truth. Run it in the backend image (the image name is
  `${VERDICTUM_IMAGE_PREFIX}/api:${VERDICTUM_IMAGE_TAG}`, by default `verdictum/api:local`), from the repository
  directory, the same way CI does:

  ```bash
  docker run --rm --network none --read-only --tmpfs /tmp:size=256m --cap-drop ALL \
      --security-opt no-new-privileges:true \
      -v "$PWD/samples/ocr-smoke:/fixtures:ro" verdictum/api:local \
      python -m verdictum.ocr_selftest --fixtures /fixtures
  ```

  It prints one JSON line per proof page (confidence, character error rate, missing tokens, time) and ends with
  `all gates passed (4 fixtures)`. Exit code 0 means every gate passed, 1 that one failed (no Tesseract, a missing
  model, a fixture whose checksum does not match, a page not read as Devanagari, a character error rate above the
  manifest's limit or a required token not found), 2 that `--fixtures` or `--tessdata-dir` is not usable.
  `--report-only` applies only the sanity gates, not the manifest's limits; `--tessdata-dir DIR` also runs the pages
  with other models (for example `tessdata_best`) and prints both results side by side. On a developer machine,
  `make ocr-smoke` builds the image and runs the same test.

The self-test is `python -m verdictum.ocr_selftest`, not a subcommand of `python -m verdictum.cli`, on purpose: it
builds its own settings (no `.env`, no secrets; the allow-list comes from `VERDICTUM_OCR_LANGUAGES`, by default
`hun+eng+hin+mar`, and the Marathi cross-check from `VERDICTUM_OCR_CROSS_CHECK`, by default on), never opens a database,
never calls an AI provider and writes nothing but Tesseract's scratch files in the temp directory. So it runs in a
read-only container without a database or network, in CI and before a stack exists.

To check languages end to end on a **test** stack, `deploy/scripts/smoke_languages.py` uploads the Indian sample
documents over the API (and, with the credentials of a Hungarian-profile firm admin, a Hungarian scan) and checks
OCR, page labels, warnings, the change of language, search and tenant isolation ([Testing](testing.md)). It creates
cases and documents in those firms and leaves them there, so never point it at firms that hold client data.

## 4. Logs and request ids

### 4.1 Format

The API and the worker write **one JSON object per line** to stderr (`backend/verdictum/logging.py`):

| Field | Meaning |
|---|---|
| `ts` | UTC timestamp (ISO 8601, `Z`) |
| `level`, `logger`, `msg` | Level, logger name (e.g. `verdictum.access`, `verdictum.jobs`, `verdictum.worker`), message |
| `request_id` | Present for log lines written while handling an HTTP request |
| extra fields | Context such as `job_id`, `kind`, `error_code`, `status`, `duration_ms`, `user_id` |
| `exc_type`, `exc` | Exception type and (truncated) traceback, when an exception is logged |

Every HTTP request produces one access line from `verdictum.access` with `method`, `path` (invitation tokens
redacted), `status`, `duration_ms` and `user_id`. Query strings are never logged, and uvicorn's own access log is
disabled. Caddy writes its own JSON access log (redacted, see [Deployment §6](deployment.md#6-tls-and-the-caddy-edge)).

**What is never logged:** document text, passwords, session or CSRF tokens, invitation tokens, MFA secrets and
recovery codes, API keys. As a safety net, `extra` fields whose names look sensitive (`password`, `token`,
`secret`, `api_key`, `cookie`, `text`, `content`, …) are replaced by `[redacted]`. Background-job errors stored
in the database (`jobs.last_error`, shown in Admin → Jobs) contain only an error code and, for Verdictum's own
exceptions, a short message; third-party exception messages (which could echo document text) are reduced to the
exception type.

One caveat: for **unexpected** errors (an `unhandled exception` in the API, a `job failed` caused by a
non-Verdictum exception, `worker iteration failed`) the log line carries the Python traceback in `exc`
(truncated to 8,000 characters). A traceback includes the exception message, whose content third-party
libraries control. Treat the logs as confidential and keep their retention short.

### 4.2 Following a problem with the request id

1. Every API response carries an `X-Request-ID` header, and every error body contains `request_id`. The web
   client shows the request id in its error messages, so users can quote it.
2. Search the logs for it:

   ```bash
   docker compose logs --no-log-prefix api | grep '"request_id": "<id>"'
   # or, with jq installed:
   docker compose logs --no-log-prefix api | jq -c 'select(.request_id == "<id>")'
   ```

3. Errors generated by Caddy itself (`413` over the proxy limit, `503` when the API is down) carry Caddy's own
   UUID and appear only in the `web` logs.
4. Background work has no request id; search the worker logs by `job_id` or `kind` (the job id is shown on the
   Admin → Jobs page).

A well-formed incoming `X-Request-ID` (8–64 characters of `A–Z a–z 0–9 . _ -`) is reused; anything else is
replaced by a new random id.

### 4.3 Retention

Docker keeps each container's logs in `json-file` format, rotated at 10 MB with 5 files. That is a short
window. For longer retention or alerting, ship the container logs to a central system (for example via a
Docker logging driver or an agent reading the JSON files). No such shipping is configured in this repository.

Useful log messages: `worker started` / `worker stopped`, `job succeeded`, `job failed, will retry`,
`job failed`, `stale job recovered`, `maintenance finished`, `worker iteration failed`,
`readiness check failed`, `unhandled exception`; for the job lock during long AI calls `job lock heartbeat failed`
(the database could not be written; tried again a minute later) and the two `job lock lost: …` messages (another
run took the job over after a stale-lock re-queue; the first run leaves the job to it); for OCR also `ocr.language_pack_missing` (an allowed Tesseract
model is not installed, [§3.1](#31-ocr-language-packs-and-the-self-test)), `invalid VERDICTUM_OCR_LANGUAGES; using
the default`, `AI budget exhausted; vision OCR skipped` and `document language changed`.

## 5. AI usage, costs and budgets

Every provider call, successful or not, writes one `ai_usage` row: purpose, provider, model, input/output and
cache tokens, cost in USD, latency, status (`ok`, `error`, `refusal`, `truncated`), error code and the
provider's request id (useful in a support ticket with the provider). Details: [AI pipeline §13](ai-pipeline.md#13-cost-tracking-and-budgets).

| Task | How |
|---|---|
| See costs | Admin → Usage and costs (Használat és költségek): totals, a daily chart, breakdowns by user, case and purpose (`analysis.facts`, `analysis.issues`, `analysis.evidence`, `qa`, `draft.generate`, `draft.revise`, `ocr.vision`) and the latest calls. API: `GET /api/admin/usage?from=YYYY-MM-DD&to=YYYY-MM-DD` (default: current UTC month; at most 366 days). *Export CSV* on the same page downloads every AI call of the period shown, one row per call with the case (reference number, title, client), the user, the tokens and `cost_usd` in US$, for billing per matter (`GET /api/admin/usage/export.csv?from=&to=`; at most 100 000 rows, 30 exports per admin per hour, audited as `usage.exported`) |
| Currency on screen | Costs and budgets are stored, billed and exported (CSV, API) in US$. The Hungarian interface shows US$; the English, Hindi and Marathi interface show rupees at the fixed rate `VERDICTUM_USD_INR_RATE` (default 95.95 rupees per US$, the last USD/INR quote found on 2026-10-28 (dated 2026-09-16) (verify)), and the usage page and the budget setting name that rate and say that AI costs are billed in US$. To change the rate of the Docker stack, set `VERDICTUM_USD_INR_RATE` in `.env` and run `docker compose up -d` (the `api` and `worker` containers are recreated); no data changes. Below 100 a budget typed in whole rupees reads back exactly as typed |
| Set a budget | Admin → Settings (Beállítások): monthly AI budget in USD (the English, Hindi and Marathi interface take it in whole rupees and save `round(rupees / rate, 2)` US$). Empty = unlimited, `0` = AI disabled. API: `PATCH /api/admin/settings` with `monthly_ai_budget_usd` |
| When the budget is used up | New AI work (analysis, Q&A, drafting, revision) is refused with `402 ai_budget_exceeded` when it is requested; the OCR vision fallback is skipped during ingestion. The check is a **soft limit**: requests already admitted still complete and are recorded. Budget months are calendar months in UTC. Firm administrators see a notice above every page from 90% of the budget (*The monthly AI budget is nearly used up*) and once it is used up (*The monthly AI budget is used up*), with links to the usage page and the budget setting. The first time a month's spend reaches 90% and 100% of a budget above 0 is recorded once per threshold in the audit log (`firm.ai_budget_threshold_reached`, no actor) and, when e-mail is configured ([Deployment §5.10](deployment.md#510-outgoing-e-mail-smtp)), e-mailed to every active administrator of the firm in their interface language; without e-mail the audit entry is still written. The message lawyers see in each interface language, and what keeps working for them: [AI costs, "When the firm's AI budget is used up"](ai-costs.md#when-the-firms-ai-budget-is-used-up) |
| Vision OCR on or off | Two switches, both needed: the deployment's `VERDICTUM_OCR_VISION_FALLBACK` (default off) and the firm's Admin → Settings → *AI vision for low-confidence scans*. While the deployment switch is off, the firm switch is shown off and cannot be changed; a note under it says when the firm's own setting is on and takes effect once the deployment switch is on. New Hungarian-profile firms start with the firm switch on, new India-profile firms with it off, and a switch to the India profile turns it off. With the demo provider the reading is simulated (a fixed demo text per language marked `[DEMO]`, no image sent, $0; since 2026-11-12), so keep the deployment switch off on a demo stack unless you mean to show the switch and the *AI transcription* badge. Each page read by vision is one `ocr.vision` call against the budget ([Deployment §8.1](deployment.md#81-scanned-hindi-and-marathi-documents-and-the-vision-fallback)) |
| AI budget e-mails | Off unless `VERDICTUM_SMTP_HOST` (with `VERDICTUM_SMTP_FROM`, and usually `_USERNAME`, `_PASSWORD`, `_PORT`, `_SECURITY`) is set in `.env`; `docker compose up -d` applies it. The worker sends one e-mail per threshold (90%, 100%) and month to each active administrator; the job *AI budget alert e-mail* in Admin → Jobs shows whether it ran. An unreachable mail server is retried for about 15 minutes; a refused sign-in, TLS failure or address fails the job, and *Retry* e-mails only those who did not get it. Without SMTP the job succeeds and records `skipped_no_smtp` on the alert ([Deployment §5.10](deployment.md#510-outgoing-e-mail-smtp)) |
| Model per feature | Deployment default: `VERDICTUM_AI_MODEL_ANALYSIS`, `_DRAFT`, `_REVISE`, `_QA` and `_OCR`, each empty by default (then `VERDICTUM_ANTHROPIC_MODEL`, default `claude-opus-5-5`); set in `.env` and run `docker compose up -d`. A firm administrator can override model and effort per feature for the firm under Admin → Settings → *AI model and effort per feature* (Claude Opus 5.5, Sonnet 5.5 or Haiku 5.5, effort `low` to `max`, or the deployment default); it applies to new AI work of every lawyer and assistant of that firm, is invisible to them, and every change is audited (`firm.ai_model_settings_changed`). The usage report shows which model answered each call. If a firm reports worse answers after a change, check that card and its audit entries first. With the demo provider the setting is saved but nothing calls Claude ([AI costs §2](ai-costs.md#2-model-and-effort-per-feature)) |
| Effort per feature | Five deployment settings, the default for every firm unless a firm administrator chose another effort for a feature (row above): `VERDICTUM_AI_EFFORT_ANALYSIS` (`high`), `VERDICTUM_AI_EFFORT_DRAFT` (draft generation, `high`), `VERDICTUM_AI_EFFORT_REVISE` (*Revise with AI*, `high`), `VERDICTUM_AI_EFFORT_QA` (`medium`) and `VERDICTUM_AI_EFFORT_OCR` (vision OCR of scanned pages, `low`); each takes `low`, `medium`, `high`, `xhigh` or `max`. Set it in `.env` and run `docker compose up -d` (the containers that read it are recreated); an invalid value stops the API and worker from starting. Higher effort usually means more output tokens and a higher cost ([AI costs §2](ai-costs.md#2-model-and-effort-per-feature)) |
| Output cap per feature | Each AI call stops at the output cap of its feature, thinking included: `VERDICTUM_AI_MAX_OUTPUT_TOKENS_ANALYSIS` (`32000`), `_DRAFT`, `_REVISE`, `_QA` and `_OCR` (empty: `VERDICTUM_AI_MAX_OUTPUT_TOKENS`, `16000`). A call that reaches it fails with `ai_output_truncated` and is still charged. *Usage and costs* shows *Cut-off answers by feature*; if a feature's share grows, raise its cap in `.env` and run `docker compose up -d` (above 21,333 the request is streamed), or ask the firm to choose a lower effort. The firm administrator's model card shows the cap next to the efforts `xhigh` and `max` ([AI costs §2](ai-costs.md#2-model-and-effort-per-feature)) |
| Q&A prompt cache | Q&A keeps a case's documents in Anthropic's prompt cache for one hour (`VERDICTUM_AI_QA_CACHE_TTL=1h`, the default), so a follow-up question asked 5 to 60 minutes later reads them at the cache price. If the usage report shows mostly isolated questions (few `qa` calls with `cache_read_input_tokens` above 0), set `VERDICTUM_AI_QA_CACHE_TTL=5m` in `.env` and run `docker compose up -d`; nothing else changes. The usage row's cache-write column is the total of both lifetimes, and its cost prices each at its own rate ([AI costs §3](ai-costs.md#prompt-caching)) |
| Batch drafting | A firm administrator can let draft generation use the Message Batches API at half price (Admin → Settings → *Batch drafting*; results usually within an hour, at the latest within 24 hours; [AI costs §5.6](ai-costs.md#56-batch-drafting)). The deployment decides whether that is possible: `VERDICTUM_AI_BATCH_ENABLED` (default `true`; `false` stops new batches, a batch already submitted is still collected; never on Bedrock) and `VERDICTUM_AI_BATCH_POLL_SECONDS` (default 60, how often a waiting draft job checks its batch; it holds no worker meanwhile). Waiting draft jobs show as `queued` under Admin → Jobs with a later *next run*; the usage report marks batch calls *Batch*. Batch requests are not covered by zero data retention ([Security](security.md#batch-requests-and-zero-data-retention)) |
| Per-user throttle | Each user may start at most 30 AI requests per hour (shared `ai` limit for analysis, Q&A and drafting); beyond that `429 rate_limited` with `Retry-After` |
| Error spikes | The usage report's `errors` total counts calls with status `error`, `refusal` or `truncated`. Many `ai_misconfigured` errors mean a bad key or model; `ai_unavailable` means the provider was unreachable or rate-limited (retried automatically) |

Prices are maintained in code (`backend/verdictum/ai/pricing.py`, with 5-minute and 1-hour cache-write prices);
check them against the provider's current price list before relying on the cost figures for billing. Bedrock calls
are estimated with the Anthropic list prices of the same model, and an unknown model is priced at the most
expensive known rate (with a warning in the log), so budgets err on the safe side. In demo mode every call costs 0.
What each action costs, the model and effort per feature and a cost estimate in US$ and rupees:
[AI costs](ai-costs.md).

## 6. Background jobs

### 6.1 Job kinds

| Kind | Started by | Payload | Effect of an admin retry |
|---|---|---|---|
| `document.ingest` | Document upload, or a change of the document's language ([§12.2](#122-changing-a-documents-language)) | `document_id` | Document back to `processing`, error cleared |
| `analysis.run` | Guided analysis step | `analysis_id` | Analysis run back to `queued`, errors and timestamps cleared |
| `draft.generate` | New draft from a template | `draft_id`, `request_id` | Draft `generation_state` back to `running`; finished sections are kept and generation resumes |
| `draft.revise` | Revision request | `draft_id`, `request_id` | As above; refused if the draft changed since the revision was requested |
| `budget_alert.email` | A firm's spend first reaching 90% or 100% of its monthly AI budget in a UTC month (`services/usage.py`); five attempts | `alert_id` | Nothing to reset; the job e-mails the active administrators who have not got the e-mail yet ([§5](#5-ai-usage-costs-and-budgets)) |
| `hearing.reminder` | The worker's reminder pass, about every ten minutes from the firm's evening hour (default `VERDICTUM_HEARING_REMINDER_HOUR`, 18:00, Asia/Kolkata) on the day before a hearing, and from its morning hour (default `VERDICTUM_HEARING_MORNING_REMINDER_HOUR`, 08:00) on the day itself for the hearings that have not started yet (India firms, open cases, e-mail on; FU-51); one job per active case member who has the case in their own calendar and has not switched that reminder off on *Account security*, reminder and day; three attempts | `reminder` (`evening` or `morning`), `date`, `user_id`, `queued_at`, `hearing_ids` | Nothing to reset; *Retry* sends that member's one e-mail again, leaving out hearings moved, deleted or whose case was closed or taken out of the member's calendar meanwhile (and nothing once the member switched that reminder off; a morning one also leaves out what has started, and sends nothing once its day is over). Shown as *Hearing reminder e-mail* |

### 6.2 Lifecycle

```mermaid
stateDiagram-v2
    [*] --> queued: enqueued with the domain change
    queued --> running: claimed by a worker
    running --> succeeded: handler finished
    running --> queued: transient error, retried after a backoff
    running --> queued: lock older than 15 minutes
    running --> failed: permanent error or attempts used up
    failed --> queued: admin retry
    succeeded --> [*]
```

- Each job has 3 attempts. A transient failure (`RetryableJobError`, or an AI provider timeout, connection error,
  rate limit or 5xx) is retried after `30 s × 2^attempts`, i.e. 60 s and then 120 s. The Claude SDK itself also
  retries a request up to 3 times before Verdictum sees an error.
- Permanent failures (for example `pdf_encrypted`, `file_corrupted`, `too_many_pages`, `ai_refused`,
  `ai_misconfigured`) fail the job at once, and the document, analysis or draft is marked failed with the error
  code, which the UI translates.
- A worker that dies mid-job leaves the job `running`; after 15 minutes the next worker loop re-queues it
  (`stale_lock: re-queued`) or fails it when no attempts are left. Handlers are idempotent for this reason.
- Every 10 minutes the worker also deletes rate-limit buckets whose window started more than a day ago, and sessions that expired or were revoked more than 30 days ago (`maintenance finished` log line).
- On `docker compose stop` the worker stops after the jobs of its current loop pass (at most 10). Docker
  allows it 120 seconds (`stop_grace_period`) before killing it; a job cut off this way is recovered as a stale
  job.

### 6.3 Monitoring and retrying

- **Admin → Jobs (Feladatok)** lists the firm's jobs (newest first), filterable by status, with the attempt
  count and the last error code. `GET /api/admin/jobs?status=failed` is the API equivalent; the API also
  accepts a `kind` filter, which the page does not offer.
- **Retry** a failed job with the button on that page or `POST /api/admin/jobs/{job_id}/retry`. It resets the
  attempts, puts the domain object back into a pending state (table above) and is audited as `job.retried`.
  It is refused with `409 job_not_retryable` and a `reason`:

  | `reason` | Meaning |
  |---|---|
  | `not_failed` | Only failed jobs can be retried |
  | `target_missing` | The document, analysis or draft no longer exists |
  | `already_completed` | The object was processed successfully in the meantime |
  | `busy` | Another job is already working on the same object |
  | `stale` | The draft request was superseded, or the draft changed since the revision was requested |

- Retrying makes sense for transient causes (provider outage, budget raised again, worker crash). For permanent
  input problems (encrypted PDF, too many pages) the user must upload a fixed file instead.
- The admin page is per firm. For a cross-firm view, query the database as the superuser (the `jobs` table has
  no RLS; this is read-only and shows ids, kinds and error codes only):

  ```bash
  docker compose exec db psql -U postgres -d verdictum -c \
    "SELECT status, kind, count(*), min(created_at) AS oldest FROM jobs GROUP BY status, kind ORDER BY 1, 2;"
  ```

  Queued jobs whose `oldest` keeps growing mean that no worker is processing them.

## 7. User administration and the audit log

All of the following are firm-admin actions in the web client (Admin → Users / Felhasználók, Settings /
Beállítások, Audit log / Naplózás) with the matching `/api/admin/*` endpoint. Each is written to the audit log.

| Task | How | Notes |
|---|---|---|
| Invite a user | Users → invite with e-mail and role (`admin`, `lawyer`, `assistant`) | Returns a one-time link valid for 72 hours. **Verdictum does not e-mail invitations** (it e-mails only the AI budget alert to administrators, the batch-draft e-mail to the lawyer who started a draft in batch mode and, in India-profile firms, the hearing reminders to case members): copy the link to the person through the firm's own channel. Re-inviting the same address revokes the earlier pending invitation. An address that already has an account in any firm is refused (`409 email_in_use`). Limit: 30 invitations per admin per hour |
| Change a role | Users → role | The firm must keep at least one active admin (`409 last_admin`) |
| Deactivate / reactivate | Users → active flag | Deactivation revokes all sessions immediately. Admins cannot deactivate themselves (`409 cannot_modify_self`). Users are never hard-deleted |
| Unlock a locked account | Users → unlock | After 5 consecutive failed logins an account is locked for 15 minutes, doubling with each further lockout up to 4 hours. Unlock clears the lock and the failure counter (`user.unlocked`) |
| Reset MFA | Users → reset MFA | Removes the TOTP secret and recovery codes and revokes the user's sessions (`user.mfa_reset`); the user enrols again at the next login if MFA is required. Admins cannot reset their own MFA |
| Sign a user out everywhere | Users → revoke sessions | `auth.session.revoked` with `by_admin: true`. Used on the admin's own account, it keeps the admin's current session |
| Require MFA for everyone | Settings → MFA required | Users without MFA must enrol before they can do anything else |
| Change the legal profile, default document language or vision OCR | Settings → legal profile, default document language, *AI vision for low-confidence scans* | A profile switch (Hungarian or India) is non-destructive: it installs the profile's missing default categories and templates, moves a default language the new profile does not allow to the profile default, and for the India profile switches vision OCR off unless the same change sets it. Existing cases, documents, categories and templates are not changed (`firm.legal_profile_changed`). *Install missing defaults* adds what is missing at any time and changes nothing else (`firm.defaults_installed`) |
| Choose the AI model and effort per feature | Settings → *AI model and effort per feature* | Per feature (analysis, draft generation, *Revise with AI*, Q&A, AI reading of scanned pages): Claude Opus 5.5, Sonnet 5.5 or Haiku 5.5 and an effort, or the deployment default. A confirmation lists the changes before saving; new AI work of the whole firm uses them, running jobs keep their model. One `firm.ai_model_settings_changed` per changed feature with the previous and new values. Lawyers and assistants do not see the card |
| Switch batch drafting on or off | Settings → *Batch drafting (half price)* | New drafts of the firm are generated through the Message Batches API at half price, within 24 hours instead of minutes; the lawyer gets an e-mail when the draft is ready (if e-mail is configured). A confirmation lists the trade-offs (no refusal fallback, no zero data retention). Disabled with the reason on Bedrock or when the deployment forbids it. Audited as `firm.ai_batch_drafting_changed` |
| Set the hearing reminder times (India profile) | Settings → *Hearing reminders* | The hour of the e-mail the evening before a hearing (14:00 to 22:00, or the installation's default) and of the one on its morning (05:00 to 11:00), whole hours in India time, and whether the morning one is sent; saved at once, used by the next reminder pass (FU-51). Audited as `firm.hearing_reminders_changed` |
| Lost all admin access | On the host: `docker compose run --rm api python -m verdictum.cli create-admin --use-existing-firm --firm-slug <slug> …` | Creates an additional admin in the existing firm ([Deployment §9](deployment.md#9-bootstrapping-the-first-administrator)) |

Other protections an operator may see in support requests (all answer `429` with a `Retry-After` header):

- more than 20 failed logins from one IP address in 15 minutes, or 5 for an unknown e-mail address, are
  throttled (`too_many_attempts`);
- MFA verification (10 attempts per session and 20 per user in 15 minutes) answers `too_many_attempts`;
  password changes (5 per user in 15 minutes), MFA setup (10 per user in 15 minutes) and enabling or disabling
  MFA (counted against the 20 per user) answer `rate_limited`, because they lock nothing;
- invitation links: 30 views and 10 acceptance attempts per IP address in 15 minutes (`rate_limited`);
- calendar subscription feeds (India profile): 120 fetches per IP address in 15 minutes, and 10 new links per user
  per hour (`rate_limited`);
- uploads and changes of a document's language (one shared bucket): 100 per user per hour; AI requests: 30 per
  user per hour (`rate_limited`).

**Audit log.** Audit log (Naplózás) lists events newest first, filterable by action prefix (e.g. `auth.`,
`user.`), actor and date range. **CSV export** (`GET /api/admin/audit/export.csv`): UTF-8 with BOM (opens
correctly in Excel), at most 100 000 rows (`X-Export-Truncated: true` when capped), cells that a spreadsheet
would treat as formulas are prefixed with `'`, limited to 30 exports per admin per hour, and each export is
itself audited (`audit.exported`). The `audit_events` table is append-only at the database level: while its
triggers exist, `UPDATE`, `DELETE` and `TRUNCATE` are rejected for every role, the schema owner included. The
application role cannot remove the triggers; the schema-owner role (which owns the table) or the superuser could,
so keep those credentials out of the running application. The list of audit actions is in
[API reference §5](api.md#5-audit-actions).

## 8. Key rotation

### 8.1 Master key (`VERDICTUM_MASTER_KEY`)

Rotate on a schedule agreed with the firm, and immediately if the key may have been exposed.

1. **Back up first** ([Deployment §11](deployment.md#11-backup-and-restore)), including the current `.env`.
2. Generate a new key: `openssl rand -base64 32`.
3. In `.env`:
   - move the current key into `VERDICTUM_PREVIOUS_MASTER_KEYS` as `<current id>:<current key>` (append with a
     comma if there are already retired keys);
   - set `VERDICTUM_MASTER_KEY` to the new key and **increase** `VERDICTUM_MASTER_KEY_ID` (1–255, never reuse an
     id).

   ```dotenv
   VERDICTUM_MASTER_KEY=<new base64 key>
   VERDICTUM_MASTER_KEY_ID=2
   VERDICTUM_PREVIOUS_MASTER_KEYS=1:<old base64 key>
   ```

4. Recreate the services: `docker compose up -d` (this restarts `api` and `worker` with the new environment).
5. Store the new key in the vault next to the retired one.
6. Check: sign in, open an older document (decrypted with the retired key) and upload a new one (encrypted with
   the new key id).

**Side effects (from the code; plan for them):**

- **Users must reload the app (or sign in again).** CSRF tokens are derived from the active key, so existing
  sessions can no longer make changes (`403 csrf_failed`) until the app is reloaded: `GET /api/auth/me` then
  re-issues the CSRF cookie. Doing the rotation in a quiet period and asking users to sign out first avoids
  confusion.
- **MFA recovery codes stop working.** They are stored as HMACs under the active key only. TOTP codes keep
  working. Users make new recovery codes on *Account security* (*Make new recovery codes*, with the password and
  a TOTP code; since 2026-11-05, also when the firm requires MFA) or enrol again after an admin **Reset MFA**.
- **Old data keeps the old key id.** There is no re-encryption tool yet: documents and MFA secrets encrypted
  under a retired key stay readable only while that key remains in `VERDICTUM_PREVIOUS_MASTER_KEYS`. Never
  remove a retired key while data encrypted with it may exist (including in backups you may restore).
- Invitation links and session tokens are stored as plain SHA-256 hashes and are not affected.

### 8.2 Other secrets

| Secret | How to rotate |
|---|---|
| Database role passwords | `\password <role>` in `docker compose exec db psql -U postgres -d verdictum`, then update `.env` and `docker compose up -d` ([Deployment §7.1](deployment.md#71-roles)) |
| `ANTHROPIC_API_KEY` / AWS credentials | Create the new credential at the provider, update `.env`, `docker compose up -d`, then revoke the old one |
| `VERDICTUM_SMTP_PASSWORD` | Create the new password at the mail provider, update `.env`, `docker compose up -d` (the worker reads it at start-up), then revoke the old one |
| `age` backup key | Generate a new recipient, update `VERDICTUM_BACKUP_AGE_RECIPIENT`; keep the old private key as long as old backups are kept |
| User sessions (suspected theft) | Admin → Users → revoke sessions (per user). An admin MFA reset revokes all of the user's sessions; a password change by the user revokes their other sessions |

## 9. Dependency and image updates

**Dependabot** (`.github/dependabot.yml`) opens pull requests every Monday:

| Ecosystem | Directory | Grouping |
|---|---|---|
| pip | `/backend` | Minor and patch grouped (`python-minor`); majors individually |
| npm | `/frontend` | Minor and patch grouped (`npm-minor`); majors individually |
| GitHub Actions | `/` | All in one group (`actions`); actions are pinned to commit SHAs |
| Docker base images | `/backend`, `/frontend` | Individually |
| Docker Compose images (`postgres`) | `/` | Individually |

Process for each update PR:

1. Let CI run (lint, type checks, both backend suites, frontend tests, `pip-audit`, `npm audit`, image build,
   Trivy, compose smoke test; see [Testing §10](testing.md#10-ci-pipeline)).
2. Read the changelog for major updates, especially FastAPI, SQLAlchemy, Pydantic, the Anthropic SDK, PDF
   libraries, React, Mantine and the PostgreSQL major version (a PostgreSQL major upgrade needs a dump and
   restore, not just a new image).
3. Merge, then deploy as an upgrade ([§10](#10-upgrades-and-migrations)).

Two things to know:

- The backend image installs the **newest versions allowed by the lower bounds** in `backend/pyproject.toml` at
  build time (wheels only); there is no lock file. A rebuild can therefore pull newer libraries even without a
  Dependabot PR. The frontend uses the exact `package-lock.json`.
- Security fixes in the base images (`python:3.12-slim-bookworm`, `node:24-alpine`, `caddy:2-alpine`,
  `postgres:17-alpine`) arrive only when the images are rebuilt or pulled: `docker compose build --pull` then
  `docker compose up -d`. The web image also runs `apk upgrade` at build time, so a rebuild picks up Alpine fixes
  before a new `caddy:2-alpine` tag carries them. Tesseract, LibreOffice Writer (the PDF export, since 2026-12-11) and
  the fonts of the api image are Debian packages installed at build time: their fixes arrive with a rebuild that does
  not reuse the cached package layer (a new base image, or `docker compose build --pull --no-cache api`).

Locally, `make security` runs bandit, pip-audit and `npm audit --audit-level=high --omit=dev`.

## 10. Upgrades and migrations

```bash
deploy/scripts/backup.sh                 # 1. back up (database + files)
git pull                                 # 2. get the new version (or check out a release tag)
docker compose build --pull              # 3. build images with fresh base images
docker compose up -d                     # 4. migrate runs first, then api/worker are recreated, then web
docker compose ps -a                     # 5. migrate exited (0); api/web healthy; worker running
curl -fsS https://your.domain.tld/api/ready
```

- Migrations run automatically in the one-shot `migrate` container before `api` and `worker` start. All pending
  migrations run in one transaction under an advisory lock; if one fails, the schema stays as it was and `api`
  and `worker` do not start. Check `docker compose logs migrate`.
- Read the release notes for changes to `.env.example` (new or renamed variables) before step 4.
- **Rolling back:** check out the previous version and **restore the backup taken in step 1**. Do not rely on
  `alembic downgrade`; the initial revision's downgrade drops every table, and the downgrade of `0002` drops the
  language and legal-profile columns and moves users with the Hindi or Marathi interface to English.
- **Upgrading to migration `0002` (languages and legal profile).** It needs a UTF-8 database: on any other
  encoding `migrate` stops before changing anything ([Deployment §7.3](deployment.md#73-database-encoding)). It
  backfills every existing firm, case, document and chunk to the earlier behaviour (Hungarian profile and content
  language, vision switch on). The migration runs in one transaction: its `ALTER TABLE` statements lock `firms`,
  `users`, `taxonomy_items`, `cases`, `documents`, `chunks` and `templates` exclusively (reads too) until it
  commits. On a database with many documents the two plain `CREATE INDEX` builds of the partial full-text indexes
  on `chunks` are the long part (`CREATE INDEX CONCURRENTLY` is not possible inside the migration transaction).
  Plan a maintenance window.
- **Upgrading to migration `0003` (prefix search index).** It builds one more GIN index on `chunks`
  (`ix_chunks_fts_simple`, over `to_tsvector('simple', text)`), again a plain `CREATE INDEX` inside the migration
  transaction, which blocks writes to `chunks` while it runs; on a database with many documents plan a short
  window. It changes no data, and its downgrade only drops the index.
- **Upgrading to migration `0004` (firm AI model settings).** It adds one nullable column to `firms`
  (`ai_model_settings`, no backfill, no index), so it is quick. Every firm keeps the deployment defaults until an
  administrator chooses a model and effort per feature; the downgrade of `0004` drops those choices.
- Jobs that were running during the restart are re-queued automatically after 15 minutes (stale lock) if the
  worker did not finish them within its 120-second stop grace period.

## 11. Data deletion requests

Verdictum is used by the law firm, which decides about deletion as the data controller (the Data Fiduciary under
India's DPDP Act; verify). The table shows what the software can do today;
[Data model §10](data-model.md#10-retention-and-deletion) has the exact row-level behaviour and
[Security: privacy and GDPR considerations](security.md#privacy-and-gdpr-considerations) the wider context (this
is not legal advice).

| Request | How | What remains |
|---|---|---|
| Delete a whole matter | The **case owner** deletes the case (Case → delete; `DELETE /api/cases/{id}`). A firm admin who is not the owner can first add themselves as owner under Members (audited) | All documents, pages, chunks, analyses, Q&A, drafts, jobs and memberships of the case are deleted in one transaction; the encrypted files are deleted after the commit. Kept: `ai_usage` rows (case reference set to null) and the audit trail, including a `case.deleted` event with the case title and number of purged documents |
| Delete one document | Case owner deletes it (`DELETE /api/documents/{id}`) | Pages, chunks and the document's queued or failed ingest jobs are deleted, then (after the commit) the file. Kept: the `document.deleted` audit event (file name and SHA-256); analysis results, answers and draft versions keep the quotes they contained |
| Remove a user | Admin deactivates the user | Users are never hard-deleted (their name and e-mail remain linked to what they created and to the audit trail) |
| Delete a firm | Not supported | The append-only audit log references the firm; firm offboarding needs a manual, superuser-level procedure that does not exist yet |

Also consider:

- **Backups** still contain deleted data until they age out (`VERDICTUM_BACKUP_RETENTION_DAYS`, default 14) or
  are deleted; copies held elsewhere follow their own retention.
- **The AI provider**: content sent for analysis, Q&A or drafting is subject to the provider's retention terms.
- **Logs** are designed to contain ids and codes, not document text (see the traceback caveat in
  [§4.1](#41-format)); they rotate quickly ([§4.3](#43-retention)).
- There is no automatic retention period for audit events, AI usage rows, finished jobs or old invitations.

## 12. Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| `docker compose up` stops with `POSTGRES_APP_PASSWORD is not set` (or another `… is not set`) | `.env` missing or incomplete | `cp .env.example .env` and fill in every `CHANGE_ME` value |
| `api` keeps restarting; log shows `Refusing to start in production: …` | Unsafe production configuration | Fix each listed item ([Deployment §5.8](deployment.md#58-startup-checks-production-mode)) |
| `migrate` exits non-zero | Database not reachable, wrong owner password, or a failing migration | `docker compose logs migrate`; for password problems see the next row |
| Authentication errors after changing `POSTGRES_*_PASSWORD` in `.env` | The roles were created on first start with the old passwords | Set the new password with `\password` in psql ([Deployment §7.1](deployment.md#71-roles)), or revert `.env` |
| Browser cannot connect / connection closed on `http://<server-ip>` | Caddy refuses hosts other than the site address | Use the configured host name (`localhost` locally) |
| In the local TLS profile, `http://localhost:8080` redirects to `https://localhost/` (port 443) and fails | Caddy's HTTP→HTTPS redirect assumes the standard HTTPS port | Open `https://localhost:8443` directly, or use ports 80/443 |
| Login fails with `403 origin_rejected` | The address in the browser is not in `VERDICTUM_ALLOWED_ORIGINS` (scheme, host and port must match) | Correct `VERDICTUM_ALLOWED_ORIGINS`, then `docker compose up -d` |
| Login appears to work but the user is immediately signed out on plain HTTP | `VERDICTUM_COOKIE_SECURE=true` without HTTPS: the browser drops the `Secure` cookies (most browsers make an exception for `localhost`, so this shows up on other host names) | Use HTTPS, or the local evaluation profile |
| Changes fail with `403 csrf_failed` for everyone | Master key rotated (or the session cookie and CSRF cookie are out of sync) | Users reload the page, which re-issues the CSRF cookie, or sign out and in again ([§8.1](#81-master-key-verdictum_master_key)) |
| `401 session_expired` | Idle (30 min) or absolute (12 h) session limit reached | Expected; sign in again. Limits are configurable |
| `429 rate_limited` / `too_many_attempts` | Rate limit reached | Wait for `Retry-After` (the web client names the wait, for example "Please try again in 15 minutes."); for a locked account an admin can unlock it |
| Uploads stay "processing" | Worker stopped or crashed; or the job is waiting for a retry | `docker compose ps worker`, `docker compose logs worker`; restart the worker; check Admin → Jobs |
| Upload rejected with `413 file_too_large` | File larger than `VERDICTUM_MAX_UPLOAD_MB` (API) or `VERDICTUM_PROXY_MAX_UPLOAD` (Caddy) | Raise both together if larger files are needed |
| Upload rejected or document failed with `pdf_encrypted`, `pdf_unreadable`, `docx_unreadable`, `too_many_pages`, `macro_not_allowed`, … | The file itself is the problem | Ask the user to upload an unprotected, macro-free version; `too_many_pages` is bounded by `VERDICTUM_MAX_PAGES` |
| Scanned PDF has no text; warning `ocr_unavailable` or `ocr_low_confidence` | OCR disabled, Tesseract missing (outside the image) or a poor scan. Hindi and Marathi pages count as low confidence below 83 (60 for Hungarian and English); the viewer's page badge turns orange below the same threshold | Check `VERDICTUM_OCR_ENGINE`; consider the vision fallback: `VERDICTUM_OCR_VISION_FALLBACK=true` with a non-demo provider **and** the firm's switch in Admin → Settings ([Deployment §8.1](deployment.md#81-scanned-hindi-and-marathi-documents-and-the-vision-fallback)) |
| Warning `ocr_language_unavailable`, `language_mismatch` or `text_layer_suspect` on a document | The deployment has no OCR model for the document's language, the text looks like another language, or a Hindi or Marathi text layer is broken | See [§12.1](#121-document-language-warnings) |
| Changing a document's language answers `409 conflict` | The document is still uploaded or processing, or another change got there first | Wait until it is ready or failed, then try again ([§12.2](#122-changing-a-documents-language)) |
| `migrate` fails with `Verdictum migration 0002 needs a UTF8 database` | The database does not use UTF-8 | Move it to UTF-8 ([Deployment §7.3](deployment.md#73-database-encoding)); nothing was changed |
| Worker log `ocr.language_pack_missing` | A model of `VERDICTUM_OCR_LANGUAGES` is not installed (custom image or Tesseract outside the image) | Install the model or remove it from the allow-list, restart the worker, run the OCR self-test ([§3.1](#31-ocr-language-packs-and-the-self-test)) |
| AI requests fail with `402 ai_budget_exceeded` | The firm's monthly budget is used up (the check runs when the request is made, so no job is created) | Admin → Settings: raise or remove the budget, then the user starts the request again |
| AI jobs fail with `ai_misconfigured` | Missing or invalid API key, unknown model, or AWS credentials/permissions; for Bedrock also the missing `boto3`/`botocore` | Fix `.env`, `docker compose up -d`, then retry the failed jobs |
| AI jobs end with `ai_unavailable` after retries | Provider outage, timeouts or rate limits | Check the provider status; retry later from Admin → Jobs |
| `ai_refused` / `ai_output_truncated` | The model declined, or the output hit the token limit | See [AI pipeline §14](ai-pipeline.md#14-error-handling); a narrower question or fewer documents can help |
| `ai_request_failed` | The provider rejected the request, or its response was unusable; retrying the same request does not help | Check the `ai_usage` error code and the provider request id in Admin → Usage (latest calls), and the API/worker logs |
| Answers look generic or "canned"; a "DEMO MODE" badge ("DEMÓ MÓD" in Hungarian) is shown | `VERDICTUM_LLM_PROVIDER=demo` | Expected in demo mode; configure a real provider ([Deployment §8](deployment.md#8-choosing-the-ai-provider-claude-api-or-amazon-bedrock)) |
| Cannot create a case (`validation_error` on case type or stage) | The firm has no active taxonomy | Admin → Settings: create at least one case type and one procedural stage |
| The PDF items of a draft's *Export* menu are disabled ("PDF export is not available on this server"); `GET /api/drafts/{id}/versions/{n}/export.pdf` answers `503 pdf_unavailable` | The API finds no LibreOffice: an API outside the api image, a custom image, or a `VERDICTUM_LIBREOFFICE_PATH` that names a missing program (nothing else is tried then) | Use the standard api image, or install LibreOffice and set (or clear) `VERDICTUM_LIBREOFFICE_PATH`, then `docker compose up -d`; `GET /api/meta` then reports `pdf_export: true` ([§12.4](#124-pdf-export-of-drafts-libreoffice)) |
| A PDF export fails with `503 pdf_failed` ("The PDF could not be created", "took too long" or "The PDF converter is busy") | The conversion failed, took longer than `VERDICTUM_PDF_TIMEOUT_SECONDS`, or every conversion slot of the process stayed busy for that long | `docker compose logs api` (lines `pdf export: …`); try again, or export the Word file meanwhile; if it keeps happening, raise the timeout or `VERDICTUM_PDF_MAX_CONCURRENT` within the memory limit ([§12.4](#124-pdf-export-of-drafts-libreoffice)) |
| On Windows (the API running natively), every PDF export fails with `503 pdf_failed` and the API logs `pdf export: the temporary directory path is too long for LibreOffice on Windows (… characters, at most 130): set TEMP to a shorter directory` | `TEMP` points to a directory so deep that LibreOffice's profile path would pass 130 characters; LibreOffice crashes beyond about 147 ([Deployment §5.11](deployment.md#511-pdf-export-of-drafts-libreoffice)) | Set `TEMP` (and `TMP`) of the API process to a short directory, for example `C:\Temp`, and restart the API |
| `docker compose --profile demo run --rm seed` exits with `error: refusing to load demo data into a production environment` | `VERDICTUM_ENV=production` (also the compose default when the variable is unset) | Expected: demo accounts must not exist in production. Seed only an evaluation stack ([Deployment §9.1](deployment.md#91-demo-data-evaluation-only)) |
| The seed says the demo data is already loaded, or refuses because demo addresses already exist | The seed never changes existing data | On an evaluation stack only: start from an empty database ([§12.3](#123-resetting-a-demo-or-development-database)) |
| `backup.sh: the db service is not running` | Backup started while the stack is down | `docker compose up -d db`, then rerun |
| CI's container job fails on Trivy | A new fixable CRITICAL CVE in a base image or package, or a CRITICAL secret-scan finding | Rebuild with updated base images / merge the Dependabot PR. For a secret finding, check whether a real secret was baked into the image; a false positive in installed third-party packages belongs in `.github/trivy-secret.yaml` |

### 12.1 Document language warnings

Every document has a content language, chosen at upload (default: the case's language, otherwise the firm's
default). It decides the OCR models, the page labels and the search configuration. Ingestion never changes it on its
own; when something does not fit, the document gets a warning, which the web client shows with an explanation.

| Warning | Meaning | What to do |
|---|---|---|
| `ocr_language_unavailable` | The allow-list `VERDICTUM_OCR_LANGUAGES` lacks the first Tesseract model of the document's language (for example `hin` for a Hindi document), and vision did not read the page. Pages with a text layer are kept; scanned pages have no text | Add the model to the allow-list (the image contains `hun`, `eng`, `hin` and `mar`) and run `docker compose up -d`. Documents processed before keep their state; there is no "process again in the same language" action. Either an editor changes the document's language to another allowed one and, once that run has finished, back again ([§12.2](#122-changing-a-documents-language); two re-processings, both counted against the upload limit), or the case owner deletes it and it is uploaded again, after which the source links of earlier AI results to it answer `404` |
| `language_mismatch` | The detected script or language disagrees with the chosen one: another script (Latin against Devanagari, unless the chosen script still has at least 20 % of the letters, as in bilingual forms), Hungarian against English, or Hindi against Marathi on strong evidence only (at least 10 marker words, 2 to 1). The language is never switched automatically | Check the document. If the language is wrong, an editor uses *Re-run OCR as …* (offered when the detected language is allowed for the firm) or *Change language…* ([§12.2](#122-changing-a-documents-language)) |
| `text_layer_suspect` | A Hindi or Marathi PDF has a text layer that is not usable text, and a Tesseract re-read did not replace it. *Fragmented*: more than 20 % of the Devanagari words are split apart (Chrome and many other producers print Devanagari this way). *Legacy font*: non-Unicode Devanagari that reads back as Windows-1252 (Latin) characters; Shree-Lipi, the usual legacy font family in Maharashtra, is the primary check and Kruti Dev the second signal. The re-read uses Tesseract only, never vision, and replaces the layer only when it reaches the language's confidence threshold (83) and is better | Search and quotes on these pages may be unreliable. Check that the Tesseract models are installed ([§3.1](#31-ocr-language-packs-and-the-self-test)); without them the layer is kept and flagged. Otherwise upload a scan or an image-only PDF of the document, which OCR reads, or a Unicode version such as the Word file. Verdictum does not convert legacy fonts |

`ocr_low_confidence` and `ocr_unavailable` are in the table above. For Hindi and Marathi the low-confidence
threshold is 83, so a page read below 83 has the warning and an orange page badge in the viewer (60 for
Hungarian and English).

### 12.2 Changing a document's language

An editor of the case changes the language with the document's *Change language…* action in the viewer (or
*Re-run OCR as …* on a `language_mismatch` warning). A failed document opens in the viewer from the documents list
too, so its language can be changed the same way. The API is `PATCH /api/documents/{document_id}` with
`{"content_language": "mr"}`.

- The document is processed again in the new language: OCR with that language's models, new page labels, new
  passages and the new search configuration. Its queued or failed ingest jobs are dropped and one new
  `document.ingest` job is queued. The warnings of the previous run are dropped at once (the upload warnings
  `duplicate_document` and `pdf_active_content` stay), and the viewer loads the new page text once the run has
  finished. With vision OCR on, a scan can cause new `ocr.vision` calls.
- Only the document languages of the firm's legal profile are allowed (Hungarian profile: Hungarian and English;
  India profile: English, Hindi and Marathi); any other gets 422 `validation_error` (field code
  `invalid_language`). For a ready or failed document, the language it already has answers 200 and changes
  nothing.
- While the document is uploaded or processing, the change answers `409 conflict`, and so does the second of two
  concurrent changes, so a double click queues one job; the dialog stays open and says that the document is being
  processed. Try again when the document is ready or failed.
- Every request counts against the upload limit (100 per user per hour, shared with uploads), because a change runs
  OCR again; beyond it the answer is `429 rate_limited`.
- It is audited as `document.language_changed` (file name, previous and new language).
- Analyses, answers and drafts made before keep their quotes. Because the passages were replaced, their source links
  now open the stored page with the stored quote instead of the exact passage.

### 12.3 Resetting a demo or development database

Demo data belongs on evaluation stacks only ([Deployment §9.1](deployment.md#91-demo-data-evaluation-only)), and the
seed never changes existing data:

- A stack from before the Indian languages needs no reset: `migrate` applies migration `0002` on the next
  `docker compose up` and keeps the existing data as it was (Hungarian profile and content language). A demo seeded
  before the Indian set existed gets only the Indian firm (Deshpande & Associates, Advocates) on the next seed run.
  `--only hu` or `--only in` loads one set; without `samples/in` the Indian set is skipped.
- An interrupted seed run is reported (exit code 1), not completed later. To load the demo again, start from an
  empty database: `docker compose down -v` (this **deletes all data** of the stack, documents included), then
  `docker compose up -d` and `docker compose --profile demo run --rm seed` (or `make stack-seed`).
- A local development database without Docker (SQLite) is reset by deleting `backend/data/`; for one created
  before migration `0002`, see [Development §4](development.md#4-running-the-app-locally).
- Never reset or seed a database that holds client data. The seed refuses production mode unless it is
  explicitly overridden ([Deployment §9.1](deployment.md#91-demo-data-evaluation-only)).

### 12.4 PDF export of drafts (LibreOffice)

Since 2026-12-11 the `api` container converts drafts to PDF with LibreOffice
([Deployment §5.11](deployment.md#511-pdf-export-of-drafts-libreoffice)). The settings an operator may change:

- `VERDICTUM_PDF_MAX_CONCURRENT` (default 2): conversions at once **per API process**, so `VERDICTUM_API_WORKERS` ×
  this value LibreOffice processes can run together (4 with the defaults). Each takes an estimated 150 to 250 MB (not
  measured on the stack) next to the API processes, within the `api` limits of 1536 MB memory and 256 PIDs (threads
  count too). Watch `docker stats` while several lawyers export; raise `mem_limit` before raising this value or
  `VERDICTUM_API_WORKERS`, or lower it on a small host.
- `VERDICTUM_PDF_TIMEOUT_SECONDS` (default 60, 5 to 600): the longest a conversion, or the wait for a free slot, may
  take; then the request fails with `503 pdf_failed` and the LibreOffice process tree is killed.
- `VERDICTUM_LIBREOFFICE_PATH` (default empty: the image's `soffice`): only for an API outside the image.

After `docker compose up -d` (or a restart of `api`), the first PDF of each API process is slower: the process first
builds a LibreOffice profile from a blank Word file. The API logs `pdf export: converted in … s (… bytes)` for each
conversion and a warning with the reason when one fails, times out or waits too long for a slot; never the document's
text (LibreOffice's own output is discarded). On Windows outside Docker, a warning that the temporary directory path is
too long means `TEMP` must be shorter (see the troubleshooting table above). A failed conversion leaves no
`draft.exported` audit entry.

## 13. Incident response basics

This is a starting point, not a full incident-response plan; agree roles and contacts with the firm before
go-live.

1. **Detect and record.** Note the time, what was observed, request ids, affected firm, users and cases.
2. **Contain.**
   - A compromised account: Admin → Users → deactivate (revokes all sessions) or revoke sessions; reset MFA.
   - A leaked API key or database password: rotate it ([§8.2](#82-other-secrets)).
   - A leaked master key: rotate it ([§8.1](#81-master-key-verdictum_master_key)). Note that rotation protects
     new data only; data encrypted under the leaked key remains decryptable by anyone holding that key and a copy
     of the data.
   - Suspected server compromise: take the stack off the network (`VERDICTUM_BIND_ADDRESS=127.0.0.1` and
     `docker compose up -d web`, or a firewall rule) while preserving evidence.
3. **Preserve evidence.** Export the audit log as CSV for the relevant period, save the container logs
   (`docker compose logs --no-color > incident-logs.txt`; they rotate quickly), take a backup, and keep copies
   read-only.
4. **Assess.** Use the audit log filters (`auth.login.failure`, `auth.login.locked`, `document.downloaded`,
   `draft.exported`, `user.*`, `audit.exported`) and the request ids to establish what was accessed.
5. **Notify.** The firm, as data controller, may have legal notification duties (for example under the GDPR
   towards the supervisory authority and affected clients) with short deadlines. For a firm in India, once the
   breach rule of the DPDP Rules, 2025 applies (about May 2027), the duty is to inform each affected person and
   the Data Protection Board without delay and to send the Board a detailed report within 72 hours of becoming
   aware of the breach (verify with Indian counsel; [Security](security.md#india-dpdp-act-2023-and-dpdp-rules-2025)).
   Escalate to the firm's responsible person immediately; this runbook does not give legal advice.
6. **Recover.** Fix the root cause, restore from backup if data was damaged, and verify with
   [Deployment §12](deployment.md#12-production-readiness-checklist).
7. **Learn.** Write a short post-incident review and update this runbook.

Vulnerability reports from third parties follow [SECURITY.md](../SECURITY.md).

## 14. Known operational gaps

| Gap | Workaround today | Possible next step |
|---|---|---|
| No metrics endpoint, dashboards or alerting | External probe of `/api/ready`; log-based alerts on `ERROR` lines and failed jobs | Prometheus metrics, alert rules |
| No worker healthcheck | Watch container state, logs and queued-job age | Heartbeat row or file checked by a healthcheck |
| Short local log retention (10 MB × 5 per container) | Ship logs to a central system | Logging driver or agent configuration |
| E-mail only for AI budget alerts, batch drafts and hearing reminders: no invitation or password-reset e-mails, and none for other jobs | Admins copy invitation links | Use the SMTP delivery of the budget alerts, batch drafts and hearing reminders (`services/mail.py`) for invitations and a password-reset flow |
| No re-encryption tool after key rotation | Keep retired keys in `VERDICTUM_PREVIOUS_MASTER_KEYS` | Re-encryption command |
| No retention periods for audit events, AI usage, finished jobs, invitations | Tables grow; monitor database size | Configurable retention jobs (audit retention needs a superuser-level design, because the table is append-only) |
| No firm offboarding or deletion | – | Documented superuser procedure |
| Admin job view is per firm | Superuser SQL query ([§6.3](#63-monitoring-and-retrying)) | Operator console |
| No malware scanning of uploads | Uploads are restricted to validated PDF/DOCX, macros rejected | AV scanning step in ingestion |
| A missing Tesseract model does not fail ingestion (Tesseract reads with `eng` alone) | The image build and CI check the models; worker log `ocr.language_pack_missing`; OCR self-test ([§3.1](#31-ocr-language-packs-and-the-self-test)) | Fail or flag such pages in ingestion (open question for the product owner) |
| No "process again in the same language" action | Delete the document and upload it again | An admin re-process action |
