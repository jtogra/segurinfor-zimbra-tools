#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# Biblioteca local revisada y protegida, instalada junto a este script.
# shellcheck source=./comun.bash
source "$SCRIPT_DIR/comun.bash" "${1:?Indique archivo de variables absoluto}"

# Los padres de RUN_DIR deben existir y estar protegidos; no usar mkdir -p.
# Falla si la operación ya existe. No repetir sobre una operación iniciada.
mkdir -m 0700 -- "$RUN_DIR" "$REPORT_DIR" "$WORK_ROOT"
