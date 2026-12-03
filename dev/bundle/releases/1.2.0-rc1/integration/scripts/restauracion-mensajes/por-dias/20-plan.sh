#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# Biblioteca local revisada y protegida, instalada junto a este script.
# shellcheck source=./comun.bash
source "$SCRIPT_DIR/comun.bash" "${1:?Indique archivo de variables absoluto}"

load_plan_args
python3 "$CLI" plan \
  --backup-dir "$BACKUP_DIR" --source-backup-id "$BACKUP_ID" \
  "${PLAN_ARGS[@]}" --compatibility "$MATRIX" --work-root "$WORK_ROOT" \
  --output "$PLAN" --progress-log "$REPORT_DIR/avance-plan-$STAMP.jsonl"
