#!/usr/bin/env bash
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA; país: Ecuador
# SPDX-License-Identifier: MPL-2.0
# ==============================================================================
# BackupCuentasZimbra-v3.bash
#
# Exporta de forma lógica y verificable la configuración y los metadatos de
# Zimbra OSE 8.8.x o 10.1.x. No exporta mensajes, blobs, índices ni bases de
# datos de buzones y, por tanto, no constituye por sí solo un backup completo.
# ==============================================================================

set -Eeuo pipefail
IFS=$'\n\t'
umask 077

readonly SCRIPT_NAME="${0##*/}"
readonly SCRIPT_VERSION="3.2.0"
readonly ARCHIVE_PERMISSIONS_POLICY="root-root-private-v1"
readonly ZIMBRA_BIN="/opt/zimbra/bin"
readonly ZMPROV="${ZIMBRA_BIN}/zmprov"
readonly ZMCONTROL="${ZIMBRA_BIN}/zmcontrol"
readonly ZMLOCALCONFIG="${ZIMBRA_BIN}/zmlocalconfig"
readonly ZMZIMLETCTL="${ZIMBRA_BIN}/zmzimletctl"

BACKUP_ROOT="/opt/backup_tools/datos/configuracion"
WORK_ROOT="/opt/backup_tools/trabajo/backup"
LOCK_ROOT="/opt/backup_tools/locks/backup"
LOG_ROOT="/opt/backup_tools/logs/backup"
JOBS=2
MIN_FREE_MIB=1024
COMMAND_TIMEOUT_SECONDS=120
INCLUDE_PASSWORD_HASHES=0
INCLUDE_SYSTEM_CONFIG=0
ALLOW_PLAINTEXT=0
ACCEPT_PLAINTEXT_PASSWORD_HASH_RISK=0
DRY_RUN=0
REQUIRE_MOUNTPOINT=0
GPG_RECIPIENT=""
EXPECTED_ZIMBRA_SERIES="auto"
EXPECTED_SERIES_OPTION_SEEN=0
DETECTED_ZIMBRA_SERIES=""
BACKUP_PROFILE="auto"

RESUME_ID=""
ATTEMPT=0
CHECKPOINT_DIR=""
FINAL_ARCHIVE=""
PUBLISH_PART=""
readonly ACCOUNT_FILES=(account.attrs identities.attrs signatures.attrs data-sources.attrs memberships.txt)

BACKUP_ID=""
STAGING_PARENT=""
STAGING_DIR=""
LOG_FILE=""
OPERATION_LOG_FILE=""
ISSUES_FILE=""
SENSITIVE_DIR=""
BACKUP_STARTED_UTC=""
ZIMBRA_VERSION=""
UBUNTU_VERSION=""
HOST_FQDN=""
RUN_PREPARED=0
RUN_PUBLISHED=0
LOG_FROZEN=0
PROGRESS_LINE_ACTIVE=0
PROGRESS_LAST_PERCENT=-1
BATCH_SUCCESSFUL=0
BATCH_FAILED=0
readonly TOTAL_PHASES=12

# Muestra el contrato de uso y las opciones que cambian el alcance o la
# protección del respaldo.
usage() {
    cat <<'EOF'
Uso:
  BackupCuentasZimbra-v3.bash [opciones]

Usuario obligatorio: zimbra. No ejecutar como root.
Ejemplo: bash BackupCuentasZimbra-10-v3.bash --dry-run --gpg-recipient ID
Seleccione la entrada -8- para 8.8.x o -10- para 10.1.x.

Opciones:
  --backup-root RUTA          Destino del respaldo (predeterminado: /opt/backup_tools/datos/configuracion).
  --work-root RUTA            Staging privado (predeterminado: /opt/backup_tools/trabajo/backup).
  --lock-root RUTA            Bloqueo (predeterminado: /opt/backup_tools/locks/backup).
  --log-root RUTA             Log operativo (predeterminado: /opt/backup_tools/logs/backup).
  --jobs N                    Exportaciones de cuentas simultáneas, 1-16 (predeterminado: 2).
  --min-free-mib N            Espacio libre mínimo exigido en MiB (predeterminado: 1024).
  --command-timeout SEGUNDOS  Límite por consulta Zimbra, 10-1800 (predeterminado: 120).
  --gpg-recipient ID          Cifra el archivo completo para esta clave pública GPG.
  --allow-plaintext           Autoriza explícitamente generar un .tar.gz sin cifrar.
  --include-password-hashes   Incluye el userPassword actual; no incluye el historial.
                              Sin GPG requiere
                              también las dos autorizaciones explícitas indicadas abajo.
  --accept-plaintext-password-hash-risk
                              Confirma que el operador acepta exponer hashes reutilizables
                              dentro del .tar.gz sin cifrar. No sustituye --allow-plaintext.
  --include-system-config     Incluye archivos legibles de una lista permitida de /etc;
                              exige cifrado GPG y nunca utiliza sudo automáticamente.
  --require-mountpoint        Exige que --backup-root sea un punto de montaje activo.
  --resume ID                 Reanuda un respaldo v3.2.0 con las opciones originales.
  --dry-run                   Valida entorno y muestra el plan sin crear archivos.
  -h, --help                  Muestra esta ayuda.

Por seguridad, una ejecución real exige --gpg-recipient o --allow-plaintext.
El TAR declara UID/GID 0:0 y permisos privados; extraer como root en destino.
EOF
    if [[ "${EXPECTED_ZIMBRA_SERIES}" != "auto" ]]; then
        printf '\nPerfil fijado: Zimbra %s.x OSE/FOSS.\n' "${EXPECTED_ZIMBRA_SERIES}"
    fi
}

# Cierra la barra interactiva antes de imprimir otra línea. De esta forma los
# mensajes de error o cambio de fase no quedan mezclados con el porcentaje.
finish_progress_line() {
    if ((PROGRESS_LINE_ACTIVE == 1)); then
        printf '\n' >&2
        PROGRESS_LINE_ACTIVE=0
    fi
}

# Presenta el avance general por fases y lo conserva en la bitácora cuando el
# staging ya existe. No muestra nombres de cuentas ni valores sensibles.
show_phase_progress() {
    local phase_number="$1"
    local description="$2"
    finish_progress_line
    log_msg "PROGRESO" "Fase ${phase_number}/${TOTAL_PHASES}: ${description}"
}

# Muestra el avance de cuentas como barra actualizable en una terminal y como
# hitos de 5 % en ejecuciones no interactivas, adecuadas para cron y logs.
show_account_progress() {
    local completed="$1"
    local total="$2"
    local successful="$3"
    local failed="$4"
    local percent=100 width=30 filled empty bar

    if ((total > 0)); then
        percent=$((completed * 100 / total))
    fi
    ((percent > 100)) && percent=100

    if [[ -t 2 ]]; then
        filled=$((percent * width / 100))
        empty=$((width - filled))
        printf -v bar '%*s' "${filled}" ''
        bar="${bar// /#}"
        printf -v empty '%*s' "${empty}" ''
        printf '\r[PROGRESO] Cuentas [%-30s] %3d%% (%d/%d, OK=%d, fallidas=%d)' \
            "${bar}${empty}" "${percent}" "${completed}" "${total}" "${successful}" "${failed}" >&2
        PROGRESS_LINE_ACTIVE=1
        if ((completed >= total)); then
            finish_progress_line
        fi
        return 0
    fi

    if ((percent == 100 || PROGRESS_LAST_PERCENT < 0 || percent >= PROGRESS_LAST_PERCENT + 5)); then
        log_msg "PROGRESO" "Cuentas ${percent}% (${completed}/${total}, OK=${successful}, fallidas=${failed})."
        PROGRESS_LAST_PERCENT="${percent}"
    fi
}

# Escribe mensajes operativos con hora UTC. La salida nunca incluye direcciones
# de cuentas, contraseñas, hashes ni valores de configuración.
log_msg() {
    local level="$1"
    shift
    local line
    finish_progress_line
    line="[$(date -u +'%Y-%m-%dT%H:%M:%SZ')] [${level}] $*"
    printf '%s\n' "${line}" >&2
    if ((LOG_FROZEN == 0)) && [[ -n "${LOG_FILE}" && -d "${LOG_FILE%/*}" ]]; then
        printf '%s\n' "${line}" >>"${LOG_FILE}"
    fi
    if [[ -n "${OPERATION_LOG_FILE}" ]]; then
        printf '%s\n' "${line}" >>"${OPERATION_LOG_FILE}"
    fi
}

# Finaliza con un error claro y deja el staging incompleto para diagnóstico.
die() {
    log_msg "ERROR" "$*"
    exit 1
}

# Registra una carencia opcional sin convertirla en fallo crítico. Se utiliza
# para información dependiente del rol, permisos o componentes instalados.
record_warning() {
    local section="$1"
    local reason="$2"
    log_msg "WARN" "No se pudo completar la sección opcional '${section}': ${reason}"
    if [[ -n "${ISSUES_FILE}" ]]; then
        printf '%s\t%s\n' "${section}" "${reason}" >>"${ISSUES_FILE}"
    fi
}

# Elimina únicamente temporales sensibles creados por esta ejecución. Las
# comprobaciones de prefijo impiden que una variable dañada amplíe el borrado.
cleanup_sensitive_temporaries() {
    local temporary_file finalized_hash_directory
    if [[ -n "${SENSITIVE_DIR}" && -n "${STAGING_DIR}" && -d "${SENSITIVE_DIR}" ]]; then
        case "${SENSITIVE_DIR}" in
            "${STAGING_DIR}"/sensitive-working)
                rm -rf -- "${SENSITIVE_DIR}" || return 1
                ;;
        esac
    fi

    finalized_hash_directory="${STAGING_DIR:-}/zimbra/sensitive/password-hashes"
    if [[ -n "${STAGING_DIR}" && -d "${finalized_hash_directory}" ]]; then
        case "${finalized_hash_directory}" in
            "${STAGING_DIR}"/zimbra/sensitive/password-hashes)
                rm -rf -- "${finalized_hash_directory}" || return 1
                ;;
        esac
    fi

    if [[ -n "${FINAL_ARCHIVE}" ]]; then
        for temporary_file in \
            "${BACKUP_ROOT}/.${BACKUP_ID}.tar.gz.part" \
            "${BACKUP_ROOT}/.${BACKUP_ID}.tar.gz.gpg.part" \
            "${BACKUP_ROOT}/.${FINAL_ARCHIVE##*/}.sha256.part"; do
            if [[ "${temporary_file}" == "${PUBLISH_PART}" && -f "${FINAL_ARCHIVE}.sha256" &&
                -f "${CHECKPOINT_DIR}/publish.sha256" && ! -e "${FINAL_ARCHIVE}" ]]; then
                continue
            fi
            if [[ -f "${temporary_file}" && ! -L "${temporary_file}" ]]; then
                rm -f -- "${temporary_file}" || return 1
            fi
        done
    fi
    return 0
}

