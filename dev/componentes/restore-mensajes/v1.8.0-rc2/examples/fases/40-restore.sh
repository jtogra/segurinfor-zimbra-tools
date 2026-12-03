#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# Biblioteca local revisada y protegida, instalada junto a este script.
# shellcheck source=./comun.bash
source "$SCRIPT_DIR/comun.bash" "${1:?Indique archivo de variables absoluto}"

load_plan_hash
# No automatizar la frase de confirmación: revisar el resumen del motor.
python3 "$CLI" restore \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$PRECHECK" --journal "$JOURNAL" \
  --progress-log "$REPORT_DIR/avance-restore-$STAMP.jsonl"
