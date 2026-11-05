#!/usr/bin/env bash
# Restore a tar written by scripts/backup.sh into the data volume. REPLACES murmur.db, audio/ and pdf/.
#
#   scripts/restore.sh backups/murmur-20261105-213821.tar
#   COMPOSE_FILES="-f compose.yaml -f compose.dev.yaml" scripts/restore.sh <tar>
#
# Works on an existing installation and on a fresh host (the volume is created if missing).
set -euo pipefail

tar_file="${1:?usage: restore.sh <backup.tar>}"
[ -f "$tar_file" ] || { echo "not found: $tar_file" >&2; exit 1; }

# shellcheck disable=SC2086  # COMPOSE_FILES is meant to word-split
compose() { docker compose ${COMPOSE_FILES:-} "$@"; }

compose stop app
# Runs as the image user (uid 10001), so restored files get the right owner. Stale WAL/SHM files
# of the old database must go, SQLite would otherwise replay them onto the restored one.
compose run --rm --no-deps -T --entrypoint sh app -c '
    cd /data
    rm -rf murmur.db murmur.db-wal murmur.db-shm audio pdf
    tar -xf -
' < "$tar_file"
compose up -d app
echo "Restored $tar_file"
