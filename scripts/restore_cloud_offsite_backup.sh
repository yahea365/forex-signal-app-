#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
: "${FX_OFFSITE_REMOTE:?Set FX_OFFSITE_REMOTE to the configured rclone remote root}"
: "${FX_BACKUP_NAME:?Set FX_BACKUP_NAME to an exact fx-app-YYYYMMDDTHHMMSSZ.sqlite3 name}"
[[ "$FX_BACKUP_NAME" =~ ^fx-app-[0-9]{8}T[0-9]{6}Z\.sqlite3$ ]] || { echo 'invalid backup name' >&2; exit 2; }
[[ "$FX_OFFSITE_REMOTE" =~ ^[A-Za-z0-9][A-Za-z0-9_-]*:[A-Za-z0-9._/-]+$ ]] || { echo 'invalid offsite remote target' >&2; exit 2; }
[[ "$FX_OFFSITE_REMOTE" != *..* ]] || { echo 'invalid offsite remote target' >&2; exit 2; }
COMPOSE=(docker compose -f docker-compose.cloud.yml)
DEST="/backups/restore-drill-$FX_BACKUP_NAME"
"${COMPOSE[@]}" --profile restore run --rm restore-runner copyto "$FX_OFFSITE_REMOTE/$FX_BACKUP_NAME" "$DEST/$FX_BACKUP_NAME"
"${COMPOSE[@]}" --profile restore run --rm restore-runner copyto "$FX_OFFSITE_REMOTE/$FX_BACKUP_NAME.manifest.json" "$DEST/$FX_BACKUP_NAME.manifest.json"
# Verify the restored copy inside the app image. This does not overwrite the live DB.
"${COMPOSE[@]}" exec -T fx-app python scripts/cloud_backup_manifest.py "$DEST/$FX_BACKUP_NAME" --verify
"${COMPOSE[@]}" exec -T fx-app python scripts/cloud_db_backup.py "$DEST/$FX_BACKUP_NAME" --verify
"${COMPOSE[@]}" exec -T fx-app python scripts/cloud_offsite_receipt.py restore "$DEST/$FX_BACKUP_NAME" "$DEST/$FX_BACKUP_NAME.offsite-restore.json"
printf 'OFFSITE_RESTORE_VERIFIED %s (isolated copy; production database untouched)\n' "$FX_BACKUP_NAME"
