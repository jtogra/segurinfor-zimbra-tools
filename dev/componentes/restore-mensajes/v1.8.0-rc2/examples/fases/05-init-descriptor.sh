#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# shellcheck source=./comun.bash
source "$SCRIPT_DIR/comun.bash" "${1:?Indique archivo de variables absoluto}"
[[ "$#" -eq 2 ]] || fail 'Indique configuración y ruta absoluta del nuevo descriptor.'
descriptor="$2"
[[ "$descriptor" == /*/operation.json ]] || fail 'Indique una ruta absoluta terminada en operation.json.'
[[ "${descriptor%/*}" != "$RUN_DIR" ]] || fail 'Use una raíz independiente del flujo explícito.'

python3 "$CLI" init --operation "$descriptor" \
  --backup-dir "$BACKUP_DIR" --source-backup-id "$BACKUP_ID" --compatibility "$MATRIX"
