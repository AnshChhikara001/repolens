#!/bin/sh
# Copy the local index (Snapshots and Chunks with their embeddings) to another Postgres, so
# nothing is ingested again. Replaces the index that is there.
#
#   TARGET_DATABASE_URL=postgresql://... deploy/copy-index.sh
#
# Uses the Postgres tools in the docker compose container.
set -eu
: "${TARGET_DATABASE_URL:?set it to the database to copy to}"
export TARGET_DATABASE_URL
cd "$(dirname "$0")/.."

docker compose exec -T -e TARGET_DATABASE_URL postgres bash -euo pipefail -c '
target() { psql "$TARGET_DATABASE_URL" -qX -v ON_ERROR_STOP=1 "$@"; }
target -c "CREATE EXTENSION IF NOT EXISTS vector"
pg_dump -U repolens --clean --if-exists --no-owner --no-acl -t snapshots -t chunks repolens |
    target --single-transaction -o /dev/null
target -c "ANALYZE snapshots, chunks" \
    -c "SELECT snapshot_id, count(*) AS chunks FROM chunks
        GROUP BY snapshot_id ORDER BY snapshot_id"
'
