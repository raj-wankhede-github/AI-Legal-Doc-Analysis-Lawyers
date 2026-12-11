# syntax=docker/dockerfile:1
#
# Verdictum backend image: API (default command), background worker and database migrations.
#
#   docker build -t verdictum/api backend
#   api      (default)   uvicorn verdictum.main:app ...      (port 8000, internal network only)
#   worker               python -m verdictum.worker
#   migrate              alembic upgrade head                (needs VERDICTUM_MIGRATION_DATABASE_URL)
#
# Build stage: resolves and installs wheels only (no compilers, no sdist build scripts).
# Runtime stage: Python + Tesseract (hun, eng, hin, mar) + LibreOffice Writer (PDF export) + the virtualenv +
# application source; runs as uid 10001.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

# --------------------------------------------------------------------------- build
FROM ${PYTHON_IMAGE} AS build

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    PYTHONDONTWRITEBYTECODE=1

RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH

WORKDIR /build
# Only the dependency list -> this layer is cached until pyproject.toml changes.
COPY pyproject.toml ./
RUN python -c "import pathlib, tomllib; deps = tomllib.loads(pathlib.Path('pyproject.toml').read_text())['project']['dependencies']; pathlib.Path('requirements.txt').write_text(chr(10).join(deps) + chr(10))" \
 && pip install --retries 5 --timeout 60 --only-binary=:all: --requirement requirements.txt \
 && pip uninstall --yes pip \
 && find /opt/venv -type d -name __pycache__ -prune -exec rm -rf {} + \
 && python -m compileall -q -j 0 /opt/venv/lib

# --------------------------------------------------------------------------- runtime
FROM ${PYTHON_IMAGE} AS runtime

LABEL org.opencontainers.image.title="verdictum-backend" \
      org.opencontainers.image.description="Verdictum API, worker and migrations" \
      org.opencontainers.image.licenses="Proprietary"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    PYTHONPATH=/app \
    HOME=/tmp \
    VERDICTUM_ENV=production \
    VERDICTUM_STORAGE_DIR=/data/storage \
    VERDICTUM_OCR_ENGINE=tesseract \
    VERDICTUM_OCR_LANGUAGES=hun+eng+hin+mar

# OCR engine + Tesseract (hun, eng, hin, mar, mar_best) models; each document is OCR'd only with the models of its
# content language. hun, eng and mar are the Debian "fast" tessdata packages. No recommends (keeps compilers, docs and X11
# out of the image).
RUN apt-get update \
 && apt-get install --yes --no-install-recommends \
            tesseract-ocr tesseract-ocr-hun tesseract-ocr-eng tesseract-ocr-mar \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*
