#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# Biblioteca local revisada y protegida, instalada junto a este script.
# shellcheck source=./comun.bash
source "$SCRIPT_DIR/comun.bash" "${1:?Indique archivo de variables absoluto}"

load_plan_hash
python3 "$CLI" verify \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" --journal "$JOURNAL" \
  --output "$REPORT_DIR/verify-$STAMP.json" \
  --progress-log "$REPORT_DIR/avance-verify-$STAMP.jsonl"
