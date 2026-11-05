#!/usr/bin/env bash
# Create N empty test meetings for the dev user (AUTH_MODE=dev) to exercise the meeting list.
#
#   MURMUR_URL=http://localhost:8001 [MURMUR_PASSWORD=alice] scripts/seed-meetings.sh [count] [user]
#
# Dev only: the default user/password are the AUTH_MODE=dev test account. The password comes from
# the environment, never from an argument (it would show up in `ps` and shell history).
# Meetings are created without audio. Needs: curl, jq.
set -euo pipefail

count="${1:-220}"
user="${2:-alice}"
pass="${MURMUR_PASSWORD:-alice}"
base="${MURMUR_URL:-http://localhost:8000}/api"
jar="$(mktemp)"
trap 'rm -f "$jar"' EXIT

curl -sS --fail-with-body -c "$jar" -H 'Content-Type: application/json' \
  -d "$(jq -n --arg u "$user" --arg p "$pass" '{username:$u, password:$p}')" \
  "$base/auth/login" >/dev/null

for i in $(seq 1 "$count"); do
  curl -sS --fail-with-body -b "$jar" -H 'Content-Type: application/json' \
    -d "$(jq -n --arg t "Test meeting $i" '{source:"upload", title:$t, mime:"audio/wav"}')" \
    "$base/meetings" >/dev/null
done
echo "created $count meetings for $user" >&2
