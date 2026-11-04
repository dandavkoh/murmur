#!/usr/bin/env bash
# Upload an audio file to Murmur, wait for the pipeline, print the protocol (docs/api.md).
#
#   MURMUR_URL=https://murmur.example.com MURMUR_TOKEN=mur_... scripts/upload.sh meeting.wav ["Title"]
#
# Needs: curl, jq. Self-signed certificate (CADDY_TLS=internal)? Add MURMUR_CURL_OPTS=-k
# or point it at the Caddy root CA: MURMUR_CURL_OPTS="--cacert murmur-root.crt".
set -euo pipefail

file="${1:?usage: upload.sh <audio-file> [title]}"
title="${2:-$(basename "$file")}"
: "${MURMUR_URL:?set MURMUR_URL, e.g. https://murmur.example.com}"
: "${MURMUR_TOKEN:?set MURMUR_TOKEN (Settings -> API tokens, or POST /api/me/tokens)}"
base="${MURMUR_URL%/}/api"
poll_seconds="${POLL_SECONDS:-10}"

case "${file##*.}" in
  wav) mime=audio/wav ;;
  mp3) mime=audio/mpeg ;;
  m4a) mime=audio/mp4 ;;
  mp4) mime=video/mp4 ;;
  ogg) mime=audio/ogg ;;
  flac) mime=audio/flac ;;
  webm) mime=audio/webm ;;
  *) echo "unknown extension, set the MIME type in this script" >&2; exit 2 ;;
esac

# shellcheck disable=SC2086  # MURMUR_CURL_OPTS is meant to word-split
api() { curl -sS --fail-with-body ${MURMUR_CURL_OPTS:-} -H "Authorization: Bearer $MURMUR_TOKEN" "$@"; }

id=$(api -H 'Content-Type: application/json' \
  -d "$(jq -n --arg t "$title" --arg m "$mime" '{source:"upload", title:$t, mime:$m}')" \
  "$base/meetings" | jq -r .id)
echo "meeting $id created" >&2

# One chunk (seq 0) is fine up to MAX_UPLOAD_MB; larger or flaky links send 5 MB slices
# (see docs/api.md, chunk protocol) and resume from GET .../parts/0 -> next_seq.
api -X PUT -H 'Content-Type: application/octet-stream' --data-binary "@$file" \
  "$base/meetings/$id/parts/0/chunks/0" >/dev/null
api -X POST "$base/meetings/$id/finish" >/dev/null
echo "uploaded, processing ..." >&2

while :; do
  m=$(api "$base/meetings/$id")
  status=$(jq -r .status <<<"$m")
  echo "  $status $(jq -r '.status_detail // ""' <<<"$m")" >&2
  case "$status" in
    done) break ;;
    failed) echo "failed: $(jq -r .error <<<"$m")" >&2; exit 1 ;;
  esac
  sleep "$poll_seconds"
done

api "$base/meetings/$id/summary"
echo "PDF: curl -H 'Authorization: Bearer ...' $base/meetings/$id/summary.pdf -o protocol.pdf" >&2
