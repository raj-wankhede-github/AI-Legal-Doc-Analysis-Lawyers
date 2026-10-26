# Verdictum developer tasks.  `make help` lists them.
#
# Windows: run from Git Bash. GNU make is not bundled with Git for Windows; install it with one of
#   winget install ezwinports.make      |   choco install make      |   scoop install make
# The recipes use bash (SHELL below), the backend virtualenv at backend/.venv and Docker Desktop.
# Paths with spaces are not supported for the repository location.

SHELL := bash
.SHELLFLAGS := -eu -o pipefail -c
.DEFAULT_GOAL := help
MAKEFLAGS += --no-print-directory

ifeq ($(OS),Windows_NT)
  PYTHON ?= python
  VENV_PY := .venv/Scripts/python.exe
  # Git Bash rewrites "/data"-style arguments into Windows paths; containers need them verbatim.
  export MSYS_NO_PATHCONV := 1
else
  PYTHON ?= python3
  VENV_PY := .venv/bin/python
endif

COMPOSE ?= docker compose
ARGS ?=

.PHONY: help venv install dev-api dev-worker dev-web seed test test-backend test-frontend test-pg \
        lint format typecheck security build up down logs ps backup stack-seed clean

help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

# ----------------------------------------------------------------------------- setup
venv: ## Create backend/.venv (Python 3.12)
	cd backend && $(PYTHON) -m venv .venv && $(VENV_PY) -m pip install --upgrade pip

install: ## Install backend (editable, with dev tools) and frontend dependencies
	cd backend && $(VENV_PY) -m pip install -e ".[dev]"
	cd frontend && npm ci

# ----------------------------------------------------------------------------- local development
# SQLite + demo AI provider by default (no Docker needed). The worker runs as a separate process;
# alternatively set VERDICTUM_WORKER_EMBEDDED=true for dev-api.
dev-api: ## Run the API with auto-reload on http://localhost:8000 (SQLite, demo provider)
	cd backend && $(VENV_PY) -m uvicorn verdictum.main:app --reload --host 127.0.0.1 --port 8000

dev-worker: ## Run the background worker against the same database
	cd backend && $(VENV_PY) -m verdictum.worker

dev-web: ## Run the Vite dev server on http://localhost:5173 (proxies /api to :8000)
	cd frontend && npm run dev

seed: ## Load demo data into the local development database (python -m verdictum.seed)
	cd backend && $(VENV_PY) -m verdictum.seed

# ----------------------------------------------------------------------------- quality
test: test-backend test-frontend ## Run all unit/integration tests (SQLite)

test-backend: ## Backend pytest on SQLite (ARGS="-k name" to filter)
	cd backend && $(VENV_PY) -m pytest -q $(ARGS)

test-frontend: ## Frontend Vitest
	cd frontend && npm test

test-pg: ## Backend pytest on a throwaway PostgreSQL 17 container (ARGS="-m postgres" for PG-only tests)
	bash deploy/scripts/test-pg.sh $(ARGS)

lint: ## Ruff (lint + format check) and ESLint
	cd backend && $(VENV_PY) -m ruff check verdictum tests alembic && $(VENV_PY) -m ruff format --check verdictum tests alembic
	cd frontend && npm run lint

format: ## Apply ruff formatting and auto-fixes
	cd backend && $(VENV_PY) -m ruff check --fix verdictum tests alembic && $(VENV_PY) -m ruff format verdictum tests alembic

typecheck: ## mypy --strict (backend) and tsc (frontend)
	cd backend && $(VENV_PY) -m mypy
	cd frontend && npm run typecheck

security: ## bandit, pip-audit and npm audit
	cd backend && PYTHONIOENCODING=utf-8 $(VENV_PY) -m bandit -q -c pyproject.toml -r verdictum -ll -ii
	cd backend && $(VENV_PY) -m pip_audit --progress-spinner off --skip-editable
	cd frontend && npm audit --audit-level=high --omit=dev

# ----------------------------------------------------------------------------- docker stack
# Uses ./.env (copy .env.example and fill in the secrets first).
build: ## Build the api and web images
	$(COMPOSE) build

up: ## Build and start the stack (db, migrate, api, worker, web)
	@test -f .env || { echo "Missing .env - copy .env.example to .env and set the secrets"; exit 1; }
	$(COMPOSE) up -d --build

down: ## Stop the stack (data volumes are kept; `docker compose down -v` deletes ALL data)
	$(COMPOSE) down

logs: ## Follow the logs of all services
	$(COMPOSE) logs -f --tail=200

ps: ## Show service status
	$(COMPOSE) ps -a

stack-seed: ## Load demo data into the running stack (compose profile "demo")
	$(COMPOSE) --profile demo run --rm seed

backup: ## Dump PostgreSQL + archive the document store into ./backups (see deploy/scripts/backup.sh)
	bash deploy/scripts/backup.sh

clean: ## Remove local caches and build output (keeps virtualenv, node_modules and data)
	rm -rf backend/.pytest_cache backend/.mypy_cache backend/.ruff_cache backend/htmlcov backend/.coverage \
		backend/coverage.xml frontend/dist frontend/coverage

# ----------------------------------------------------------------------------- OCR proof (Docker)
# The Hindi/Marathi OCR proof of CI, locally: builds the backend image under a name that cannot collide with
# your own tags, checks its Tesseract models (hun, eng, hin, mar) and runs `python -m verdictum.ocr_selftest`
# on samples/ocr-smoke in a locked-down container (ARGS=--report-only: sanity gates only, no thresholds).
# It deletes nothing: at the end it prints the commands that remove only the images this run added
# (docs/design/indic/DESIGN.md, Appendix D).
OCR_SMOKE_IMAGE := verdictum-indic-verify/api:indic

.PHONY: ocr-smoke
ocr-smoke: ## Build the backend image and run the Hindi/Marathi OCR self-test in it (deletes nothing)
	@images_before="$$(docker image ls -q --no-trunc | sort -u)"; \
	cache_before="$$(docker builder du 2>/dev/null | tail -n 1 || true)"; \
	fixtures="$$(cd samples/ocr-smoke && { pwd -W 2>/dev/null || pwd; })"; \
	status=0; \
	( docker build -t $(OCR_SMOKE_IMAGE) backend || exit; \
	  langs="$$(docker run --rm --network none --entrypoint tesseract $(OCR_SMOKE_IMAGE) --list-langs 2>/dev/null)" \
	    || exit; \
	  for l in hun eng hin mar; do \
	    printf '%s\n' "$$langs" | grep -qx "$$l" \
	      || { echo "tesseract language pack missing in image: $$l" >&2; exit 1; }; \
	  done; \
	  docker run --rm --network none --read-only --tmpfs /tmp:size=256m --cap-drop ALL \
	    --security-opt no-new-privileges:true \
	    -v "$$fixtures:/fixtures:ro" $(OCR_SMOKE_IMAGE) \
	    python -m verdictum.ocr_selftest --fixtures /fixtures $(ARGS) \
	) || status=$$?; \
	added="$$(comm -13 <(printf '%s\n' "$$images_before") <(docker image ls -q --no-trunc | sort -u))"; \
	echo; \
	echo "make ocr-smoke deleted nothing. To remove only what this run added (DESIGN.md Appendix D):"; \
	if [ -n "$$added" ]; then printf '  docker image rm -f %s\n' $$added; else echo "  (no new images)"; fi; \
	echo "  build cache before this run: $${cache_before:-unknown} (now: docker builder du)"; \
	echo "  docker builder prune -af   # only if the cache was empty (Total: 0B) before this run"; \
	exit $$status