# Mantiene evidencia de una ejecución incompleta, pero retira temporales con
# hashes en claro y archivos de publicación parcial.
on_exit() {
    local status=$?
    trap - EXIT ERR INT TERM
    set +e
    if ((RUN_PREPARED == 1)); then
        # Los trabajadores heredan el lock. Esperarlos antes de retirar hashes.
        wait
        cleanup_sensitive_temporaries || printf '%s\n' "No se pudieron retirar todos los temporales sensibles." >&2
    fi
    if ((status != 0)) && ((RUN_PREPARED == 1)) && ((RUN_PUBLISHED == 0)) && [[ -d "${STAGING_DIR}" ]]; then
        printf 'failed\t%s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" >"${STAGING_DIR}/RUN_STATUS.tsv"
        log_msg "ERROR" "Ejecución incompleta conservada en ${STAGING_DIR}"
    fi
    exit "${status}"
}

# Añade contexto de línea a fallos no capturados por las validaciones explícitas.
on_error() {
    local line="$1"
    local status="$2"
    log_msg "ERROR" "Fallo no controlado en la línea ${line}; código ${status}."
}

trap 'on_error "${LINENO}" "$?"' ERR
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Verifica que una dependencia exista antes de iniciar una operación costosa.
require_command() {
    local command_name="$1"
    if [[ "${command_name}" == /* ]]; then
        [[ -x "${command_name}" ]] || die "No existe o no es ejecutable: ${command_name}"
    else
        command -v "${command_name}" >/dev/null 2>&1 || die "Falta la dependencia: ${command_name}"
    fi
}

# Interpreta argumentos sin ejecutar ni cargar archivos de configuración externos.
parse_args() {
    while (($# > 0)); do
        case "$1" in
            --backup-root)
                (($# >= 2)) || die "Falta el valor de --backup-root."
                BACKUP_ROOT="$2"
                shift 2
                ;;
            --work-root)
                (($# >= 2)) || die "Falta el valor de --work-root."
                WORK_ROOT="$2"
                shift 2
                ;;
            --lock-root)
                (($# >= 2)) || die "Falta el valor de --lock-root."
                LOCK_ROOT="$2"
                shift 2
                ;;
            --log-root)
                (($# >= 2)) || die "Falta el valor de --log-root."
                LOG_ROOT="$2"
                shift 2
                ;;
            --jobs)
                (($# >= 2)) || die "Falta el valor de --jobs."
                JOBS="$2"
                shift 2
                ;;
            --min-free-mib)
                (($# >= 2)) || die "Falta el valor de --min-free-mib."
                MIN_FREE_MIB="$2"
                shift 2
                ;;
            --command-timeout)
                (($# >= 2)) || die "Falta el valor de --command-timeout."
                COMMAND_TIMEOUT_SECONDS="$2"
                shift 2
                ;;
            --gpg-recipient)
                (($# >= 2)) || die "Falta el valor de --gpg-recipient."
                GPG_RECIPIENT="$2"
                shift 2
                ;;
            --allow-plaintext)
                ALLOW_PLAINTEXT=1
                shift
                ;;
            --include-password-hashes)
                INCLUDE_PASSWORD_HASHES=1
                shift
                ;;
            --accept-plaintext-password-hash-risk)
                ACCEPT_PLAINTEXT_PASSWORD_HASH_RISK=1
                shift
                ;;
            --include-system-config)
                INCLUDE_SYSTEM_CONFIG=1
                shift
                ;;
            --require-mountpoint)
                REQUIRE_MOUNTPOINT=1
                shift
                ;;
            --expected-zimbra-series)
                (($# >= 2)) || die "Falta el valor interno de serie Zimbra."
                ((EXPECTED_SERIES_OPTION_SEEN == 0)) || die "El perfil de versión no puede definirse más de una vez."
                EXPECTED_ZIMBRA_SERIES="$2"
                EXPECTED_SERIES_OPTION_SEEN=1
                shift 2
                ;;
            --resume)
                (($# >= 2)) && [[ -z "${RESUME_ID}" ]] || die "Indique un único ID con --resume."
                [[ "$2" =~ ^BackupConfig-zimbra(88|101)-v3-r32-[A-Za-z0-9._-]+-[0-9]{8}T[0-9]{6}Z-[0-9]+\.[A-Za-z0-9]{6}$ ]] &&
                    ((${#2} <= 180)) || die "ID de reanudación inválido o de una versión anterior."
                RESUME_ID="$2"
                shift 2
                ;;
            --dry-run)
                DRY_RUN=1
                shift
                ;;
            -h | --help)
                usage
                exit 0
                ;;
            *)
                die "Opción desconocida: $1"
                ;;
        esac
    done
}

# Detecta la rama a partir de la salida completa de zmcontrol y aplica el perfil
# fijado por el punto de entrada 8.8.x o 10.1.x.
detect_and_validate_zimbra_series() {
    local version_text="$1"
    case "${version_text}" in
        *"Release 8.8."*) DETECTED_ZIMBRA_SERIES="8.8" ;;
        *"Release 10.1."*) DETECTED_ZIMBRA_SERIES="10.1" ;;
        *) die "Versión fuera de alcance. Solo se admiten Zimbra 8.8.x y 10.1.x." ;;
    esac

    if [[ "${version_text,,}" == *"network"* ]]; then
        die "Se detectó una edición Network. Esta implementación está limitada a Zimbra OSE/FOSS."
    fi

    if [[ "${EXPECTED_ZIMBRA_SERIES}" != "auto" && "${DETECTED_ZIMBRA_SERIES}" != "${EXPECTED_ZIMBRA_SERIES}" ]]; then
        die "Perfil ${EXPECTED_ZIMBRA_SERIES}.x incompatible con la versión detectada: ${version_text}"
    fi
    BACKUP_PROFILE="zimbra-${DETECTED_ZIMBRA_SERIES}"
    ZIMBRA_VERSION="${version_text}"
}

# Comprueba GNU tar: la política de metadatos no debe depender de otro dialecto.
# Entrada: ejecutable tar del entorno Ubuntu. Salida: validación o fallo sin captura.
validate_archive_tool() {
    local identification
    identification="$(LC_ALL=C tar --version)" || die "No se pudo identificar GNU tar."
    [[ "${identification}" == 'tar (GNU tar)'* ]] ||
        die "Se requiere GNU tar para publicar propietario y permisos compatibles."
}

# Comprueba el usuario, las herramientas y la rama de Zimbra antes de escribir.
# Las ramas distintas a 8.8.x y 10.1.x se rechazan para evitar compatibilidad
# implícita no probada.
validate_zimbra_environment() {
    local effective_user detected_version_text
    effective_user="$(id -un)"
    [[ "${effective_user}" == "zimbra" ]] || die "Debe ejecutarse como usuario zimbra; usuario actual: ${effective_user}."

    require_command "${ZMPROV}"
    require_command "${ZMCONTROL}"
    require_command "${ZMLOCALCONFIG}"
    require_command awk
    require_command cp
    require_command cmp
    require_command cut
    require_command touch
    require_command tr
    require_command uname
    require_command date
    require_command df
    require_command find
    require_command flock
    require_command hostname
    require_command mktemp
    require_command realpath
    require_command sed
    require_command sha256sum
    require_command sort
    require_command tar
    validate_archive_tool
    require_command timeout
    require_command wc
    require_command xargs

    detected_version_text="$(timeout --signal=TERM --kill-after=15s "${COMMAND_TIMEOUT_SECONDS}s" "${ZMCONTROL}" -v 2>&1)" ||
        die "No se pudo obtener la versión de Zimbra."
    detect_and_validate_zimbra_series "${detected_version_text}"

    HOST_FQDN="$(hostname -f 2>/dev/null || hostname)"
    if [[ -r /etc/os-release ]]; then
        UBUNTU_VERSION="$(awk -F= '$1 == "PRETTY_NAME" {gsub(/^"|"$/, "", $2); print $2}' /etc/os-release)"
    fi
    [[ -n "${UBUNTU_VERSION}" ]] || UBUNTU_VERSION="Ubuntu no identificado"
}

# Valida opciones de rendimiento y de protección de datos antes del preflight
# del destino.
validate_options() {
    case "${EXPECTED_ZIMBRA_SERIES}" in
        auto | 8.8 | 10.1) ;;
        *) die "Perfil interno inválido: ${EXPECTED_ZIMBRA_SERIES}." ;;
    esac
    [[ "${JOBS}" =~ ^[0-9]+$ ]] || die "--jobs debe ser un entero."
    ((JOBS >= 1 && JOBS <= 16)) || die "--jobs debe estar entre 1 y 16."
    [[ "${MIN_FREE_MIB}" =~ ^[0-9]+$ ]] || die "--min-free-mib debe ser un entero."
    ((MIN_FREE_MIB >= 128)) || die "--min-free-mib debe ser al menos 128."
    [[ "${COMMAND_TIMEOUT_SECONDS}" =~ ^[0-9]+$ ]] || die "--command-timeout debe ser un entero."
    ((COMMAND_TIMEOUT_SECONDS >= 10 && COMMAND_TIMEOUT_SECONDS <= 1800)) ||
        die "--command-timeout debe estar entre 10 y 1800 segundos."

    if [[ -n "${GPG_RECIPIENT}" ]] && ((ALLOW_PLAINTEXT == 1)); then
        die "--gpg-recipient y --allow-plaintext son mutuamente excluyentes."
    fi

    if [[ -n "${GPG_RECIPIENT}" ]]; then
        require_command gpg
        gpg --batch --list-keys -- "${GPG_RECIPIENT}" >/dev/null 2>&1 ||
            die "No se encontró la clave pública GPG del destinatario indicado."
    elif ((DRY_RUN == 0 && ALLOW_PLAINTEXT == 0)); then
        die "Indique --gpg-recipient para cifrar o --allow-plaintext para aceptar el riesgo."
    fi

    if ((INCLUDE_PASSWORD_HASHES == 1)) && [[ -z "${GPG_RECIPIENT}" ]]; then
        ((ALLOW_PLAINTEXT == 1)) ||
            die "Los hashes sin GPG exigen --allow-plaintext."
        ((ACCEPT_PLAINTEXT_PASSWORD_HASH_RISK == 1)) ||
            die "Los hashes sin GPG exigen --accept-plaintext-password-hash-risk."
    fi
    if ((ACCEPT_PLAINTEXT_PASSWORD_HASH_RISK == 1)); then
        ((INCLUDE_PASSWORD_HASHES == 1 && ALLOW_PLAINTEXT == 1)) ||
            die "--accept-plaintext-password-hash-risk solo es válido con --include-password-hashes y --allow-plaintext."
        [[ -z "${GPG_RECIPIENT}" ]] ||
            die "No use la aceptación de hashes en texto claro cuando el archivo será cifrado."
    fi
    if ((INCLUDE_SYSTEM_CONFIG == 1)) && [[ -z "${GPG_RECIPIENT}" ]]; then
        die "--include-system-config exige --gpg-recipient."
    fi
    if ((REQUIRE_MOUNTPOINT == 1)); then
        require_command mountpoint
    fi
}

# Resuelve y valida la raíz de backup. Rechaza ubicaciones amplias o dentro de
# la instalación para no confundir datos de aplicación con copias recuperables.
validate_backup_root() {
    [[ "${BACKUP_ROOT}" == /* ]] || die "--backup-root debe ser una ruta absoluta."
    [[ "$(realpath -m -- "${BACKUP_ROOT}")" == "${BACKUP_ROOT}" ]] ||
        die "--backup-root no debe contener enlaces ni componentes no canónicos."
    if [[ -z "${RESUME_ID}" ]]; then
        mkdir -p -- "${BACKUP_ROOT}" || die "No se pudo crear la raíz de backup."
    fi
    [[ -d "${BACKUP_ROOT}" ]] || die "La raíz original de backup no existe."
    BACKUP_ROOT="$(realpath -- "${BACKUP_ROOT}")"

    case "${BACKUP_ROOT}" in
        / | /bin | /boot | /dev | /etc | /home | /opt | /opt/zimbra | /proc | /root | /run | /sbin | /sys | /usr | /var)
            die "Raíz de backup insegura o demasiado amplia: ${BACKUP_ROOT}"
            ;;
        /opt/zimbra/*)
            die "La raíz de backup no puede estar dentro de /opt/zimbra."
            ;;
    esac

    [[ -w "${BACKUP_ROOT}" ]] || die "La raíz de backup no es escribible por zimbra."
    if ((REQUIRE_MOUNTPOINT == 1)) && ! mountpoint -q -- "${BACKUP_ROOT}"; then
        die "La raíz no es un punto de montaje activo: ${BACKUP_ROOT}"
    fi

    local free_mib free_inodes
    free_mib="$(df -Pm -- "${BACKUP_ROOT}" | awk 'NR == 2 {print $4}')"
    free_inodes="$(df -Pi -- "${BACKUP_ROOT}" | awk 'NR == 2 {print $4}')"
    [[ "${free_mib}" =~ ^[0-9]+$ ]] || die "No se pudo medir el espacio libre."
    [[ "${free_inodes}" =~ ^[0-9]+$ ]] || die "No se pudieron medir los inodos libres."
    ((free_mib >= MIN_FREE_MIB)) || die "Espacio insuficiente: ${free_mib} MiB libres; mínimo ${MIN_FREE_MIB} MiB."
    ((free_inodes >= 1000)) || die "Inodos insuficientes: ${free_inodes} disponibles."
}

# Las rutas operativas forman parte del paquete instalado y nunca se crean
# implícitamente bajo /opt. Se rechazan enlaces para no escribir fuera del árbol.
validate_operational_roots() {
    local path canonical uid mode
    for path in "${WORK_ROOT}" "${LOCK_ROOT}" "${LOG_ROOT}"; do
        [[ "${path}" == /* ]] || die "La ruta operativa debe ser absoluta: ${path}"
        [[ -d "${path}" && ! -L "${path}" ]] || die "Directorio operativo ausente o enlace: ${path}"
        canonical="$(realpath -e -- "${path}")"
        [[ "${canonical}" == "${path}" ]] || die "Ruta operativa no canónica: ${path}"
        uid="$(stat -c '%u' -- "${path}")"
        mode="$(stat -c '%a' -- "${path}")"
        [[ "${uid}" == "${EUID}" && "${mode}" == 700 ]] ||
            die "La ruta operativa debe pertenecer a zimbra y tener modo 0700: ${path}"
    done
    [[ -w "${WORK_ROOT}" && -w "${LOCK_ROOT}" && -w "${LOG_ROOT}" ]] ||
        die "El usuario zimbra requiere escritura en trabajo/backup, locks/backup y logs/backup."
    local free_mib free_inodes
    free_mib="$(df -Pm -- "${WORK_ROOT}" | awk 'NR == 2 {print $4}')"
    free_inodes="$(df -Pi -- "${WORK_ROOT}" | awk 'NR == 2 {print $4}')"
    [[ "${free_mib}" =~ ^[0-9]+$ && "${free_inodes}" =~ ^[0-9]+$ ]] ||
        die "No se pudo medir la capacidad del espacio de trabajo."
    ((free_mib >= MIN_FREE_MIB && free_inodes >= 1000)) ||
        die "Espacio o inodos insuficientes en ${WORK_ROOT}."
}

# Crea un identificador único, obtiene un bloqueo no bloqueante y prepara el
# staging privado en trabajo; el tar parcial se crea en datos para que la
# publicación final mediante rename sea atómica incluso con montajes separados.
prepare_workspace() {
    local host_tag timestamp backup_id_prefix
    host_tag="$(hostname -s | sed 's/[^A-Za-z0-9._-]/_/g')"
    [[ -n "${host_tag}" && "${#host_tag}" -le 100 ]] || die "Nombre corto del host inválido para el ID."
    timestamp="$(date -u +'%Y%m%dT%H%M%SZ')"
    backup_id_prefix="BackupConfig-zimbra${DETECTED_ZIMBRA_SERIES//./}-v3-r32-${host_tag}-${timestamp}-$$"
    BACKUP_STARTED_UTC="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"
    STAGING_PARENT="${WORK_ROOT}"

    STAGING_DIR="$(mktemp -d --tmpdir="${STAGING_PARENT}" "${backup_id_prefix}.XXXXXX")" ||
        die "No se pudo crear un staging único."
    BACKUP_ID="${STAGING_DIR##*/}"
    set_workspace_paths

    mkdir -p -- "${STAGING_DIR}/logs" "${STAGING_DIR}/inventory" \
        "${STAGING_DIR}/zimbra/global" "${STAGING_DIR}/zimbra/domains" \
        "${STAGING_DIR}/zimbra/servers" "${STAGING_DIR}/zimbra/cos" \
        "${STAGING_DIR}/zimbra/accounts" "${STAGING_DIR}/zimbra/distribution-lists" \
        "${STAGING_DIR}/zimbra/calendar-resources" "${STAGING_DIR}/system/context" \
        "${STAGING_DIR}/status/accounts" "${CHECKPOINT_DIR}"

    : >"${LOG_FILE}"
    : >"${OPERATION_LOG_FILE}"
    printf 'section\treason\n' >"${ISSUES_FILE}"
    printf 'running\t%s\n' "${BACKUP_STARTED_UTC}" >"${STAGING_DIR}/RUN_STATUS.tsv"
    write_run_contract
    RUN_PREPARED=1
}

# Adquiere el mismo lock de v3.1.2. La simulación abre el existente solo para lectura.
lock_workspace() {
    local lock_file="${LOCK_ROOT}/backup-config-v3.lock"
    [[ ! -L "${lock_file}" && ( ! -e "${lock_file}" || -f "${lock_file}" ) ]] ||
        die "Archivo de bloqueo inseguro."
    if ((DRY_RUN == 1)); then
        [[ -f "${lock_file}" ]] || die "Falta el bloqueo original."
        exec 9<"${lock_file}"
    else
        exec 9>>"${lock_file}"
    fi
    flock -n 9 || die "Ya existe otra ejecución activa para estas raíces."
}

# Define rutas derivadas de un ID validado y una raíz privada.
set_workspace_paths() {
    LOG_FILE="${STAGING_DIR}/logs/backup.log"
    OPERATION_LOG_FILE="${LOG_ROOT}/${BACKUP_ID}.log"
    ISSUES_FILE="${STAGING_DIR}/logs/optional_warnings.tsv"
    SENSITIVE_DIR="${STAGING_DIR}/sensitive-working"
    CHECKPOINT_DIR="${STAGING_DIR}/status/resume"
}

# Fija la clave primaria y rechaza selectores que coincidan con varias claves.
pin_recipient() {
    [[ -n "${GPG_RECIPIENT}" ]] || return 0
    local fingerprint
    fingerprint="$(gpg --batch --with-colons --fingerprint --list-keys -- "${GPG_RECIPIENT}" |
        awk -F: '$1 == "pub" {primary=1} $1 == "fpr" && primary {print $10; primary=0}')" ||
        die "No se pudo identificar la clave GPG."
    [[ "${fingerprint}" =~ ^([0-9A-F]{40}|[0-9A-F]{64})$ ]] ||
        die "El destinatario GPG debe identificar una sola clave."
    GPG_RECIPIENT="${fingerprint}"
}

