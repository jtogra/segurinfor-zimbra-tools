#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Ejecutar una fase de la CLI con un descriptor ya inicializado.
set -Eeuo pipefail
umask 077
[[ "$#" -eq 4 ]] || { printf 'Uso: %s completo|por-dias VARIABLES DESCRIPTOR FASE\n' "$0" >&2; exit 2; }
case "$1" in
  completo|por-dias) scope="$1" ;;
  *) printf 'Alcance de ejemplo inválido.\n' >&2; exit 2 ;;
esac
PHASE_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# Ambas bibliotecas definen el mismo contrato.
# shellcheck source=completo/comun.bash
source "$PHASE_DIR/$scope/comun.bash" "$2"
descriptor="$3"
[[ "$descriptor" == /*/operation.json && "${descriptor%/*}" != "$RUN_DIR" ]] ||
  fail 'Use un descriptor absoluto de una raíz distinta del flujo explícito.'
[[ "$scope:${MESSAGE_SCOPE:-}" == completo:full || "$scope:${MESSAGE_SCOPE:-}" == por-dias:last-n-days ]] ||
  fail 'El alcance de variables no corresponde a la familia de ejemplos.'

phase="$4"
args=()
case "$phase" in
  plan)
    load_plan_args
    args=("${PLAN_ARGS[@]}") ;;
  precheck)
    : "${CHECKPOINT_ID:?Indique checkpoint}" "${APPROVER:?Indique aprobador}" "${WINDOW_ID:?Indique ventana}"
    args=(--checkpoint-id "$CHECKPOINT_ID" --approver "$APPROVER" --window-id "$WINDOW_ID") ;;
  rollback-plan)
    : "${CHECKPOINT_ID:?Indique checkpoint}"
    args=(--checkpoint-id "$CHECKPOINT_ID") ;;
  inspect|restore|verify|reconcile|status|resume) ;;
  *) fail 'Fase de descriptor no admitida.' ;;
esac
# La confirmación de restore y resume se solicita en la CLI del motor.
python3 "$CLI" "$phase" --operation "$descriptor" "${args[@]}"
