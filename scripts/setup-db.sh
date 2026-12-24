#!/usr/bin/env bash
set -euo pipefail

# Creates the local demo role and databases when PostgreSQL is already installed.
# Safe to re-run. Uses peer auth as the local postgres superuser when available.

DB_USER="${DB_USER:-wms}"
DB_PASSWORD="${DB_PASSWORD:-wms}"
DB_NAME="${DB_NAME:-warehouse}"
TEST_DB_NAME="${TEST_DB_NAME:-warehouse_test}"

if command -v pg_isready >/dev/null 2>&1; then
  if ! pg_isready -q; then
    if command -v pg_ctlcluster >/dev/null 2>&1; then
      sudo pg_ctlcluster 16 main start || true
    fi
  fi
fi

run_psql() {
  if sudo -n -u postgres psql -c 'SELECT 1' >/dev/null 2>&1; then
    sudo -u postgres psql -v ON_ERROR_STOP=1 "$@"
  else
    psql -v ON_ERROR_STOP=1 "$@"
  fi
}

run_psql -c "DO \$\$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '${DB_USER}') THEN
    CREATE ROLE ${DB_USER} LOGIN PASSWORD '${DB_PASSWORD}';
  END IF;
END \$\$;"

run_psql -c "SELECT 'CREATE DATABASE ${DB_NAME} OWNER ${DB_USER}' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${DB_NAME}')\gexec"
run_psql -c "SELECT 'CREATE DATABASE ${TEST_DB_NAME} OWNER ${DB_USER}' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${TEST_DB_NAME}')\gexec"
run_psql -c "ALTER ROLE ${DB_USER} WITH LOGIN PASSWORD '${DB_PASSWORD}';"
run_psql -c "GRANT ALL PRIVILEGES ON DATABASE ${DB_NAME} TO ${DB_USER};"
run_psql -c "GRANT ALL PRIVILEGES ON DATABASE ${TEST_DB_NAME} TO ${DB_USER};"

echo "PostgreSQL databases ${DB_NAME} and ${TEST_DB_NAME} are ready."