# Huella de origen, alcance, protección y rutas. No almacena opciones ejecutables.
run_contract_digest() {
    printf '%s\0' "${SCRIPT_VERSION}" "${BACKUP_ID}" "${HOST_FQDN}" "${UBUNTU_VERSION}" "$(uname -m)" \
        "${ZIMBRA_VERSION}" "${BACKUP_PROFILE}" "${BACKUP_ROOT}" "${WORK_ROOT}" "${LOCK_ROOT}" "${LOG_ROOT}" \
        "${REQUIRE_MOUNTPOINT}" "${GPG_RECIPIENT}" "${ALLOW_PLAINTEXT}" "${INCLUDE_PASSWORD_HASHES}" \
        "${ACCEPT_PLAINTEXT_PASSWORD_HASH_RISK}" "${INCLUDE_SYSTEM_CONFIG}" "${BACKUP_STARTED_UTC}" | sha256sum
}

# Publica el contrato completo mediante rename en el mismo directorio.
write_run_contract() {
    {
        printf '%s\n' "${BACKUP_STARTED_UTC}"
        run_contract_digest
    } >"${CHECKPOINT_DIR}/contract.part"
    mv -T -- "${CHECKPOINT_DIR}/contract.part" "${CHECKPOINT_DIR}/contract"
}

