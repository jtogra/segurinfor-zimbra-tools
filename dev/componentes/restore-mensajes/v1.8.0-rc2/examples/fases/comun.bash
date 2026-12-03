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
[[ -f "$CLI" && -f "$MATRIX" ]] || fail 'Motor o matriz ausentes.'
[[ "$(python3 "$CLI" --version)" == '1.8.0-rc2' ]] || fail 'Versión del motor distinta de 1.8.0-rc2.'
# Los scripts de fase utilizan esta marca al construir sus rutas de salida.
# shellcheck disable=SC2034
STAMP="$(date -u +%Y%m%dT%H%M%S)-$$"
load_plan_hash() {
  PLAN_HASH="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["plan_sha256"])' "$PLAN")"
  [[ "$PLAN_HASH" =~ ^[0-9a-f]{64}$ ]] || fail 'Hash de plan inválido.'
}
