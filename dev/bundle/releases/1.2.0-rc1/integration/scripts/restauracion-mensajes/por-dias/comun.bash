#!/usr/bin/env bash
# Biblioteca de ejemplos; cargar únicamente desde scripts locales revisados.
set -Eeuo pipefail
IFS=$'\n\t'
umask 077

fail() { printf '%s\n' "$1" >&2; exit 2; }
[[ "$EUID" -eq 0 ]] || fail 'Ejecutar como root en Ubuntu.'
for dependency in python3 stat dirname date; do
  command -v "$dependency" >/dev/null || fail 'Falta una dependencia requerida.'
done
CONFIG="${1:?Indique la ruta absoluta del archivo de variables revisado}"
[[ "$CONFIG" == /* && -f "$CONFIG" && ! -L "$CONFIG" ]] || fail 'Configuración absoluta regular requerida.'
[[ "$(stat -c '%u:%a' -- "$CONFIG")" == '0:600' ]] || fail 'Configuración requiere root y modo 0600.'
# Revisar todos los padres: sin enlaces, root y sin escritura de grupo/otros.
parent="$(dirname -- "$CONFIG")"
[[ "$(stat -c '%a' -- "$parent")" == '700' ]] || fail 'Directorio de configuración requiere 0700.'
while :; do
  [[ -d "$parent" && ! -L "$parent" ]] || fail 'Padre inválido o enlace en configuración.'
  [[ "$(stat -c '%u' -- "$parent")" == 0 ]] || fail 'Padres deben pertenecer a root.'
  mode="$(stat -c '%a' -- "$parent")"
  (( (8#$mode & 8#022) == 0 )) || fail 'Padre escribible por grupo/otros.'
  [[ "$parent" == / ]] && break
  parent="$(dirname -- "$parent")"
done
# Solo un archivo LOCAL revisado; los permisos no prueban que su contenido sea seguro.
# shellcheck disable=SC1090
source "$CONFIG"
for name in CLI MATRIX BACKUP_DIR BACKUP_ID RUN_DIR REPORT_DIR WORK_ROOT PLAN PRECHECK JOURNAL; do
  [[ -n "${!name:-}" ]] || fail "Falta variable $name."
done
for name in CLI MATRIX BACKUP_DIR RUN_DIR REPORT_DIR WORK_ROOT PLAN PRECHECK JOURNAL; do
  [[ "${!name}" == /* ]] || fail "Ruta absoluta requerida en $name."
done
[[ "$REPORT_DIR" == "$RUN_DIR/informes" && "$WORK_ROOT" == "$RUN_DIR/trabajo" ]] || fail 'Rutas ajenas a RUN_DIR.'
[[ "$PLAN" == "$REPORT_DIR/plan.json" && "$JOURNAL" == "$WORK_ROOT/mensajes.jsonl" ]] || fail 'Plan/journal ajenos a operación.'
[[ "$(dirname -- "$PRECHECK")" == "$REPORT_DIR" ]] || fail 'Precheck ajeno a informes.'
[[ "$CLI" == /opt/backup_tools/versiones/1.2.0-rc1/bin/szt-restore-buzones ]] || fail 'Use el launcher del bundle 1.2.0-rc1.'
[[ -f "$CLI" && -f "$MATRIX" ]] || fail 'Motor o matriz ausentes.'
[[ "$(python3 "$CLI" --version)" == '1.8.0-rc2' ]] || fail 'Versión del motor distinta de 1.8.0-rc2.'
# shellcheck disable=SC2034 # Lo usan los scripts de fase.
STAMP="$(date -u +%Y%m%dT%H%M%S)-$$"
load_plan_hash() {
  PLAN_HASH="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["plan_sha256"])' "$PLAN")"
  [[ "$PLAN_HASH" =~ ^[0-9a-f]{64}$ ]] || fail 'Hash de plan inválido.'
}

# Prepara los argumentos de planificación a partir de variables revisadas.
load_plan_args() {
  [[ "${ENVIRONMENT:-}" == lab ]] || fail 'Esta versión solo admite lab; no reclasificar producción.'
  case "${SELECTOR:-}" in
    domain|account|accounts-file|account-map-file) PLAN_ARGS=("--$SELECTOR" "$SELECTION") ;;
    *) fail 'Selector inválido.' ;;
  esac
  case "${MESSAGE_SCOPE:-}" in
    full) PLAN_ARGS+=(--messages full) ;;
    last-n-days)
      [[ "${DAYS:-}" =~ ^[1-9][0-9]*$ ]] || fail 'DAYS debe ser positivo.'
      PLAN_ARGS+=(--messages last-n-days --days "$DAYS") ;;
    *) fail 'MESSAGE_SCOPE debe ser full o last-n-days.' ;;
  esac
  [[ "${MAX_CHANGES:-}" =~ ^[1-9][0-9]*$ ]] || fail 'MAX_CHANGES debe ser positivo.'
  case "${ACCEPT_UNSIGNED_LAB:-0}" in
    0) ;; 1) PLAN_ARGS+=(--accept-unsigned-backup-lab) ;; *) fail 'Excepción unsigned debe ser 0 o 1.' ;;
  esac
  case "${EXPERIMENTAL_MIGRATION_LAB:-0}" in
    0) ;; 1) PLAN_ARGS+=(--experimental-migration-lab) ;; *) fail 'Excepción experimental debe ser 0 o 1.' ;;
  esac
  PLAN_ARGS+=(--components none --environment "$ENVIRONMENT" --max-changes "$MAX_CHANGES")
}