# Reabre el staging sin confiar en enlaces ni cargar datos como código.
open_partial_workspace() {
    local mode unsafe digest operation_log="${LOG_ROOT}/${BACKUP_ID}.log"
    mode="$(stat -c '%u:%a' -- "${STAGING_DIR}")" || die "No se pudo inspeccionar el área parcial."
    [[ ! -L "${STAGING_DIR}" && "${mode}" == "${EUID}:700" ]] || die "Área parcial insegura."
    unsafe="$(find "${STAGING_DIR}" \( ! -uid "${EUID}" -o ! \( -type d -o -type f \) -o -perm /077 -o \( -type f -links +1 \) \) -print -quit)" ||
        die "No se pudo verificar el área parcial."
    [[ -z "${unsafe}" ]] || die "El área parcial contiene archivos inseguros."
    if [[ -e "${operation_log}" || -L "${operation_log}" ]]; then
        [[ -f "${operation_log}" && ! -L "${operation_log}" &&
            "$(stat -c '%u:%a:%h' -- "${operation_log}")" == "${EUID}:600:1" ]] ||
            die "Log operativo inseguro."
    fi
    [[ -f "${CHECKPOINT_DIR}/contract" ]] || die "Falta el contrato original de la ejecución."
    {
        IFS= read -r BACKUP_STARTED_UTC && IFS= read -r digest
    } <"${CHECKPOINT_DIR}/contract" || die "Contrato de ejecución incompleto."
    [[ "${BACKUP_STARTED_UTC}" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] &&
        [[ "${digest}" == "$(run_contract_digest)" ]] ||
        die "El origen, las rutas, el perfil o la protección difieren del respaldo original."
}

# Registra un intento UTC antes de capturar. Solo se añade bajo el lock.
start_attempt() {
    local ledger="${CHECKPOINT_DIR}/attempts.tsv"
    touch -- "${ledger}"
    ATTEMPT="$(wc -l <"${ledger}")"
    ATTEMPT=$((ATTEMPT + 1))
    cp -- "${ledger}" "${ledger}.part"
    printf '%s\t%s\n' "${ATTEMPT}" "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" >>"${ledger}.part"
    mv -T -- "${ledger}.part" "${ledger}"
    printf 'running\t%s\n' "$(date -u +'%Y-%m-%dT%H:%M:%SZ')" >"${STAGING_DIR}/RUN_STATUS.tsv"
}

# Devuelve un único UUID válido a partir de una consulta o archivo de atributos.
account_uuid() {
    awk '
        $1 == "zimbraId:" {uuid=$2; count++; if (NF != 2) bad=1}
        END {if (bad || count != 1) exit 1; print uuid}
    ' "$@"
}

# Lee los nombres y sus UUID del origen, sin guardar stderr ni datos de contraseñas.
# Salida estable TSV a stdout; cualquier consulta fallida invalida la lectura.
live_accounts() {
    local names account uuid
    names="$(timeout --signal=TERM --kill-after=15s "${COMMAND_TIMEOUT_SECONDS}s" "${ZMPROV}" -l gaa 2>/dev/null |
        awk 'NF {sub(/\r$/, ""); print}' | LC_ALL=C sort -u)" || return 1
    if [[ -n "${names}" ]]; then
        while IFS= read -r account; do
            validate_zimbra_object_name "${account}" || return 1
            uuid="$(timeout --signal=TERM --kill-after=15s "${COMMAND_TIMEOUT_SECONDS}s" \
                "${ZMPROV}" -l ga "${account}" zimbraId 2>/dev/null | account_uuid)" || return 1
            [[ "${uuid}" =~ ^[0-9a-fA-F]{8}(-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$ ]] || return 1
            printf '%s\t%s\n' "${account}" "${uuid,,}"
        done <<<"${names}"
    fi
}

# Compara con el inventario congelado o lo publica antes del primer checkpoint.
freeze_accounts() {
    local current frozen="${CHECKPOINT_DIR}/accounts.tsv"
    current="$(live_accounts)" || die "No se pudo comprobar el inventario de cuentas y UUID."
    if [[ -f "${frozen}" ]]; then
        cmp -s -- "${frozen}" <(printf '%s\n' "${current}") ||
            die "Cambió el inventario de nombres o UUID. Se conserva el parcial."
    elif [[ -f "${CHECKPOINT_DIR}/shared.sha256" ]]; then
        die "Falta el inventario original de un parcial con capturas previas."
    elif ((DRY_RUN == 1)); then
        die "El inventario aún no se congeló. La ejecución real lo capturará desde el origen."
    else
        printf '%s\n' "${current}" >"${frozen}.part"
        mv -T -- "${frozen}.part" "${frozen}"
    fi
}

# Lista exactamente los archivos comunes de la captura, con SHA-256.
shared_checksums() (
    cd "${STAGING_DIR}" || exit 1
    find inventory system zimbra/{global,cos,servers,domains,distribution-lists,calendar-resources} \
        logs/optional_warnings.tsv -type f -print0 |
        LC_ALL=C sort -z | xargs -0 -r sha256sum
)

# Comprueba contenido y conjunto exacto de rutas de la captura común.
shared_is_valid() {
    local current
    [[ -f "${CHECKPOINT_DIR}/shared.sha256" && -s "${CHECKPOINT_DIR}/shared-captured-utc" ]] || return 1
    current="$(shared_checksums 2>/dev/null)" || return 1
    [[ -n "${current}" ]] &&
        cmp -s -- "${CHECKPOINT_DIR}/shared.sha256" <(printf '%s\n' "${current}")
}

# Prepara una captura común limpia. Solo toca subdirectorios fijos del staging.
reset_shared_capture() {
    local relative
    [[ "${STAGING_DIR}" == "${WORK_ROOT}/${BACKUP_ID}" &&
        "$(realpath -e -- "${STAGING_DIR}")" == "${STAGING_DIR}" ]] ||
        die "Área inválida para reiniciar la captura compartida."
    for relative in inventory system zimbra/{global,cos,servers,domains,distribution-lists,calendar-resources}; do
        rm -rf -- "${STAGING_DIR:?}/${relative:?}"
        mkdir -p -- "${STAGING_DIR}/${relative}"
    done
    mkdir -p -- "${STAGING_DIR}/system/context"
    printf 'section\treason\n' >"${ISSUES_FILE}"
    cut -f 1 "${CHECKPOINT_DIR}/accounts.tsv" | awk 'NF' >"${STAGING_DIR}/inventory/accounts.raw"
    cp -- "${STAGING_DIR}/inventory/accounts.raw" "${STAGING_DIR}/inventory/accounts.txt"
    build_index "${STAGING_DIR}/inventory/accounts.txt" "${STAGING_DIR}/inventory/accounts-index.tsv" account
}

# Calcula el catálogo de los cinco archivos previstos de una cuenta.
account_checksums() (
    cd "${STAGING_DIR}/zimbra/accounts/$1" || exit 1
    local file
    for file in "${ACCOUNT_FILES[@]}"; do
        [[ -f "${file}" && ! -L "${file}" ]] || exit 1
    done
    sha256sum -- "${ACCOUNT_FILES[@]}"
)

# Una unidad reusable requiere catálogo exacto y fecha válida.
account_is_valid() {
    local object_id="$1" uuid="$2" checkpoint current timestamp stored_uuid
    checkpoint="${CHECKPOINT_DIR}/${object_id}.sha256"
    [[ -f "${checkpoint}" ]] || return 1
    current="$(account_checksums "${object_id}" 2>/dev/null)" || return 1
    stored_uuid="$(account_uuid "${STAGING_DIR}/zimbra/accounts/${object_id}/account.attrs" | tr 'A-F' 'a-f')" || return 1
    [[ "${stored_uuid}" == "${uuid}" ]] || return 1
    IFS= read -r timestamp <"${checkpoint}" || return 1
    [[ "${timestamp}" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] &&
        cmp -s -- "${checkpoint}" <(printf '%s\n%s\n' "${timestamp}" "${current}")
}

# Resume cuenta reutilizable/pendiente sin modificar archivos del respaldo.
show_resume_plan() {
    local account uuid id total=0 reusable=0
    while IFS=$'\t' read -r account uuid; do
        [[ -n "${account}" && -n "${uuid}" ]] || continue
        ((total += 1))
        printf -v id '%08d' "${total}"
        if account_is_valid "${id}" "${uuid}"; then
            ((reusable += 1))
        fi
    done <"${CHECKPOINT_DIR}/accounts.tsv"
    printf 'ID %s. Cuentas reutilizables: %d. Cuentas por capturar: %d.\n' \
        "${BACKUP_ID}" "${reusable}" "$((total - reusable))"
    if shared_is_valid; then
        printf 'Configuración compartida reutilizable.\n'
    else
        printf 'Configuración compartida por capturar.\n'
    fi
}

# Ejecuta una exportación obligatoria hacia un archivo temporal y la publica
# solo cuando el comando finaliza correctamente.
capture_required() {
    local label="$1"
    local output_file="$2"
    shift 2
    local temp_file="${output_file}.part"
    local attempt
    mkdir -p -- "${output_file%/*}"
    for attempt in 1 2; do
        : >"${temp_file}"
        if timeout --signal=TERM --kill-after=15s "${COMMAND_TIMEOUT_SECONDS}s" "$@" \
            >"${temp_file}" 2>>"${LOG_FILE}"; then
            mv -- "${temp_file}" "${output_file}"
            return 0
        fi
        ((attempt == 2)) || log_msg "WARN" "Reintentando la exportación obligatoria '${label}'."
    done
    rm -f -- "${temp_file}"
    die "Falló la exportación obligatoria: ${label}."
}

# Ejecuta una captura dependiente del rol o de la instalación. Un fallo queda
# documentado y no invalida el núcleo lógico del backup.
capture_optional() {
    local label="$1"
    local output_file="$2"
    shift 2
    local temp_file="${output_file}.part"
    mkdir -p -- "${output_file%/*}"
    if timeout --signal=TERM --kill-after=15s "${COMMAND_TIMEOUT_SECONDS}s" "$@" \
        >"${temp_file}" 2>>"${LOG_FILE}"; then
        mv -- "${temp_file}" "${output_file}"
    else
        rm -f -- "${temp_file}"
        record_warning "${label}" "comando no disponible, rol no aplicable o permisos insuficientes"
    fi
}

# Normaliza inventarios producidos por Zimbra: elimina líneas vacías, ordena y
# evita procesar dos veces un mismo objeto.
normalize_inventory() {
    local source_file="$1"
    local target_file="$2"
    awk 'NF {sub(/\r$/, ""); print}' "${source_file}" | LC_ALL=C sort -u >"${target_file}.part"
    mv -- "${target_file}.part" "${target_file}"
}

# Rechaza nombres inesperados antes de usarlos como argumentos. Los nombres
# reales nunca se convierten en rutas: cada objeto recibe un ID numérico.
validate_zimbra_object_name() {
    local value="$1"
    [[ -n "${value}" ]] || return 1
    ((${#value} <= 512)) || return 1
    [[ "${value}" != -* ]] || return 1
    [[ "${value}" != *"/"* && "${value}" != *"\\"* ]] || return 1
    [[ "${value}" != *$'\n'* && "${value}" != *$'\r'* && "${value}" != *$'\t'* ]] || return 1
}

# Construye índices ID-objeto. Esta separación evita path traversal, colisiones
# y filtración de direcciones en los nombres de archivos.
build_index() {
    local source_file="$1"
    local target_file="$2"
    local object_kind="$3"
    local index=0 value object_id
    printf 'id\t%s\n' "${object_kind}" >"${target_file}"
    while IFS= read -r value; do
        validate_zimbra_object_name "${value}" || die "El inventario contiene un nombre ${object_kind} inseguro."
        ((index += 1))
        printf -v object_id '%08d' "${index}"
        printf '%s\t%s\n' "${object_id}" "${value}" >>"${target_file}"
    done <"${source_file}"
}

# Exporta configuración LDAP global, inventarios de administración y datos de
# topología que se requieren para reconstruir políticas y roles del servicio.
export_global_configuration() {
    log_msg "INFO" "Exportando configuración global y topología Zimbra."
    capture_required "configuración global" "${STAGING_DIR}/zimbra/global/global-config.attrs" \
        "${ZMPROV}" -l gacf
    capture_required "COS" "${STAGING_DIR}/zimbra/cos/all-cos.attrs" \
        "${ZMPROV}" -l gac -v
    capture_required "administradores" "${STAGING_DIR}/inventory/admin-accounts.txt" \
        "${ZMPROV}" -l gaaa
    capture_optional "loggers personalizados" "${STAGING_DIR}/zimbra/global/account-loggers.txt" \
        "${ZMPROV}" gaal
    capture_optional "proveedores free/busy" "${STAGING_DIR}/zimbra/global/freebusy-providers.txt" \
        "${ZMPROV}" -l gafbp
    capture_optional "URLs de proxy" "${STAGING_DIR}/zimbra/global/reverse-proxy-urls.txt" \
        "${ZMPROV}" -l garpu
    capture_optional "URLs de autenticación MTA" "${STAGING_DIR}/zimbra/global/mta-auth-urls.txt" \
        "${ZMPROV}" -l gamau
    capture_optional "servidores memcached" "${STAGING_DIR}/zimbra/global/memcached-servers.txt" \
        "${ZMPROV}" -l gamcs
}

# Exporta atributos completos de cada servidor registrado. El inventario y los
# archivos por ID facilitan comparar una topología mono o multinodo.
export_servers() {
    local raw_file inventory_file index_file object_id server
    raw_file="${STAGING_DIR}/inventory/servers.raw"
    inventory_file="${STAGING_DIR}/inventory/servers.txt"
    index_file="${STAGING_DIR}/inventory/servers-index.tsv"
    capture_required "inventario de servidores" "${raw_file}" "${ZMPROV}" -l gas
    normalize_inventory "${raw_file}" "${inventory_file}"
    build_index "${inventory_file}" "${index_file}" "server"

    while IFS=$'\t' read -r object_id server; do
        [[ "${object_id}" == "id" ]] && continue
        capture_required "atributos de servidor ${object_id}" \
            "${STAGING_DIR}/zimbra/servers/${object_id}.attrs" "${ZMPROV}" -l gs "${server}"
    done <"${index_file}"
}

# Exporta cada dominio con todos sus atributos, incluidos aliases de dominio y
# políticas que no aparecen en una simple lista de nombres.
export_domains() {
    local raw_file inventory_file index_file object_id domain
    raw_file="${STAGING_DIR}/inventory/domains.raw"
    inventory_file="${STAGING_DIR}/inventory/domains.txt"
    index_file="${STAGING_DIR}/inventory/domains-index.tsv"
    capture_required "inventario de dominios" "${raw_file}" "${ZMPROV}" -l gad
    normalize_inventory "${raw_file}" "${inventory_file}"
    build_index "${inventory_file}" "${index_file}" "domain"

    while IFS=$'\t' read -r object_id domain; do
        [[ "${object_id}" == "id" ]] && continue
        capture_required "atributos de dominio ${object_id}" \
            "${STAGING_DIR}/zimbra/domains/${object_id}.attrs" "${ZMPROV}" -l gd "${domain}"
    done <"${index_file}"
}

# Exporta atributos y miembros de listas de distribución. Un ID estable evita
# usar una dirección controlada desde LDAP como nombre de archivo.
export_distribution_lists() {
    local raw_file inventory_file index_file object_id list_address members_file
    raw_file="${STAGING_DIR}/inventory/distribution-lists.raw"
    inventory_file="${STAGING_DIR}/inventory/distribution-lists.txt"
    index_file="${STAGING_DIR}/inventory/distribution-lists-index.tsv"
    capture_required "inventario de listas" "${raw_file}" "${ZMPROV}" -l gadl
    normalize_inventory "${raw_file}" "${inventory_file}"
    build_index "${inventory_file}" "${index_file}" "distribution_list"

    while IFS=$'\t' read -r object_id list_address; do
        [[ "${object_id}" == "id" ]] && continue
        capture_required "atributos de lista ${object_id}" \
            "${STAGING_DIR}/zimbra/distribution-lists/${object_id}.attrs" \
            "${ZMPROV}" -l gdl "${list_address}"
        members_file="${STAGING_DIR}/zimbra/distribution-lists/${object_id}.members"
        capture_required "miembros de lista ${object_id}" \
            "${members_file}.raw" "${ZMPROV}" -l gdl "${list_address}" zimbraMailForwardingAddress
        awk -F': ' '$1 == "zimbraMailForwardingAddress" {print substr($0, index($0, ": ") + 2)}' \
            "${members_file}.raw" >"${members_file}"
        rm -f -- "${members_file}.raw"
    done <"${index_file}"
}

# Exporta recursos de calendario cuando el comando está disponible. La ausencia
# de este componente queda como advertencia para compatibilidad entre builds.
export_calendar_resources() {
    local raw_file inventory_file index_file object_id resource
    raw_file="${STAGING_DIR}/inventory/calendar-resources.raw"
    inventory_file="${STAGING_DIR}/inventory/calendar-resources.txt"
    index_file="${STAGING_DIR}/inventory/calendar-resources-index.tsv"

    if ! timeout --signal=TERM --kill-after=15s "${COMMAND_TIMEOUT_SECONDS}s" \
        "${ZMPROV}" -l gacr >"${raw_file}.part" 2>>"${LOG_FILE}"; then
        rm -f -- "${raw_file}.part"
        record_warning "recursos de calendario" "gacr no disponible o no aplicable"
        return 0
    fi
    mv -- "${raw_file}.part" "${raw_file}"
    normalize_inventory "${raw_file}" "${inventory_file}"
    build_index "${inventory_file}" "${index_file}" "calendar_resource"

    while IFS=$'\t' read -r object_id resource; do
        [[ "${object_id}" == "id" ]] && continue
        capture_required "recurso de calendario ${object_id}" \
            "${STAGING_DIR}/zimbra/calendar-resources/${object_id}.attrs" \
            "${ZMPROV}" -l gcr "${resource}"
    done <"${index_file}"
}

# Ejecuta un subcomando de cuenta y publica su archivo únicamente si la consulta
# LDAP tuvo éxito. El stderr se conserva dentro del conjunto protegido.
capture_account_component() {
    local output_file="$1"
    local error_file="$2"
    shift 2
    local temp_file="${output_file}.part"
    local attempt
    for attempt in 1 2; do
        : >"${temp_file}"
        if timeout --signal=TERM --kill-after=15s "${COMMAND_TIMEOUT_SECONDS}s" "$@" \
            >"${temp_file}" 2>>"${error_file}"; then
            mv -- "${temp_file}" "${output_file}" || return 1
            return 0
        fi
    done
    rm -f -- "${temp_file}"
    return 1
}

# Retira credenciales de la vista general mientras la salida todavía viaja por
# el pipe. Así el resultado completo de zmprov -l ga nunca se guarda como archivo
# normal antes de separar el hash solicitado.
filter_account_password_attributes() {
    awk '!/^(userPassword|zimbraPasswordHistory):/'
}

capture_account_attributes() {
    local output_file="$1"
    local error_file="$2"
    shift 2
    local temp_file="${output_file}.part"
    local attempt
    for attempt in 1 2; do
        : >"${temp_file}"
        if timeout --signal=TERM --kill-after=15s "${COMMAND_TIMEOUT_SECONDS}s" "$@" \
            2>>"${error_file}" | filter_account_password_attributes >"${temp_file}"; then
            mv -- "${temp_file}" "${output_file}" || return 1
            return 0
        fi
    done
    rm -f -- "${temp_file}"
    return 1
}

# Exporta una cuenta en aislamiento: atributos, identidades, firmas, fuentes de
# datos y membresías. Una sola lectura completa sustituye varias consultas de
# atributos individuales del script original.
export_one_account() {
    local object_id="$1"
    local uuid="$2"
    local account_dir error_file failed=0
    account_dir="${STAGING_DIR}/zimbra/accounts/${object_id}"
    error_file="${account_dir}/errors.log"
    [[ "${object_id}" =~ ^[0-9]{8}$ ]] || return 1
    rm -f -- "${CHECKPOINT_DIR}/${object_id}.sha256" "${STAGING_DIR}/status/accounts/${object_id}.ok" || return 1
    rm -rf -- "${account_dir}" || return 1
    mkdir -p -- "${account_dir}" || return 1
    : >"${error_file}" || return 1

    capture_account_attributes "${account_dir}/account.attrs" "${error_file}" \
        "${ZMPROV}" -l ga "${uuid}" || failed=1
    capture_account_component "${account_dir}/identities.attrs" "${error_file}" \
        "${ZMPROV}" -l gid "${uuid}" || failed=1
    capture_account_component "${account_dir}/signatures.attrs" "${error_file}" \
        "${ZMPROV}" -l gsig "${uuid}" || failed=1
    capture_account_component "${account_dir}/data-sources.attrs" "${error_file}" \
        "${ZMPROV}" -l gds "${uuid}" || failed=1
    capture_account_component "${account_dir}/memberships.txt" "${error_file}" \
        "${ZMPROV}" -l gam "${uuid}" || failed=1

    if ((failed == 0)) && [[ "$(account_uuid "${account_dir}/account.attrs" | tr 'A-F' 'a-f')" == "${uuid}" ]]; then
        [[ -s "${error_file}" ]] || rm -f -- "${error_file}" || return 1
        {
            date -u +'%Y-%m-%dT%H:%M:%SZ' && account_checksums "${object_id}"
        } >"${CHECKPOINT_DIR}/${object_id}.sha256.part" || return 1
        mv -T -- "${CHECKPOINT_DIR}/${object_id}.sha256.part" "${CHECKPOINT_DIR}/${object_id}.sha256" || return 1
        return 0
    fi

    : >"${STAGING_DIR}/status/accounts/${object_id}.failed"
    return 1
}

# Espera un lote de procesos en paralelo sin ocultar códigos de error. Los
# detalles se contabilizan mediante archivos de estado, no variables compartidas.
wait_account_batch() {
    local pid
    BATCH_SUCCESSFUL=0
    BATCH_FAILED=0
    for pid in "$@"; do
        if wait "${pid}"; then
            ((BATCH_SUCCESSFUL += 1))
        else
            ((BATCH_FAILED += 1))
        fi
    done
}

# Procesa cuentas con concurrencia acotada. El valor predeterminado de dos reduce
# el tiempo sin lanzar una tormenta de procesos contra LDAP en servidores pequeños.
export_accounts() {
    local object_id account uuid total processed=0 successful=0 failed=0
    local -a batch_pids=()
    if ((INCLUDE_PASSWORD_HASHES == 1)); then
        mkdir -p -- "${SENSITIVE_DIR}/password-hashes"
    fi
    total="$(awk 'NF {count++} END {print count+0}' "${CHECKPOINT_DIR}/accounts.tsv")"
    log_msg "INFO" "Verificando ${total} cuentas con concurrencia ${JOBS}."
    PROGRESS_LAST_PERCENT=-1
    show_account_progress 0 "${total}" 0 0

    while IFS=$'\t' read -r account uuid; do
        [[ -n "${account}" ]] || continue
        ((processed += 1))
        printf -v object_id '%08d' "${processed}"
        (
            trap - EXIT ERR INT TERM
            if ! account_is_valid "${object_id}" "${uuid}"; then
                export_one_account "${object_id}" "${uuid}" || exit 1
            fi
            : >"${STAGING_DIR}/status/accounts/${object_id}.ok" || exit 1
            rm -f -- "${STAGING_DIR}/status/accounts/${object_id}.failed" || exit 1
            if ((INCLUDE_PASSWORD_HASHES == 1)); then
                capture_account_component "${SENSITIVE_DIR}/password-hashes/${object_id}.attrs" /dev/null \
                    "${ZMPROV}" -l ga "${uuid}" userPassword || exit 1
            fi
        ) &
        batch_pids+=("$!")

        if ((${#batch_pids[@]} >= JOBS)); then
            wait_account_batch "${batch_pids[@]}"
            batch_pids=()
            successful=$((successful + BATCH_SUCCESSFUL))
            failed=$((failed + BATCH_FAILED))
            show_account_progress "${processed}" "${total}" "${successful}" "${failed}"
        fi
    done <"${CHECKPOINT_DIR}/accounts.tsv"

    if ((${#batch_pids[@]} > 0)); then
        wait_account_batch "${batch_pids[@]}"
        successful=$((successful + BATCH_SUCCESSFUL))
        failed=$((failed + BATCH_FAILED))
    fi

    show_account_progress "${total}" "${total}" "${successful}" "${failed}"

    local failed_count
    failed_count="${failed}"
    ((failed_count == 0)) || die "Fallaron ${failed_count} cuentas; no se publicará un backup parcial."
}

# Produce una vista de localconfig en la que se sustituyen valores cuyo nombre
# sugiere secreto. Evita guardar primero una copia sin redactar.
export_redacted_localconfig() {
    local output_file temp_file
    output_file="${STAGING_DIR}/zimbra/global/localconfig-redacted.txt"
    temp_file="${output_file}.part"
    if timeout --signal=TERM --kill-after=15s "${COMMAND_TIMEOUT_SECONDS}s" \
        "${ZMLOCALCONFIG}" 2>>"${LOG_FILE}" | awk '
        {
            split($0, parts, " = ")
            key = tolower(parts[1])
            if (key ~ /(password|secret|credential|token|private|key)/) {
                print parts[1] " = <redacted>"
            } else {
                print $0
            }
        }
    ' >"${temp_file}"; then
        mv -- "${temp_file}" "${output_file}"
    else
        rm -f -- "${temp_file}"
        record_warning "localconfig redactado" "no fue posible leer o filtrar zmlocalconfig"
    fi
}

# Captura versión, estado y contexto del nodo sin modificar servicios. Los
# comandos no aplicables se registran como advertencias.
export_runtime_context() {
    printf '%s\n' "${ZIMBRA_VERSION}" >"${STAGING_DIR}/system/context/zimbra-version.txt"
    printf '%s\n' "${UBUNTU_VERSION}" >"${STAGING_DIR}/system/context/ubuntu-version.txt"
    printf '%s\n' "${HOST_FQDN}" >"${STAGING_DIR}/system/context/hostname-fqdn.txt"

    capture_optional "estado de servicios Zimbra" "${STAGING_DIR}/system/context/zmcontrol-status.txt" \
        "${ZMCONTROL}" status
    capture_optional "kernel" "${STAGING_DIR}/system/context/uname.txt" uname -a
    capture_optional "reloj del sistema" "${STAGING_DIR}/system/context/timedatectl.txt" timedatectl status
    capture_optional "capacidad de archivosystems" "${STAGING_DIR}/system/context/filesystems-space.txt" df -PT
    capture_optional "inodos de archivosystems" "${STAGING_DIR}/system/context/filesystems-inodes.txt" df -Pi
    capture_optional "puertos en escucha" "${STAGING_DIR}/system/context/listening-ports.txt" ss -lntup
    # El formato pertenece a dpkg-query; no expandir variables del shell.
    # shellcheck disable=SC2016
    capture_optional "paquetes instalados" "${STAGING_DIR}/system/context/packages.tsv" \
        dpkg-query -W '-f=${binary:Package}\t${Version}\t${Architecture}\n'
    capture_optional "paquetes retenidos" "${STAGING_DIR}/system/context/apt-holds.txt" apt-mark showhold
    capture_optional "crontab de zimbra" "${STAGING_DIR}/system/context/zimbra-crontab.txt" crontab -l
    capture_optional "estado UFW" "${STAGING_DIR}/system/context/ufw-status.txt" ufw status verbose
    capture_optional "estado iptables IPv4" "${STAGING_DIR}/system/context/iptables-v4.rules" iptables-save
    capture_optional "estado iptables IPv6" "${STAGING_DIR}/system/context/iptables-v6.rules" ip6tables-save
    capture_optional "estado nftables" "${STAGING_DIR}/system/context/nftables.rules" nft list ruleset
    capture_optional "estado Fail2ban" "${STAGING_DIR}/system/context/fail2ban-status.txt" fail2ban-client status

    if [[ -x "${ZMZIMLETCTL}" ]]; then
        capture_optional "inventario de Zimlets" "${STAGING_DIR}/zimbra/global/zimlets.txt" \
            "${ZMZIMLETCTL}" listZimlets
    else
        record_warning "inventario de Zimlets" "zmzimletctl no está instalado en este nodo"
    fi
    export_redacted_localconfig
}

# Copia solo archivos regulares y legibles bajo rutas permitidas. No sigue
# enlaces de directorio, no usa sudo y registra lo omitido para que un operador
# root pueda completar el inventario por un canal controlado.
copy_allowed_system_path() {
    local source_path="$1"
    local inventory_file="${STAGING_DIR}/system/system-config-inventory.tsv"
    local source_file relative_path destination_file copied=0 failed=0

    if [[ ! -e "${source_path}" && ! -L "${source_path}" ]]; then
        printf '%s\tabsent\n' "${source_path}" >>"${inventory_file}"
        return 0
    fi

    if [[ -f "${source_path}" || -L "${source_path}" ]]; then
        relative_path="${source_path#/}"
        destination_file="${STAGING_DIR}/system/files/${relative_path}"
        mkdir -p -- "${destination_file%/*}"
        if [[ -r "${source_path}" ]] && cp -L --preserve=timestamps -- "${source_path}" "${destination_file}" 2>>"${LOG_FILE}"; then
            printf '%s\tcopied\n' "${source_path}" >>"${inventory_file}"
        else
            printf '%s\tunreadable_or_failed\n' "${source_path}" >>"${inventory_file}"
        fi
        return 0
    fi

    while IFS= read -r -d '' source_file; do
        relative_path="${source_file#/}"
        destination_file="${STAGING_DIR}/system/files/${relative_path}"
        mkdir -p -- "${destination_file%/*}"
        if cp --preserve=timestamps -- "${source_file}" "${destination_file}" 2>>"${LOG_FILE}"; then
            ((copied += 1))
        else
            ((failed += 1))
        fi
    done < <(find "${source_path}" -xdev -type f -readable -print0 2>>"${LOG_FILE}")
    printf '%s\tcopied=%d;failed=%d\n' "${source_path}" "${copied}" "${failed}" >>"${inventory_file}"
}

# Incluye una lista permitida de configuración Ubuntu, firewall, Fail2ban, red,
# tiempo y logging. El alcance no incluye claves privadas ni credenciales SSH.
export_system_configuration() {
    ((INCLUDE_SYSTEM_CONFIG == 1)) || return 0
    log_msg "INFO" "Copiando configuración de sistema legible sin elevar privilegios."
    printf 'path\tstatus\n' >"${STAGING_DIR}/system/system-config-inventory.tsv"

    local -a allowed_paths=(
        /etc/hosts
        /etc/hostname
        /etc/nsswitch.conf
        /etc/os-release
        /etc/resolv.conf
        /etc/apt/sources.list
        /etc/apt/sources.list.d
        /etc/ufw
        /etc/iptables
        /etc/nftables.conf
        /etc/fail2ban
        /etc/netplan
        /etc/systemd/resolved.conf
        /etc/systemd/timesyncd.conf
        /etc/chrony
        /etc/chrony.conf
        /etc/ntp.conf
        /etc/logrotate.d/zimbra
        /etc/sysctl.conf
        /etc/sysctl.d
    )
    local path
    for path in "${allowed_paths[@]}"; do
        copy_allowed_system_path "${path}"
    done
}

# Integra los hashes exportados en el árbol final. El directorio de trabajo se
# borra ante cualquier salida anormal. En modo de emergencia V3 ese árbol puede
# publicarse sin cifrado únicamente tras la aceptación explícita del riesgo.
finalize_sensitive_scope() {
    ((INCLUDE_PASSWORD_HASHES == 1)) || return 0
    [[ -d "${SENSITIVE_DIR}/password-hashes" ]] || die "No se creó el área temporal de hashes."
    mkdir -p -- "${STAGING_DIR}/zimbra/sensitive"
    mv -- "${SENSITIVE_DIR}/password-hashes" "${STAGING_DIR}/zimbra/sensitive/password-hashes"
    rmdir -- "${SENSITIVE_DIR}"
    SENSITIVE_DIR=""
}

# Escapa cadenas cortas para producir un manifest JSON válido sin depender de
# bibliotecas externas en el servidor.
json_escape() {
    local value="$1"
    value="${value//\\/\\\\}"
    value="${value//\"/\\\"}"
    value="${value//$'\n'/\\n}"
    value="${value//$'\r'/\\r}"
    value="${value//$'\t'/\\t}"
    printf '%s' "${value}"
}

# Genera el manifest versionado con entorno, alcance, conteos y resultado. No
# incluye nombres de cuentas para minimizar exposición en catálogos externos.
write_manifest() {
    local end_utc account_count domain_count server_count list_count resource_count
    local warning_count file_count include_hashes_json include_system_json encrypted_json
    local protection_mode plaintext_hashes_json plaintext_hash_risk_accepted_json
    end_utc="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"
    account_count="$(awk 'END {print (NR > 0 ? NR - 1 : 0)}' "${STAGING_DIR}/inventory/accounts-index.tsv")"
    domain_count="$(awk 'END {print (NR > 0 ? NR - 1 : 0)}' "${STAGING_DIR}/inventory/domains-index.tsv")"
    server_count="$(awk 'END {print (NR > 0 ? NR - 1 : 0)}' "${STAGING_DIR}/inventory/servers-index.tsv")"
    list_count="$(awk 'END {print (NR > 0 ? NR - 1 : 0)}' "${STAGING_DIR}/inventory/distribution-lists-index.tsv")"
    if [[ -f "${STAGING_DIR}/inventory/calendar-resources-index.tsv" ]]; then
        resource_count="$(awk 'END {print (NR > 0 ? NR - 1 : 0)}' "${STAGING_DIR}/inventory/calendar-resources-index.tsv")"
    else
        resource_count=0
    fi
    warning_count="$(awk 'END {print (NR > 0 ? NR - 1 : 0)}' "${ISSUES_FILE}")"
    file_count="$(find "${STAGING_DIR}" -type f ! -name MANIFEST.json ! -name SHA256SUMS | wc -l | awk '{print $1}')"
    ((INCLUDE_PASSWORD_HASHES == 1)) && include_hashes_json=true || include_hashes_json=false
    ((INCLUDE_SYSTEM_CONFIG == 1)) && include_system_json=true || include_system_json=false
    [[ -n "${GPG_RECIPIENT}" ]] && encrypted_json=true || encrypted_json=false
    [[ -n "${GPG_RECIPIENT}" ]] && protection_mode="gpg" || protection_mode="plaintext"
    if ((INCLUDE_PASSWORD_HASHES == 1)) && [[ -z "${GPG_RECIPIENT}" ]]; then
        plaintext_hashes_json=true
    else
        plaintext_hashes_json=false
    fi
    ((ACCEPT_PLAINTEXT_PASSWORD_HASH_RISK == 1)) && plaintext_hash_risk_accepted_json=true || plaintext_hash_risk_accepted_json=false

    cat >"${STAGING_DIR}/MANIFEST.json" <<EOF
{
  "schema_version": "1.1",
  "backup_id": "$(json_escape "${BACKUP_ID}")",
  "backup_type": "zimbra-ose-logical-configuration",
  "zimbra_profile": "$(json_escape "${BACKUP_PROFILE}")",
  "script": {"name": "$(json_escape "${SCRIPT_NAME}")", "version": "${SCRIPT_VERSION}"},
  "status": "complete",
  "started_utc": "${BACKUP_STARTED_UTC}",
  "capture_attempts": ${ATTEMPT},
  "capture_consistency": "logical-capture-over-time",
  "completed_utc": "${end_utc}",
  "host_fqdn": "$(json_escape "${HOST_FQDN}")",
  "ubuntu_version": "$(json_escape "${UBUNTU_VERSION}")",
  "zimbra_version": "$(json_escape "${ZIMBRA_VERSION}")",
  "scope": {
    "mailbox_content": false,
    "logical_configuration": true,
    "password_hashes": ${include_hashes_json},
    "password_history": false,
    "system_configuration": ${include_system_json}
  },
  "counts": {
    "accounts": ${account_count},
    "domains": ${domain_count},
    "servers": ${server_count},
    "distribution_lists": ${list_count},
    "calendar_resources": ${resource_count},
    "warnings": ${warning_count},
    "files_before_manifest": ${file_count}
  },
  "integrity": {"algorithm": "SHA-256", "index": "SHA256SUMS"},
  "protection": {
    "mode": "${protection_mode}",
    "archive_encrypted_with_gpg": ${encrypted_json},
    "password_hashes_stored_plaintext": ${plaintext_hashes_json},
    "plaintext_password_hash_risk_accepted": ${plaintext_hash_risk_accepted_json},
    "archive_file_attributes": {
      "policy": "${ARCHIVE_PERMISSIONS_POLICY}",
      "owner_uid": 0,
      "owner_gid": 0,
      "group_other_access": false
    }
  },
  "restore_requires": "runbook version-aware and validation in an isolated lab"
}
EOF
    printf 'complete\t%s\n' "${end_utc}" >"${STAGING_DIR}/RUN_STATUS.tsv"
}

# Calcula y verifica SHA-256 de todos los artefactos cerrados. El índice no se
# incluye a sí mismo para evitar una referencia circular.
generate_and_verify_checksums() {
    (
        cd "${STAGING_DIR}"
        # El índice de salida está excluido explícitamente del conjunto de entrada.
        # shellcheck disable=SC2094
        find . -type f ! -name SHA256SUMS -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum >SHA256SUMS
        sha256sum -c SHA256SUMS >/dev/null
    ) || die "Falló la generación o verificación de checksums."
    LOG_FROZEN=1
}

# Verifica que una tabla tar no contenga rutas absolutas ni componentes '..'.
validate_tar_members() {
    local archive_file="$1"
    tar -tzf "${archive_file}" | awk '
        /^\// {bad = 1}
        /(^|\/)\.\.($|\/)/ {bad = 1}
        END {exit bad}
    '
}

# Crea TAR privado con metadatos root, sin chown ni modificar bytes del staging.
# Entrada: .part exclusivo de esta corrida; requiere raíces validadas por main.
# Salida: TAR o fallo; no publica ni cifra. No admite rutas ajenas o preexistentes.
create_private_archive() {
    local archive_file="$1"
    [[ "${BACKUP_ROOT}" == /* && "${STAGING_PARENT}" == /* ]] || die "Raíces TAR no absolutas."
    [[ "${BACKUP_ID}" =~ ^BackupConfig-zimbra(88|101)-v3-[A-Za-z0-9._-]+$ ]] || die "ID TAR no válido."
    [[ "${STAGING_DIR}" == "${STAGING_PARENT}/${BACKUP_ID}" && -d "${STAGING_DIR}" && ! -L "${STAGING_DIR}" ]] ||
        die "Staging TAR fuera de la corrida."
    [[ "$(realpath -e -- "${STAGING_DIR}")" == "${STAGING_DIR}" ]] || die "Staging TAR no canónico."
    [[ "$(realpath -e -- "${BACKUP_ROOT}")" == "${BACKUP_ROOT}" ]] || die "Destino TAR no canónico."
    [[ "${archive_file}" == "${BACKUP_ROOT}/.${BACKUP_ID}.tar.gz.part" && ! -e "${archive_file}" && ! -L "${archive_file}" ]] ||
        die "Salida TAR fuera de alcance o ya existente."
    tar --owner=0 --group=0 --numeric-owner --mode='u=rwX,go=,a-s,a-t' \
        -C "${STAGING_PARENT}" -czf "${archive_file}" -- "${BACKUP_ID}"
}

# Empaqueta desde el mismo filesystem, valida la estructura y publica mediante
# rename. Si se indicó GPG, el único artefacto final contiene datos cifrados.
# Selecciona el nombre de publicación según la protección original.
set_publication_paths() {
    FINAL_ARCHIVE="${BACKUP_ROOT}/${BACKUP_ID}.tar.gz"
    if [[ -n "${GPG_RECIPIENT}" ]]; then
        FINAL_ARCHIVE+=".gpg"
    fi
    PUBLISH_PART="${BACKUP_ROOT}/.${FINAL_ARCHIVE##*/}.part"
}

# Calcula un checksum con el nombre final, incluso si lee la parte privada.
publication_checksum() {
    local hash
    hash="$(sha256sum <"$1")" || return 1
    printf '%s  %s\n' "${hash%% *}" "${FINAL_ARCHIVE##*/}"
}

# Valida artefactos existentes sin seguir enlaces ni leer nombres del checksum.
validate_publication_paths() {
    local path mode other="${BACKUP_ROOT}/${BACKUP_ID}.tar.gz"
    [[ "${other}" != "${FINAL_ARCHIVE}" ]] || other+=".gpg"
    for path in "${FINAL_ARCHIVE}" "${FINAL_ARCHIVE}.sha256" "${PUBLISH_PART}" \
        "${BACKUP_ROOT}/.${BACKUP_ID}.tar.gz.part" "${BACKUP_ROOT}/.${FINAL_ARCHIVE##*/}.sha256.part"; do
        if [[ -e "${path}" || -L "${path}" ]]; then
            [[ -f "${path}" && ! -L "${path}" ]] || die "Artefacto de publicación inseguro."
            mode="$(stat -c '%u:%a:%h' -- "${path}")" || die "No se pudo inspeccionar la publicación."
            [[ "${mode}" == "${EUID}:600:1" ]] || die "Propietario, modo o enlaces de publicación inseguros."
        fi
    done
    [[ ! -e "${other}" && ! -L "${other}" && ! -e "${other}.sha256" && ! -L "${other}.sha256" ]] ||
        die "Existe una salida con otra protección para este ID."
}

# Marca publicada la pareja verificada y retira solo el staging validado.
finish_publication() {
    RUN_PUBLISHED=1
    if [[ -d "${STAGING_DIR}" ]]; then
        [[ "${STAGING_DIR}" == "${WORK_ROOT}/${BACKUP_ID}" && ! -L "${STAGING_DIR}" ]] ||
            die "Se rechazó la limpieza por una ruta de trabajo inesperada."
        cleanup_sensitive_temporaries || die "No se pudieron retirar los temporales sensibles."
        rm -rf -- "${STAGING_DIR}" || die "No se pudo retirar el área publicada."
    fi
    log_msg "INFO" "Backup publicado y checksum verificado: ${FINAL_ARCHIVE}"
}

# Reconoce la pareja final o completa el último rename con un registro válido.
# Devuelve 1 únicamente cuando todavía no se publicó el checksum.
reconcile_publication() {
    local computed journal="${CHECKPOINT_DIR}/publish.sha256"
    validate_publication_paths
    if [[ -f "${FINAL_ARCHIVE}" ]]; then
        computed="$(publication_checksum "${FINAL_ARCHIVE}")" || die "No se pudo leer el respaldo publicado."
        [[ -f "${FINAL_ARCHIVE}.sha256" ]] &&
            cmp -s -- "${FINAL_ARCHIVE}.sha256" <(printf '%s\n' "${computed}") ||
            die "El checksum de la salida publicada falta o difiere."
        if [[ -d "${STAGING_DIR}" ]]; then
            cmp -s -- "${FINAL_ARCHIVE}.sha256" "${journal}" ||
                die "El archivo publicado no corresponde al registro de esta ejecución."
        fi
    elif [[ -f "${FINAL_ARCHIVE}.sha256" ]]; then
        [[ -f "${journal}" && -f "${PUBLISH_PART}" ]] &&
            cmp -s -- "${FINAL_ARCHIVE}.sha256" "${journal}" ||
            die "Checksum huérfano sin parte registrada. Conservar para conciliación."
        computed="$(publication_checksum "${PUBLISH_PART}")" || die "No se pudo leer la parte publicada."
        cmp -s -- "${journal}" <(printf '%s\n' "${computed}") ||
            die "La parte registrada no coincide con su checksum."
        if ((DRY_RUN == 1)); then
            printf 'ID %s. Parte verificada, pendiente de publicación.\n' "${BACKUP_ID}"
            return 0
        fi
        publish_move "${PUBLISH_PART}" "${FINAL_ARCHIVE}"
    else
        return 1
    fi
    if ((DRY_RUN == 1)); then
        printf 'ID %s. Respaldo publicado y checksum verificado.\n' "${BACKUP_ID}"
    else
        finish_publication
    fi
}

# Instala un archivo sin sustituir otro, verificando que el movimiento ocurrió.
publish_move() {
    mv -Tn -- "$1" "$2" && [[ ! -e "$1" ]] || die "Colisión o fallo durante la publicación."
}

# Empaqueta, verifica, cifra y publica primero el checksum y luego el archivo.
publish_archive() {
    local plain_part="${BACKUP_ROOT}/.${BACKUP_ID}.tar.gz.part"
    local checksum_part="${BACKUP_ROOT}/.${FINAL_ARCHIVE##*/}.sha256.part"
    local journal="${CHECKPOINT_DIR}/publish.sha256"
    validate_publication_paths
    [[ ! -e "${FINAL_ARCHIVE}" && ! -e "${FINAL_ARCHIVE}.sha256" ]] ||
        die "El destino final ya existe."
    log_msg "INFO" "TAR con política ${ARCHIVE_PERMISSIONS_POLICY}: UID/GID 0:0 y permisos privados."
    create_private_archive "${plain_part}" || die "No se pudo crear el TAR privado."
    [[ -s "${plain_part}" ]] && validate_tar_members "${plain_part}" ||
        die "TAR vacío o con rutas inseguras."
    if [[ -n "${GPG_RECIPIENT}" ]]; then
        gpg --batch --yes --trust-model always --recipient "${GPG_RECIPIENT}" \
            --output "${PUBLISH_PART}" --encrypt "${plain_part}" || die "Falló el cifrado GPG."
        [[ -s "${PUBLISH_PART}" ]] && gpg --batch --list-packets "${PUBLISH_PART}" >/dev/null 2>&1 ||
            die "El contenedor GPG no es legible."
        rm -f -- "${plain_part}"
    else
        log_msg "WARN" "Publicando archivo SIN CIFRAR por autorización explícita."
    fi
    publication_checksum "${PUBLISH_PART}" >"${checksum_part}"
    cp -- "${checksum_part}" "${journal}.part"
    mv -T -- "${journal}.part" "${journal}"
    publish_move "${checksum_part}" "${FINAL_ARCHIVE}.sha256"
    publish_move "${PUBLISH_PART}" "${FINAL_ARCHIVE}"
    reconcile_publication || die "No se pudo comprobar la publicación."
}

# Presenta el plan efectivo sin crear el destino ni consultar datos sensibles.
show_dry_run_plan() {
    log_msg "INFO" "DRY-RUN correcto para ${HOST_FQDN}."
    log_msg "INFO" "Versión detectada: ${ZIMBRA_VERSION}"
    log_msg "INFO" "Perfil aplicado: ${BACKUP_PROFILE}."
    log_msg "INFO" "Destino previsto: ${BACKUP_ROOT}"
    log_msg "INFO" "Trabajo previsto: ${WORK_ROOT}; lock: ${LOCK_ROOT}; logs: ${LOG_ROOT}."
    log_msg "INFO" "Exigir punto de montaje: ${REQUIRE_MOUNTPOINT}."
    log_msg "INFO" "Concurrencia: ${JOBS}; timeout: ${COMMAND_TIMEOUT_SECONDS}s; mínimo libre: ${MIN_FREE_MIB} MiB."
    log_msg "INFO" "Hashes: ${INCLUDE_PASSWORD_HASHES}; configuración /etc: ${INCLUDE_SYSTEM_CONFIG}."
    log_msg "INFO" "Política del TAR: ${ARCHIVE_PERMISSIONS_POLICY}; extraer como root conservando UID/GID numéricos."
    if ((INCLUDE_PASSWORD_HASHES == 1)) && [[ -z "${GPG_RECIPIENT}" ]]; then
        log_msg "WARN" "Plan de emergencia: hashes de contraseña dentro de un archivo SIN CIFRAR."
    fi
}

# Abre el ID original o reconoce una publicación completa. 1 indica trabajo pendiente.
resume_workspace() {
    BACKUP_ID="${RESUME_ID}"
    STAGING_PARENT="${WORK_ROOT}"
    STAGING_DIR="${WORK_ROOT}/${BACKUP_ID}"
    set_workspace_paths
    set_publication_paths
    if [[ -e "${STAGING_DIR}" || -L "${STAGING_DIR}" ]]; then
        LOG_FILE=""
        OPERATION_LOG_FILE=""
        open_partial_workspace
        if ((DRY_RUN == 0)); then
            set_workspace_paths
        fi
    else
        # Sin staging, el log externo no se modifica y solo se verifica la pareja.
        LOG_FILE=""
        OPERATION_LOG_FILE=""
    fi
    if reconcile_publication; then
        return 0
    fi
    [[ -d "${STAGING_DIR}" ]] || die "ID sin área parcial ni respaldo publicado."
    if ((DRY_RUN == 1)); then
        freeze_accounts
        show_resume_plan
        return 0
    fi
    RUN_PREPARED=1
    cleanup_sensitive_temporaries || die "No se pudieron retirar los temporales sensibles."
    rm -f -- "${CHECKPOINT_DIR}/publish.sha256" "${CHECKPOINT_DIR}/publish.sha256.part" ||
        die "No se pudo reiniciar el registro de publicación."
    return 1
}

# Captura las secciones con dependencias compartidas y publica su catálogo.
capture_shared_configuration() {
    if shared_is_valid; then
        log_msg "INFO" "Configuración compartida reutilizada tras verificar SHA-256."
        return
    fi
    reset_shared_capture
    show_phase_progress 3 "Capturando contexto operativo del nodo."
    export_runtime_context
    show_phase_progress 4 "Exportando configuración global y COS."
    export_global_configuration
    show_phase_progress 5 "Exportando topología y atributos de servidores."
    export_servers
    show_phase_progress 6 "Exportando dominios y sus atributos."
    export_domains
    show_phase_progress 7 "Exportando listas de distribución y miembros."
    export_distribution_lists
    show_phase_progress 8 "Exportando recursos de calendario."
    export_calendar_resources
    show_phase_progress 9 "Capturando configuración opcional del sistema."
    export_system_configuration
    date -u +'%Y-%m-%dT%H:%M:%SZ' >"${CHECKPOINT_DIR}/shared-captured-utc"
    shared_checksums >"${CHECKPOINT_DIR}/shared.sha256.part"
    mv -T -- "${CHECKPOINT_DIR}/shared.sha256.part" "${CHECKPOINT_DIR}/shared.sha256"
}

# Orquesta validación, bloqueo, captura reanudable, integridad y publicación.
main() {
    parse_args "$@"
    show_phase_progress 1 "Validando argumentos, usuario, edición y versión."
    validate_options
    validate_zimbra_environment
    pin_recipient

    if ((DRY_RUN == 1)) && [[ -z "${RESUME_ID}" ]]; then
        show_dry_run_plan
        show_phase_progress 12 "Dry-run finalizado sin crear archivos."
        return 0
    fi

    show_phase_progress 2 "Validando el destino y el bloqueo."
    validate_backup_root
    validate_operational_roots
    lock_workspace
    if [[ -z "${RESUME_ID}" ]]; then
        prepare_workspace
        set_publication_paths
        validate_publication_paths
    elif resume_workspace; then
        return 0
    fi

    start_attempt
    log_msg "INFO" "Respaldo ${BACKUP_ID}, intento ${ATTEMPT}, versión ${SCRIPT_VERSION}."
    freeze_accounts
    capture_shared_configuration
    show_phase_progress 10 "Exportando cuentas y objetos asociados."
    export_accounts
    freeze_accounts
    finalize_sensitive_scope
    show_phase_progress 11 "Generando manifest y verificando integridad."
    write_manifest
    generate_and_verify_checksums
    show_phase_progress 12 "Empaquetando, cifrando y publicando el backup."
    publish_archive
}

# Permite cargar las funciones en pruebas unitarias sin iniciar un backup.
if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
