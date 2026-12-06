#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
: "${FX_OFFSITE_REMOTE:?Set FX_OFFSITE_REMOTE to an rclone remote path; credentials stay in host rclone config}"
[[ "$FX_OFFSITE_REMOTE" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9._/-]+$ ]] || { echo 'invalid offsite remote target' >&2; exit 2; }
[[ "$FX_OFFSITE_REMOTE" != *..* ]] || { echo 'invalid offsite remote target' >&2; exit 2; }
COMPOSE=(docker compose -f docker-compose.cloud.yml)
# Create a consistent SQLite online backup inside the app container's persistent backup volume.
"${COMPOSE[@]}" exec -T fx-app python scripts/cloud_backup_retention.py /var/lib/fxapp-backups --keep 14
LATEST="$("${COMPOSE[@]}" exec -T fx-app sh -lc 'ls -1t /var/lib/fxapp-backups/fx-app-*.sqlite3 | head -n 1' | tr -d '\r')"
[[ -n "$LATEST" ]] || { echo 'no verified local backup found' >&2; exit 3; }
NAME="${LATEST##*/}"
[[ "$NAME" =~ ^fx-app-[0-9]{8}T[0-9]{6}Z\.sqlite3$ ]] || { echo 'unexpected backup name' >&2; exit 4; }
# rclone runs in an isolated one-shot container; its config is mounted read-only from host.
"${COMPOSE[@]}" --profile backup run --rm backup-runner copyto "/backups/$NAME" "$FX_OFFSITE_REMOTE/$NAME"
"${COMPOSE[@]}" --profile backup run --rm backup-runner copyto "/backups/$NAME.manifest.json" "$FX_OFFSITE_REMOTE/$NAME.manifest.json"
"${COMPOSE[@]}" --profile backup run --rm backup-runner check --download "/backups/$NAME" "$FX_OFFSITE_REMOTE" --include "$NAME"
"${COMPOSE[@]}" --profile backup run --rm backup-runner cat "$FX_OFFSITE_REMOTE/$NAME.manifest.json" >/dev/null
"${COMPOSE[@]}" exec -T fx-app python scripts/cloud_offsite_receipt.py backup "/var/lib/fxapp-backups/$NAME" "/var/lib/fxapp-backups/$NAME.offsite-backup.json"
printf 'OFFSITE_BACKUP_VERIFIED %s\n' "$NAME"