# PDF export of drafts (verdictum/services/pdf_export.py): LibreOffice Writer without a GUI converts the Word
# export, with fonts metric-compatible with those of the Word files (Liberation Serif for Times New Roman, Carlito
# and Caladea for Calibri and Cambria) and Noto Sans/Serif Devanagari for the complex-script font Nirmala UI;
# fontconfig/60-verdictum-fonts.conf maps the names. Of fonts-noto-core only the Devanagari files are installed
# (dpkg path filter). The build fails when soffice is missing or a font name does not map.
COPY fontconfig/60-verdictum-fonts.conf /etc/fonts/conf.d/60-verdictum-fonts.conf
RUN printf '%s\n' \
            'path-exclude=/usr/share/fonts/truetype/noto/*' \
            'path-include=/usr/share/fonts/truetype/noto/NotoSansDevanagari*' \
            'path-include=/usr/share/fonts/truetype/noto/NotoSerifDevanagari*' \
            > /etc/dpkg/dpkg.cfg.d/verdictum-noto-devanagari \
 && apt-get update \
 && apt-get install --yes --no-install-recommends \
            libreoffice-writer-nogui fontconfig fonts-liberation2 fonts-crosextra-carlito \
            fonts-crosextra-caladea fonts-noto-core \
 && apt-get clean \
 && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/* \
 && fc-cache -f \
 && test -x /usr/bin/soffice \
 && fc-match 'Times New Roman' | grep -q '"Liberation Serif"' \
 && fc-match 'Nirmala UI' | grep -q '"Noto Sans Devanagari"'
# hin is the tessdata_best script/Devanagari model under the name hin (OB-1: the hin models misread Latin digits),
# downloaded at build time from a pinned commit and checked by SHA-256 twice (ADD --checksum, then sha256sum -c);
# nothing is downloaded at runtime. It goes into the tessdata directory apt created: directories that ADD creates
# itself would get the file's --chmod mode (0644, which nobody can traverse without CAP_DAC_OVERRIDE).
ADD --checksum=sha256:7ffe34c3cf6d512d2713a83c1f7ca580ae19e2e17d2b71c3f70e225652f907ce --chmod=644 \
    https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/e12c65a915945e4c28e237a9b52bc4a8f39a0cec/script/Devanagari.traineddata \
    /usr/share/tesseract-ocr/5/tessdata/hin.traineddata
# mar_best is the tessdata_best mar model of the same commit, for the Marathi cross-check only
# (VERDICTUM_OCR_CROSS_CHECK, OB-33): Marathi pages are read with the Debian mar model, and mar_best decides only
# whether a letter the main reading has as ba is va. Pinned and checked the same way as hin.
ADD --checksum=sha256:799405456528ffd688bc8173ea9179c0646120436ac35099dccb175c4c70f652 --chmod=644 \
    https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/e12c65a915945e4c28e237a9b52bc4a8f39a0cec/mar.traineddata \
    /usr/share/tesseract-ocr/5/tessdata/mar_best.traineddata
# The build fails when the Hindi or the mar_best model does not match its checksum, or when
# `tesseract --list-langs`, run as the runtime user (uid 10001), lacks one of the five models.
RUN printf '%s\n' \
            "7ffe34c3cf6d512d2713a83c1f7ca580ae19e2e17d2b71c3f70e225652f907ce  /usr/share/tesseract-ocr/5/tessdata/hin.traineddata" \
            "799405456528ffd688bc8173ea9179c0646120436ac35099dccb175c4c70f652  /usr/share/tesseract-ocr/5/tessdata/mar_best.traineddata" \
    | sha256sum -c - \
 && python -m pip uninstall --yes --root-user-action=ignore pip \
 && groupadd --system --gid 10001 verdictum \
 && useradd --system --uid 10001 --gid verdictum --home-dir /nonexistent --no-create-home \
            --shell /usr/sbin/nologin verdictum \
 && mkdir -p /data/storage \
 && chown -R verdictum:verdictum /data \
 && chmod 0700 /data/storage \
 && langs="$(setpriv --reuid=10001 --regid=10001 --clear-groups tesseract --list-langs 2>/dev/null)" \
 && for l in hun eng hin mar mar_best; do printf '%s\n' "$langs" | grep -qx "$l" || { echo "missing tessdata: $l" >&2; exit 1; }; done

COPY --from=build /opt/venv /opt/venv

WORKDIR /app
# Application code is owned by root and read-only for the runtime user.
COPY alembic.ini ./
COPY alembic ./alembic
COPY verdictum ./verdictum
# Build-time smoke: the app imports, the Hungarian and Indian demo fixtures and the India prompt set are in the
# image, and the OCR self-test (`python -m verdictum.ocr_selftest`, run by CI and `make ocr-smoke`) imports on
# its own, without a database.
RUN python -m compileall -q -j 0 /app/verdictum /app/alembic \
 && python -c "import verdictum.main, verdictum.worker, verdictum.models" \
 && test -f /app/verdictum/ai/demo/fixtures/sample_case_facts.json \
 && test -f /app/verdictum/ai/demo/fixtures/in_sample_case_facts.json \
 && test -f /app/verdictum/ai/prompts/system_legal_analyst_in.md \
 && python -c "import verdictum.ocr_selftest"

USER 10001:10001
EXPOSE 8000

# Liveness of the API process (the readiness probe /api/ready also checks the database; compose uses it).
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=4).status == 200 else 1)"]

# Reachable only on the internal Docker network behind Caddy. Proxy headers are trusted from any peer
# because nothing but Caddy can reach this port; set VERDICTUM_TRUST_PROXY_HEADERS=true together with it.
# Access logs are off: request paths can contain invitation tokens (Caddy writes redacted access logs).
# Worker processes: WEB_CONCURRENCY (uvicorn default 1).
CMD ["uvicorn", "verdictum.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips=*", "--no-server-header", "--no-access-log", \
     "--timeout-graceful-shutdown", "30"]
