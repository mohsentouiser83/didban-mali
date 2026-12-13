#!/bin/sh
# Runs once when the database volume is first initialized.
# Creates the restricted application role and the isolated test database.
set -eu

: "${DIDBAN_APP_DB_PASSWORD:?DIDBAN_APP_DB_PASSWORD is required}"

psql -v ON_ERROR_STOP=1 -v app_value="$DIDBAN_APP_DB_PASSWORD" \
  --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
CREATE ROLE didban_app LOGIN PASSWORD :'app_value' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION NOBYPASSRLS;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE DATABASE didban_test;
SQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname didban_test <<'SQL'
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
