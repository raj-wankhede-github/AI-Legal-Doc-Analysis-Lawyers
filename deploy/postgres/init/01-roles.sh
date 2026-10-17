#!/bin/sh
# Verdictum PostgreSQL bootstrap: runs ONCE, when the official postgres image initialises an empty data
# directory (files in /docker-entrypoint-initdb.d). Creates two roles besides the bootstrap superuser:
#
#   POSTGRES_OWNER_USER (default verdictum_owner)  owns the database and its tables; runs migrations.
#                                                   NOSUPERUSER, NOBYPASSRLS (FORCE RLS applies to it too).
#   POSTGRES_APP_USER   (default verdictum_app)    used by the API and the worker: LOGIN, NOSUPERUSER,
#                                                   NOBYPASSRLS, owns nothing; table grants come from the
#                                                   Alembic migration (DML only, audit_events SELECT/INSERT).
#
# Required environment: POSTGRES_OWNER_PASSWORD, POSTGRES_APP_PASSWORD (plus the image's POSTGRES_PASSWORD).
# Passwords are read by psql from the environment (\getenv), never placed on a command line.
# Re-running requires an empty data volume; to rotate a password later use ALTER ROLE ... PASSWORD.
#
# The entrypoint executes this file when it is executable and *sources* it otherwise, so all logic runs in
# a subshell: shell options and variables never leak into the entrypoint, and a failure still aborts init.
verdictum_create_roles() (
    set -eu

    fail() {
        echo "01-roles.sh: $*" >&2
        exit 1
    }

    valid_identifier() {
        case "$1" in
            '' | [!a-z_]* | *[!a-z0-9_]*) return 1 ;;
            public | none | pg_* | current_user | current_role | session_user | user) return 1 ;;
        esac
        [ "${#1}" -le 63 ]
    }

    DB_NAME="${POSTGRES_DB:-${POSTGRES_USER:-postgres}}"
    SUPERUSER="${POSTGRES_USER:-postgres}"
    OWNER_USER="${POSTGRES_OWNER_USER:-verdictum_owner}"
    APP_USER="${POSTGRES_APP_USER:-verdictum_app}"
    APP_CONNECTION_LIMIT="${POSTGRES_APP_CONNECTION_LIMIT:-80}"

    [ -n "${POSTGRES_OWNER_PASSWORD:-}" ] || fail "POSTGRES_OWNER_PASSWORD must be set"
    [ -n "${POSTGRES_APP_PASSWORD:-}" ] || fail "POSTGRES_APP_PASSWORD must be set"
    [ "${#POSTGRES_OWNER_PASSWORD}" -ge 16 ] || fail "POSTGRES_OWNER_PASSWORD must be at least 16 characters"
    [ "${#POSTGRES_APP_PASSWORD}" -ge 16 ] || fail "POSTGRES_APP_PASSWORD must be at least 16 characters"
    [ "$POSTGRES_OWNER_PASSWORD" != "$POSTGRES_APP_PASSWORD" ] || fail "owner and app passwords must differ"
    for name in "$DB_NAME" "$OWNER_USER" "$APP_USER"; do
        valid_identifier "$name" || fail "invalid identifier '$name' (lowercase letters, digits, underscore)"
    done
    [ "$OWNER_USER" != "$APP_USER" ] || fail "POSTGRES_OWNER_USER and POSTGRES_APP_USER must differ"
    [ "$OWNER_USER" != "$SUPERUSER" ] && [ "$APP_USER" != "$SUPERUSER" ] \
        || fail "the owner/app roles must not be the bootstrap superuser ($SUPERUSER)"
    case "$APP_CONNECTION_LIMIT" in
        '' | *[!0-9]*) fail "POSTGRES_APP_CONNECTION_LIMIT must be a number" ;;
    esac

    echo "01-roles.sh: creating roles $OWNER_USER (owner) and $APP_USER (application) for database $DB_NAME"

    psql --no-psqlrc -v ON_ERROR_STOP=1 --username "$SUPERUSER" --dbname "$DB_NAME" \
        --set=db_name="$DB_NAME" \
        --set=owner_user="$OWNER_USER" \
        --set=app_user="$APP_USER" \
        --set=app_connection_limit="$APP_CONNECTION_LIMIT" <<'SQL'
\getenv owner_password POSTGRES_OWNER_PASSWORD
\getenv app_password POSTGRES_APP_PASSWORD
SET password_encryption = 'scram-sha-256';

-- Schema owner: runs migrations, owns tables. Not a superuser and cannot bypass RLS.
CREATE ROLE :"owner_user" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
    PASSWORD :'owner_password';

-- Application role: DML only (granted per table by the migration), subject to RLS, owns nothing.
CREATE ROLE :"app_user" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS NOINHERIT
    CONNECTION LIMIT :app_connection_limit
    PASSWORD :'app_password';
-- Abort transactions left open by a crashed/stuck client so they cannot hold locks indefinitely.
ALTER ROLE :"app_user" SET idle_in_transaction_session_timeout = '5min';
ALTER ROLE :"app_user" SET search_path = public;

-- Database: owned by the owner role; nobody else may connect or create temp tables unless granted.
ALTER DATABASE :"db_name" OWNER TO :"owner_user";
REVOKE ALL ON DATABASE :"db_name" FROM PUBLIC;
GRANT CONNECT, TEMPORARY ON DATABASE :"db_name" TO :"owner_user";
GRANT CONNECT ON DATABASE :"db_name" TO :"app_user";

-- Schema: only the owner creates objects (PostgreSQL >= 15 already revokes CREATE from PUBLIC; be explicit).
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO :"owner_user";
GRANT USAGE ON SCHEMA public TO :"app_user";
SQL

    echo "01-roles.sh: done"
)

verdictum_create_roles
