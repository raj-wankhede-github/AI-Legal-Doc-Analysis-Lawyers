#!/usr/bin/env bash
# Run the backend test-suite against a throwaway PostgreSQL 17 container (removed afterwards).
#
#   deploy/scripts/test-pg.sh                 # full suite on PostgreSQL (incl. migrations + RLS tests)
#   deploy/scripts/test-pg.sh -m postgres     # only the PostgreSQL-specific tests
#   make test-pg ARGS="-k rls"
#
# The container publishes 5432 on a random loopback port (Docker Desktop on Windows reserves many fixed
# ports, so `-p 127.0.0.1::5432` + `docker port` is used). Extra arguments are passed to pytest.

set -Eeuo pipefail
export MSYS_NO_PATHCONV=1

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
backend="$repo_root/backend"
if [ -x "$backend/.venv/Scripts/python.exe" ]; then
    python="$backend/.venv/Scripts/python.exe"
elif [ -x "$backend/.venv/bin/python" ]; then
    python="$backend/.venv/bin/python"
else
    echo "test-pg.sh: backend virtualenv not found (make venv install)" >&2
    exit 1
fi

name="verdictum-test-pg-$$"
password=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
# -v: also remove the image's anonymous data volume (`docker rm -f` alone would leave one behind per run).
cleanup() { docker rm -f -v "$name" > /dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --rm --name "$name" \
    -e POSTGRES_USER=postgres -e POSTGRES_PASSWORD="$password" -e POSTGRES_DB=verdictum_test \
    -p 127.0.0.1::5432 postgres:17-alpine > /dev/null

for _ in $(seq 1 60); do
    if docker exec "$name" pg_isready -U postgres -d verdictum_test -h 127.0.0.1 -q 2> /dev/null; then
        break
    fi
    sleep 1
done
docker exec "$name" pg_isready -U postgres -d verdictum_test -h 127.0.0.1 -q \
    || { echo "test-pg.sh: PostgreSQL did not become ready" >&2; exit 1; }

port=$(docker port "$name" 5432/tcp | head -n 1 | sed 's/.*://')
export VERDICTUM_TEST_DATABASE_URL="postgresql+psycopg://postgres:${password}@127.0.0.1:${port}/verdictum_test"
echo "test-pg.sh: PostgreSQL 17 on 127.0.0.1:${port}"

cd "$backend"
"$python" -m pytest -q "$@"
