#!/usr/bin/env bash
# Verdictum backup: PostgreSQL logical dump + the encrypted document store, from the running compose stack.
#
#   deploy/scripts/backup.sh            (run from anywhere; Linux, macOS or Git Bash on Windows)
#   make backup
#
# Produces in VERDICTUM_BACKUP_DIR (default ./backups, mode 700):
#   verdictum-<UTC timestamp>-db.dump        pg_dump custom format (verified with pg_restore --list)
#   verdictum-<UTC timestamp>-storage.tar    document blobs (already AES-256-GCM encrypted by the app)
#   verdictum-<UTC timestamp>.sha256         checksums
# With VERDICTUM_BACKUP_AGE_RECIPIENT set, both files are additionally encrypted with `age` (*.age) and the
# plaintext copies are removed. Strongly recommended: the database dump contains the extracted document text
# (pages/chunks) and personal data in plain form. Old backups beyond VERDICTUM_BACKUP_RETENTION_DAYS
# (default 14) are deleted.
#
# The master key (VERDICTUM_MASTER_KEY) is NOT part of the backup. Store it separately (password manager /
# vault); without it the document blobs and MFA secrets cannot be decrypted.
#
# Restore (into a fresh stack with the same .env — the init script recreates the roles):
#   docker compose up -d db
#   docker compose exec -T db pg_restore -U postgres -d verdictum --clean --if-exists --exit-on-error \
#       < backups/verdictum-<ts>-db.dump
#   docker compose run --rm --no-deps -T --entrypoint tar worker -C /data -xf - \
#       < backups/verdictum-<ts>-storage.tar
#   docker compose up -d
# (decrypt *.age first: age -d -i key.txt -o file file.age)
#
# Environment overrides: VERDICTUM_COMPOSE_ENV_FILE (default <repo>/.env), VERDICTUM_COMPOSE_PROJECT.

set -Eeuo pipefail
export MSYS_NO_PATHCONV=1 # Git Bash: do not rewrite container paths such as /data

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
env_file=${VERDICTUM_COMPOSE_ENV_FILE:-$repo_root/.env}

die() {
    echo "backup.sh: $*" >&2
    exit 1
}

# Read KEY=VALUE from the env file without executing it (the file is data, not a script).
env_value() {
    local key=$1 default=${2-}
    local value=""
    if [ -f "$env_file" ]; then
        value=$(grep -E "^[[:space:]]*${key}=" "$env_file" | tail -n 1 | cut -d= -f2- || true)
        value=${value%$'\r'}
        value=${value#\"}
        value=${value%\"}
    fi
    printf '%s' "${value:-$default}"
}

command -v docker >/dev/null 2>&1 || die "docker is not installed"
[ -f "$env_file" ] || die "env file not found: $env_file"

compose=(docker compose --project-directory "$repo_root" --env-file "$env_file")
if [ -n "${VERDICTUM_COMPOSE_PROJECT:-}" ]; then
    compose+=(-p "$VERDICTUM_COMPOSE_PROJECT")
fi

pg_user=$(env_value POSTGRES_USER postgres)
pg_db=$(env_value POSTGRES_DB verdictum)
backup_dir=$(env_value VERDICTUM_BACKUP_DIR ./backups)
retention_days=$(env_value VERDICTUM_BACKUP_RETENTION_DAYS 14)
age_recipient=$(env_value VERDICTUM_BACKUP_AGE_RECIPIENT "")

case "$retention_days" in
    '' | *[!0-9]*) die "VERDICTUM_BACKUP_RETENTION_DAYS must be a number" ;;
esac
case "$backup_dir" in
    /* | [A-Za-z]:*) ;;
    *) backup_dir="$repo_root/${backup_dir#./}" ;;
esac
if [ -n "$age_recipient" ]; then
    command -v age >/dev/null 2>&1 || die "VERDICTUM_BACKUP_AGE_RECIPIENT is set but 'age' is not installed"
fi

umask 077
mkdir -p "$backup_dir"
chmod 700 "$backup_dir" 2>/dev/null || true

stamp=$(date -u +%Y%m%dT%H%M%SZ)
prefix="$backup_dir/verdictum-$stamp"
db_file="$prefix-db.dump"
storage_file="$prefix-storage.tar"
partial=("$db_file.partial" "$storage_file.partial")
cleanup() { rm -f "${partial[@]}"; }
trap cleanup EXIT

"${compose[@]}" ps --status running --services 2>/dev/null | grep -qx db \
    || die "the db service is not running (docker compose up -d db)"

echo "backup.sh: dumping database $pg_db"
# Superuser dump: the owner/app roles are subject to FORCE ROW LEVEL SECURITY and would see nothing.
"${compose[@]}" exec -T db pg_dump -U "$pg_user" -d "$pg_db" --format=custom --compress=6 \
    > "$db_file.partial"
"${compose[@]}" exec -T db pg_restore --list < "$db_file.partial" > /dev/null \
    || die "database dump failed verification"
mv "$db_file.partial" "$db_file"

echo "backup.sh: archiving document storage"
if "${compose[@]}" ps --status running --services 2>/dev/null | grep -qx api; then
    "${compose[@]}" exec -T api tar -C /data -cf - storage > "$storage_file.partial"
else
    "${compose[@]}" run --rm --no-deps -T --entrypoint tar worker -C /data -cf - storage \
        > "$storage_file.partial"
fi
tar -tf - < "$storage_file.partial" > /dev/null || die "storage archive failed verification"
mv "$storage_file.partial" "$storage_file"

files=("$db_file" "$storage_file")
if [ -n "$age_recipient" ]; then
    echo "backup.sh: encrypting with age"
    encrypted=()
    for file in "${files[@]}"; do
        age --encrypt --recipient "$age_recipient" --output "$file.age" "$file"
        rm -f "$file"
        encrypted+=("$file.age")
    done
    files=("${encrypted[@]}")
fi

(cd "$backup_dir" && sha256sum "${files[@]##*/}") > "$prefix.sha256"

if [ "$retention_days" -gt 0 ]; then
    find "$backup_dir" -maxdepth 1 -type f -name 'verdictum-*' -mtime "+$retention_days" -print -delete \
        | sed 's/^/backup.sh: removed old backup /'
fi

echo "backup.sh: done"
for file in "${files[@]}" "$prefix.sha256"; do
    echo "  $file ($(wc -c < "$file" | tr -d ' ') bytes)"
done
