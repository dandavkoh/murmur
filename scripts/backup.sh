#!/usr/bin/env bash
# Backup of Murmur's data: consistent SQLite snapshot (.backup API, safe while the app runs)
# plus audio/ and pdf/ as one tar file on the host.
#
#   scripts/backup.sh [target-dir]        # default: ./backups
#   COMPOSE_FILES="-f compose.yaml -f compose.dev.yaml" scripts/backup.sh
#
# Restore: stop the app, extract the tar into the data volume (murmur.db, audio/, pdf/), start it.
set -euo pipefail

target="${1:-backups}"
stamp="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$target"
out="$target/murmur-$stamp.tar"

# shellcheck disable=SC2086  # COMPOSE_FILES is meant to word-split
compose() { docker compose ${COMPOSE_FILES:-} "$@"; }

# 1) consistent copy of the database next to the original (inside the container)
compose exec -T app python - <<'PY'
import sqlite3
from app.config import get_settings

path = get_settings().data_dir / "murmur.db"
src = sqlite3.connect(path)
dst = sqlite3.connect(path.with_name("murmur.backup.db"))
with dst:
    src.backup(dst)
dst.close()
src.close()
PY

# 2) stream a tar out of the container; the snapshot is stored as murmur.db
compose exec -T app sh -c '
    cd /data
    set -- murmur.backup.db
    for d in audio pdf; do [ -d "$d" ] && set -- "$@" "$d"; done
    tar -cf - --transform "s/^murmur\.backup\.db\$/murmur.db/" "$@"
' > "$out"

compose exec -T app rm -f /data/murmur.backup.db
echo "Backup written: $out ($(du -h "$out" | cut -f1))"
