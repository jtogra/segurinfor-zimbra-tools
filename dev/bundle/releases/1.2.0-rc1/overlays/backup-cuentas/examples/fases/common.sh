#!/usr/bin/env bash
# SPDX-License-Identifier: MPL-2.0
# Cargar solo configuración propia; no cargar archivos del backup.
set -Eeuo pipefail
umask 077
EXPECTED_USER=zimbra
if [[ "$(id -un)" != "$EXPECTED_USER" ]]; then
  printf 'Ejecutar como %s\n' "$EXPECTED_USER" >&2; exit 2
fi
: "${CONFIG_FILE:=/opt/backup_tools/configuracion/respaldo-cuentas/1.2.0-rc1/variables.sh}"
[[ "$CONFIG_FILE" == /opt/backup_tools/configuracion/* && -f "$CONFIG_FILE" && ! -L "$CONFIG_FILE" ]] || { printf 'Config no válida\n' >&2; exit 2; }
[[ "$(realpath -e -- "$CONFIG_FILE")" == "$CONFIG_FILE" ]] || { printf 'Config debe usar ruta canónica sin enlaces\n' >&2; exit 2; }
config_check="$CONFIG_FILE"
while [[ "$config_check" != / ]]; do
  config_owner="$(stat -c %u -- "$config_check")"
  config_mode="$(stat -c %a -- "$config_check")"
  if [[ "$config_owner" == 0 || "$config_owner" == "$(id -u)" ]] && (( (8#$config_mode & 022) == 0 )); then
    :
  else
    printf 'Config/ruta con escritura ajena\n' >&2; exit 2
  fi
  config_check="$(dirname -- "$config_check")"
done
config_file_mode="$(stat -c %a -- "$CONFIG_FILE")"
if [[ "$EXPECTED_USER" == root ]]; then
  (( (8#$config_file_mode & 077) == 0 )) || { printf 'Config restore debe ser privada0600\n' >&2; exit 2; }
else
  (( (8#$config_file_mode & 007) == 0 )) || { printf 'Config backup no debe ser legible por otros\n' >&2; exit 2; }
fi
# shellcheck source=/dev/null
source "$CONFIG_FILE"
RELEASE=/opt/backup_tools/versiones/1.2.0-rc1
CLI="$RELEASE/bin/szt-backup-cuentas"
[[ -f "$CLI" ]] || { printf 'Falta launcher del release\n' >&2; exit 2; }
actual_version="$(python3 "$CLI" --version)"
[[ "$actual_version" == 3.2.0 ]] || { printf 'Versión de motor inesperada\n' >&2; exit 2; }
require_value() {
  local variable="$1" value="${!1:-}"
  [[ -n "$value" && "$value" != *REEMPLAZAR* && "$value" != *EJEMPLO* ]] || { printf 'Configurar %s antes de ejecutar\n' "$variable" >&2; exit 2; }
}
require_go() {
  [[ "${CONFIRM_EXECUTION:-NO}" == SI ]] || { printf 'Revise alcance/checkpoint y habilite CONFIRM_EXECUTION=SI para esta ejecución\n' >&2; exit 2; }
}

# Usa el mismo contrato de captura en preflight, respaldo y reanudación.
load_capture_args() {
  CAPTURE_ARGS=(--expected-zimbra-series "$EXPECTED_SERIES" --backup-root "$BACKUP_ROOT" --gpg-recipient "$GPG_RECIPIENT")
  case "${INCLUDE_PASSWORD_HASHES:-0}" in
    0) ;;
    1) CAPTURE_ARGS+=(--include-password-hashes) ;;
    *) printf 'INCLUDE_PASSWORD_HASHES debe ser 0 o 1.\n' >&2; exit 2 ;;
  esac
}
