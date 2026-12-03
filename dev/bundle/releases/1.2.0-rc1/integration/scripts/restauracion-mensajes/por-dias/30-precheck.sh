#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# Biblioteca local revisada y protegida, instalada junto a este script.
# shellcheck source=./comun.bash
source "$SCRIPT_DIR/comun.bash" "${1:?Indique archivo de variables absoluto}"

load_plan_hash
: "${CHECKPOINT_ID:?Indique checkpoint real}" "${APPROVER:?Indique aprobador}" "${WINDOW_ID:?Indique ventana actual}"
python3 "$CLI" precheck \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --checkpoint-id "$CHECKPOINT_ID" --approver "$APPROVER" --window-id "$WINDOW_ID" \
  --compatibility "$MATRIX" --work-root "$WORK_ROOT" --output "$PRECHECK" \
  --progress-log "$REPORT_DIR/avance-precheck-$STAMP.jsonl"
