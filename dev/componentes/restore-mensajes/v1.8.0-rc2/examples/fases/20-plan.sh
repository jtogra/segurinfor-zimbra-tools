#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# Biblioteca local revisada y protegida, instalada junto a este script.
# shellcheck source=./comun.bash
source "$SCRIPT_DIR/comun.bash" "${1:?Indique archivo de variables absoluto}"

[[ "${ENVIRONMENT:-}" == lab ]] || fail 'Esta versión solo admite lab; no reclasificar producción.'
case "${SELECTOR:-}" in
  domain|account|accounts-file|account-map-file) selector=("--$SELECTOR" "$SELECTION") ;;
  *) fail 'Selector inválido.' ;;
esac
case "${MESSAGE_SCOPE:-}" in
  full) scope=(--messages full) ;;
  last-n-days)
    [[ "${DAYS:-}" =~ ^[1-9][0-9]*$ ]] || fail 'DAYS debe ser positivo.'
    scope=(--messages last-n-days --days "$DAYS") ;;
  *) fail 'MESSAGE_SCOPE debe ser full o last-n-days.' ;;
esac
[[ "${MAX_CHANGES:-}" =~ ^[1-9][0-9]*$ ]] || fail 'MAX_CHANGES debe ser positivo.'
exceptions=()
case "${ACCEPT_UNSIGNED_LAB:-0}" in
  0) ;; 1) exceptions+=(--accept-unsigned-backup-lab) ;; *) fail 'Excepción unsigned debe ser 0 o 1.' ;;
esac
case "${EXPERIMENTAL_MIGRATION_LAB:-0}" in
  0) ;; 1) exceptions+=(--experimental-migration-lab) ;; *) fail 'Excepción experimental debe ser 0 o 1.' ;;
esac
python3 "$CLI" plan \
  --backup-dir "$BACKUP_DIR" --source-backup-id "$BACKUP_ID" \
  "${selector[@]}" "${scope[@]}" --components none \
  --environment "$ENVIRONMENT" --max-changes "$MAX_CHANGES" \
  "${exceptions[@]}" --compatibility "$MATRIX" --work-root "$WORK_ROOT" \
  --output "$PLAN" --progress-log "$REPORT_DIR/avance-plan-$STAMP.jsonl"
