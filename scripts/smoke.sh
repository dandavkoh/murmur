#!/usr/bin/env bash
# Smoke test of a running stack: login -> upload tts_meeting.ogg -> wait for "done"
# -> check summary and PDF -> delete the meeting. Needs a working login
# (an AUTH_MODE=dev user or a real AD account).
#
#   SMOKE_USER=alice SMOKE_PASSWORD=alice MURMUR_URL=https://murmur.example.com \
#     MURMUR_CURL_OPTS="--cacert murmur-root.crt" scripts/smoke.sh
#
# Needs: curl, jq. Exit code 0 = green.
set -euo pipefail

: "${SMOKE_USER:?set SMOKE_USER (e.g. a DEV_USERS entry)}"
: "${SMOKE_PASSWORD:?set SMOKE_PASSWORD}"
base="${MURMUR_URL:-https://localhost}"
base="${base%/}/api"
# Real speech is required: the real WLK rejects sample_speech.wav (a synthetic tone) as "no speech".
sample="${SMOKE_FILE:-$(dirname "$0")/../backend/tests/fixtures/tts_meeting.ogg}"
mime="${SMOKE_MIME:-audio/ogg}"
timeout_seconds="${SMOKE_TIMEOUT:-900}"
jar=$(mktemp)
pdf=$(mktemp)
trap 'rm -f "$jar" "$pdf"' EXIT

fail() { echo "SMOKE FAILED: $*" >&2; exit 1; }
# shellcheck disable=SC2086  # MURMUR_CURL_OPTS is meant to word-split
api() { curl -sS --fail-with-body ${MURMUR_CURL_OPTS:-} -b "$jar" -c "$jar" "$@"; }

jq -n --arg u "$SMOKE_USER" --arg p "$SMOKE_PASSWORD" '{username:$u, password:$p}' \
  | api -H 'Content-Type: application/json' -d @- "$base/auth/login" >/dev/null \
  || fail "login"
echo "login ok" >&2

id=$(api -H 'Content-Type: application/json' \
  -d "$(jq -n --arg m "$mime" '{source:"upload", title:"Smoke test", mime:$m}')" \
  "$base/meetings" | jq -r .id)
api -X PUT -H 'Content-Type: application/octet-stream' --data-binary "@$sample" \
  "$base/meetings/$id/parts/0/chunks/0" >/dev/null
api -X POST "$base/meetings/$id/finish" >/dev/null
echo "meeting $id uploaded" >&2

deadline=$((SECONDS + timeout_seconds))
while :; do
  m=$(api "$base/meetings/$id")
  status=$(jq -r .status <<<"$m")
  case "$status" in
    done) break ;;
    failed) fail "pipeline: $(jq -r .error <<<"$m")" ;;
  esac
  ((SECONDS < deadline)) || fail "still '$status' after ${timeout_seconds}s"
  sleep 5
done
echo "pipeline done" >&2

summary=$(api "$base/meetings/$id/summary" | jq -r .content.summary)
[[ -n "$summary" ]] || fail "empty summary"
api "$base/meetings/$id/summary.pdf" -o "$pdf"
[[ "$(head -c 5 "$pdf")" == "%PDF-" ]] || fail "summary.pdf is not a PDF"

api -X DELETE "$base/meetings/$id" >/dev/null
echo "SMOKE OK: summary ${#summary} chars, PDF $(wc -c <"$pdf") bytes" >&2
