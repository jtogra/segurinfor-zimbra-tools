#!/usr/bin/env bash
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA; país: Ecuador
# SPDX-License-Identifier: MPL-2.0
# ==============================================================================
# Punto de entrada exclusivo para Zimbra OSE/FOSS 10.1.x.
#
# Delega en el motor V3 común y fija el gate de versión. Si el servidor ejecuta
# Zimbra 8.8.x, Network Edition u otra rama, el preflight termina sin respaldar.
# ==============================================================================

set -Eeuo pipefail
IFS=$'\n\t'

# Resuelve el motor junto a este archivo para que la ejecución no dependa del
# directorio de trabajo ni de rutas relativas proporcionadas por el operador.
SCRIPT_DIR="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly SCRIPT_DIR
readonly BACKUP_ENGINE="${SCRIPT_DIR}/BackupCuentasZimbra-v3.bash"

[[ -r "${BACKUP_ENGINE}" ]] || {
    printf 'ERROR: no se encuentra el motor de backup: %s\n' "${BACKUP_ENGINE}" >&2
    exit 1
}

exec /usr/bin/env bash "${BACKUP_ENGINE}" --expected-zimbra-series 10.1 "$@"
