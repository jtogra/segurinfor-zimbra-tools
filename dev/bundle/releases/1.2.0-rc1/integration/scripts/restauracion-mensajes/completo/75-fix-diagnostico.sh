#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=./comun.bash
source "$SCRIPT_DIR/comun.bash" "${1:?Indique archivo de variables absoluto}"
[[ "$#" -eq 2 ]] || fail 'Indique únicamente la configuración y la cuenta destino del plan.'
load_plan_hash

python3 "$CLI" fix \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$PRECHECK" --journal "$JOURNAL" \
  --account "$2" --retry-policy skip --dry-run
