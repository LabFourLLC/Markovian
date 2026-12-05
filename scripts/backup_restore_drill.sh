#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

tmpdir=$(mktemp -d)
temp_db="cc_restore_$$"
cleanup() {
  docker compose exec -T -e TEMP_DB="$temp_db" postgres \
    sh -c 'psql -q -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS \"$TEMP_DB\""' \
    >/dev/null 2>&1 || true
  rm -rf "$tmpdir"
}
trap cleanup EXIT

echo "Creating PostgreSQL backup…"
docker compose exec -T postgres \
  sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$tmpdir/backup.sql"
test -s "$tmpdir/backup.sql"

echo "Restoring into temporary database ${temp_db}..."
docker compose exec -T -e TEMP_DB="$temp_db" postgres \
  sh -c 'psql -q -U "$POSTGRES_USER" -d postgres -c "CREATE DATABASE \"$TEMP_DB\""' >/dev/null
cat "$tmpdir/backup.sql" | docker compose exec -T -e TEMP_DB="$temp_db" postgres \
  sh -c 'psql -q -U "$POSTGRES_USER" -d "$TEMP_DB"' >/dev/null

for table in projects agent_runs external_pull_requests run_usage_events; do
  original=$(docker compose exec -T postgres \
    sh -c "psql -At -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -c 'SELECT count(*) FROM $table'")
  restored=$(docker compose exec -T -e TEMP_DB="$temp_db" postgres \
    sh -c "psql -At -U \"\$POSTGRES_USER\" -d \"\$TEMP_DB\" -c 'SELECT count(*) FROM $table'")
  if [ "$original" != "$restored" ]; then
    echo "Restore verification failed for $table: $original != $restored" >&2
    exit 1
  fi
  echo "$table: $restored rows"
done

revision=$(docker compose exec -T -e TEMP_DB="$temp_db" postgres \
  sh -c 'psql -At -U "$POSTGRES_USER" -d "$TEMP_DB" -c "SELECT version_num FROM alembic_version"')
echo "restored migration: $revision"
echo "Backup/restore drill passed"
