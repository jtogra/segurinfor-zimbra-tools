#!/usr/bin/env bash
# Programa: backup_mensajes_zimbra.sh
# Versión: 2.5.4; bundle: 1.0.0-rc1
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA
# País: Ecuador
# SPDX-License-Identifier: MPL-2.0
# Respaldo lógico por componentes para Zimbra OSE 8.8.15 y 10.1 (2.5.4).
# El perfil se detecta con zmcontrol -v y /etc/os-release contra perfiles_zimbra.tsv.
# No respalda configuración global, no copia a NAS ni realiza restauraciones.

set -Eeuo pipefail
IFS=$'\n\t'
umask 077

readonly SCRIPT_VERSION="2.5.4"
readonly PREVIOUS_RUN_VERSIONS=("2.5.0-rc1" "2.5.1-rc1" "2.5.2-rc1" "2.5.3-rc1")
readonly AUTHORIZED_BACKUP_ROOT="/opt/backup_tools/datos/buzones"
readonly ZIMBRA_BIN="/opt/zimbra/bin"
readonly ZMCONTROL="${ZIMBRA_BIN}/zmcontrol"
readonly ZMPROV="${ZIMBRA_BIN}/zmprov"
readonly ZMMAILBOX="${ZIMBRA_BIN}/zmmailbox"
readonly DEFAULT_TIMEOUT_SECONDS=7200
readonly CAPACITY_TIMEOUT_SECONDS=120
readonly MINIMUM_FREE_BYTES=$((10 * 1024 * 1024 * 1024))
readonly MINIMUM_FREE_INODES=100
readonly V2_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly V2_HELPER="${V2_DIR}/backup_mensajes_v2_support.py"
readonly V2_COMPONENT_HELPER="${V2_DIR}/backup_mensajes_v2_components.py"
readonly PROFILE_TABLE="${V2_DIR}/perfiles_zimbra.tsv"
readonly COMPONENT_ORDER="messages,contacts,calendars,tasks,signatures,filters,tags"
readonly ARTIFACT_FORMAT="account-bundle-v1"
ATTEMPT_DIR=""
ACTIVE_PID=""
PHASE="inicio"
ACCOUNT_ID="global"
FILESYSTEM_ID=""
COMMAND_RC=0
COMMAND_CATEGORY=""
MEASURED_BYTES=""
PROCESSED_ACCOUNTS=0
declare -A SIZES=()
declare -A READY=()
# V2: conserva exportación TGZ, menús y perfiles de versión.
# Cada fallo por cuenta es un resultado explícito; los fallos globales de
# almacenamiento/journal detienen el lote conservando todos los pendientes.
# Los parciales se conservan para diagnóstico, nunca se publican como éxitos.

BACKUP_ROOT="${AUTHORIZED_BACKUP_ROOT}"
BACKUP_PROFILE=""
REQUESTED_PROFILE=""
TECHNICAL_ACCOUNTS_FILE=""
ACCOUNTS_FILE=""
REQUESTED_NOT_FOUND=0
RESUME_ID=""
SCOPE=""
SCOPE_DAYS=""
COMPONENTS="all"
COMPONENTS_SET=0
DOMAIN_FILTER=""
CUT_OFF_UTC=""
CUT_OFF_EPOCH_MS=""
PROTECTION=""
GPG_RECIPIENT=""
PLAINTEXT_RISK_ACCEPTED=0
ACCEPT_UNVERIFIED_ZIMBRA10=0
ACCEPT_UNVERIFIED_UBUNTU18=0
DETECTED_ZIMBRA_VERSION=""
EXPORT_TIMEOUT_SECONDS="${DEFAULT_TIMEOUT_SECONDS}"
RUN_ID=""
RECORD_VERSION="${SCRIPT_VERSION}"
RUN_DIR=""
RUNS_DIR=""
LOCK_FILE=""
LOCK_FD=""
LOG_FILE=""
CURRENT_PART=""
TOTAL_ACCOUNTS=0
COMPLETED_ACCOUNTS=0
FAILED_ACCOUNTS=0
TOTAL_MAILBOX_BYTES=0
REQUIRED_BYTES=0
ACTUAL_BACKED_UP_BYTES=0

usage() {
    cat <<'EOF'
Uso:
  backup_mensajes_zimbra.sh [opciones]

Detecta el perfil de Zimbra/Ubuntu en perfiles_zimbra.tsv. Si faltan el alcance
o la protección, los pregunta por menú; con --scope y --protection gpg no abre
menús. La herramienta debe ejecutarse como usuario zimbra.

Opciones:
  --backup-root RUTA             /opt/backup_tools/datos/buzones (defecto).
                                También acepta /opt/backupZimbra26 y /opt/backupZimbra.
  --technical-accounts-file RUTA Archivo con una cuenta técnica exacta por línea.
  --accounts-file RUTA           Respalda solo las cuentas de este archivo (una por
                                línea). Se comprueba que existan en Zimbra; las que
                                no existen van a informes/cuentas_no_encontradas.tsv.
  --resume ID                    Reanuda una ejecución incompleta existente.
  --scope last365|full|days      Alcance temporal de mensajes.
  --days N                       Requerido con --scope days (1 a 3650 días).
  --components all|LISTA        Componentes separados por coma. Predeterminado: all.
                                Admitidos: messages, contacts, calendars, tasks,
                                signatures, filters, tags.
  --domain DOMINIO               Limita una ejecución nueva a un dominio exacto.
  --protection gpg|plain         Evita el menú de protección en una ejecución nueva.
  --gpg-recipient ID             Destinatario ya disponible en el keyring de zimbra.
  --profile ID                   Exige un perfil concreto de perfiles_zimbra.tsv;
                                si no coincide con el detectado, se detiene.
  --accept-unverified-zimbra10   Requerido por el perfil 10.1 hasta validarlo en laboratorio.
  --accept-unverified-ubuntu18   Requerido por GA3869/P45/Ubuntu 18.04 hasta validarlo.
  --timeout SEGUNDOS             Límite por exportación; predeterminado: 7200.
  --help                         Muestra esta ayuda.

Reanudación:
  Use el ID mostrado tras una ejecución parcial. La reanudación conserva el
  alcance, fecha de corte, cifrado e inventario originales; valida SHA-256 y
  omite solo las cuentas ya correctas. No sobrescribe artefactos existentes.
  El servidor debe seguir detectando el mismo perfil que creó la ejecución.
  Esta versión puede reanudar IDs 2.5.0-rc1 conservando la versión registrada
  en el conjunto. No reanuda IDs de otras versiones.
EOF
}

log() {
    local line
    line="$(date -u +'%Y-%m-%dT%H:%M:%SZ') $*"
    printf '%s\n' "${line}" >&2
    [[ -z "${LOG_FILE}" ]] || printf '%s\n' "${line}" >>"${LOG_FILE}"
}

die() {
    local code="$1"
    shift
    log "ERROR: $*"
    exit "${code}"
}

cleanup() {
    if [[ -n "${ACTIVE_PID}" ]]; then
        kill -TERM "${ACTIVE_PID}" 2>/dev/null || true
        wait "${ACTIVE_PID}" 2>/dev/null || true
        ACTIVE_PID=""
    fi
}
interrupted() {
    trap - INT TERM
    cleanup
    if [[ -n "${RUN_DIR}" && -d "${RUN_DIR}/estado" ]]; then
        write_run_state "interrupted" || true
    fi
    exit 130
}
trap cleanup EXIT
trap interrupted INT TERM
unexpected_error() {
    local code="$1" line="$2"
    trap - ERR
    cleanup
    log "ERROR global: código=${code}; línea=${line}; fase=${PHASE}; cuenta=${ACCOUNT_ID}."
    if [[ -n "${RUN_DIR}" && -d "${RUN_DIR}/estado" ]]; then
        write_run_state interrupted || true
        python3 "${V2_HELPER}" reports "${RUN_DIR}" || true
    fi
    exit "${code}"
}
trap 'unexpected_error "$?" "$LINENO"' ERR

require_command() {
    command -v -- "$1" >/dev/null 2>&1 || die 3 "Falta la dependencia requerida: $1"
}

is_safe_run_id() {
    [[ "$1" =~ ^Mensajes-v2-[A-Za-z0-9._-]+-[0-9]{8}T[0-9]{6}Z-[0-9]+-[A-Za-z0-9]+$ ]]
}

is_safe_account() {
    local account="$1"
    local localpart domain
    [[ "${account}" =~ ^[A-Za-z0-9][A-Za-z0-9._+%-]{0,63}@[A-Za-z0-9][A-Za-z0-9.-]{0,251}$ ]] || return 1
    localpart="${account%@*}"
    domain="${account#*@}"
    [[ "${localpart}" != .* && "${localpart}" != *..* ]] || return 1
    is_safe_domain "${domain}"
}

is_safe_domain() {
    local domain="$1"
    [[ "${domain}" != .* && "${domain}" != *. && "${domain}" != *..* ]] || return 1
    [[ "${domain}" =~ ^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+$ ]]
}
canonicalize_existing_directory() {
    local path="$1"
    [[ "${path}" == /* && "${path}" != *$'\n'* && "${path}" != *$'\r'* && "${path}" != *$'\t'* && "${path}" != *\\* ]] || die 2 "Ruta absoluta inválida."
    [[ ! -L "${path}" ]] || die 2 "No se admiten raíces enlazadas."
    [[ -d "${path}" ]] || die 2 "El directorio no existe: ${path}"
    readlink -f -- "${path}"
}

assert_effective_user() {
    [[ "$(id -un)" == "zimbra" ]] || die 2 "Ejecute esta herramienta como el usuario zimbra, no como root."
}

# Entrada: salida de zmcontrol -v, /etc/os-release y perfiles_zimbra.tsv.
# Salida: BACKUP_PROFILE con el único perfil que coincide; cualquier otro caso
# (ninguno, varios, gate no aceptado o perfil distinto al exigido) detiene.
profile_gate_accepted() {
    case "$1" in
        none) return 0 ;;
        --accept-unverified-ubuntu18) (( ACCEPT_UNVERIFIED_UBUNTU18 == 1 )) ;;
        --accept-unverified-zimbra10) (( ACCEPT_UNVERIFIED_ZIMBRA10 == 1 )) ;;
        *) die 2 "perfiles_zimbra.tsv declara un gate desconocido: $1" ;;
    esac
}

assert_supported_platform() {
    local version os_id os_version line id match pattern req_os req_version gate status notice
    local matched_id="" matched_gate="" matched_status="" matched_notice="" matches=0
    [[ -f "${PROFILE_TABLE}" && ! -L "${PROFILE_TABLE}" && -r "${PROFILE_TABLE}" ]] \
        || die 3 "No se encuentra la tabla de perfiles: ${PROFILE_TABLE}"
    version="$("${ZMCONTROL}" -v 2>&1)" || die 2 "No se pudo consultar la versión de Zimbra."
    DETECTED_ZIMBRA_VERSION="$(tr '\n' ' ' <<<"${version}")"
    os_id="$(. /etc/os-release && printf '%s' "${ID:-}")"
    os_version="$(. /etc/os-release && printf '%s' "${VERSION_ID:-}")"
    while IFS= read -r line || [[ -n "${line}" ]]; do
        [[ -z "${line}" || "${line}" == \#* || "${line}" == perfil$'\t'* ]] && continue
        IFS=$'\t' read -r id match pattern req_os req_version gate status notice <<<"${line}"
        [[ -n "${id}" && -n "${pattern}" && -n "${gate}" ]] || die 3 "Fila inválida en perfiles_zimbra.tsv."
        case "${match}" in
            exact) grep -Fqx -- "${pattern}" <<<"${version}" || continue ;;
            regex) [[ "${version}" =~ ${pattern} ]] || continue ;;
            *) die 3 "Tipo de coincidencia inválido en perfiles_zimbra.tsv: ${match}" ;;
        esac
        [[ "${req_os}" == "*" || "${req_os}" == "${os_id}" ]] || continue
        [[ "${req_version}" == "*" || "${req_version}" == "${os_version}" ]] || continue
        matches=$((matches + 1))
        matched_id="${id}"; matched_gate="${gate}"; matched_status="${status}"; matched_notice="${notice}"
    done <"${PROFILE_TABLE}"
    (( matches > 0 )) || die 2 "Versión o sistema no admitido. Detectado: ${DETECTED_ZIMBRA_VERSION}; Ubuntu ${os_version:-desconocido}. Consulte perfiles_zimbra.tsv."
    (( matches == 1 )) || die 3 "Más de un perfil coincide con este servidor; corrija perfiles_zimbra.tsv."
    if [[ -n "${REQUESTED_PROFILE}" && "${REQUESTED_PROFILE}" != "${matched_id}" ]]; then
        die 2 "El perfil exigido (${REQUESTED_PROFILE}) no coincide con el detectado (${matched_id})."
    fi
    profile_gate_accepted "${matched_gate}" \
        || die 2 "El perfil ${matched_id} requiere ${matched_gate} hasta completar el laboratorio."
    BACKUP_PROFILE="${matched_id}"
    log "Perfil detectado: ${BACKUP_PROFILE} (${matched_status}); Ubuntu ${os_version}."
    [[ -z "${matched_notice}" ]] || log "ADVERTENCIA: ${matched_notice}"
}

assert_dependencies() {
    local dependency
    for dependency in "${ZMCONTROL}" "${ZMPROV}" "${ZMMAILBOX}" timeout flock sha256sum tar df find readlink base64 awk sort mktemp findmnt stat numfmt grep tr wc du; do
        [[ -x "${dependency}" || "${dependency}" != /* ]] || die 3 "No se encuentra o no es ejecutable: ${dependency}"
        [[ "${dependency}" == /* ]] || require_command "${dependency}"
    done
    [[ "${PROTECTION}" != "gpg" ]] || require_command gpg
    [[ -r "${V2_COMPONENT_HELPER}" ]] || die 3 "No se encuentra el capturador de componentes ${SCRIPT_VERSION}."
}

normalize_components() {
    local value="$1" item normalized="" separator=""
    local -A selected=()
    local -a requested allowed
    [[ "${value}" != *[[:space:]]* && "${value}" != *$'\n'* && "${value}" != *$'\r'* ]] \
        || die 2 "--components no admite espacios ni controles."
    [[ "${value}" != all ]] || value="${COMPONENT_ORDER}"
    IFS=',' read -r -a requested <<<"${value}"
    ((${#requested[@]} > 0)) || die 2 "--components requiere al menos un componente."
    IFS=',' read -r -a allowed <<<"${COMPONENT_ORDER}"
    for item in "${requested[@]}"; do
        printf '%s\n' "${allowed[@]}" | grep -Fqx -- "${item}" \
            || die 2 "Componente no válido: ${item}."
        [[ -z "${selected[${item}]:-}" ]] || die 2 "Componente duplicado: ${item}."
        selected["${item}"]=1
    done
    for item in "${allowed[@]}"; do
        if [[ -n "${selected[${item}]:-}" ]]; then
            normalized+="${separator}${item}"; separator=,
        fi
    done
    COMPONENTS="${normalized}"
}

validate_backup_root() {
    local requested_root="${BACKUP_ROOT}"
    BACKUP_ROOT="$(canonicalize_existing_directory "${BACKUP_ROOT}")"
    [[ "${requested_root}" == "${BACKUP_ROOT}" ]] \
        || die 2 "La raíz debe ser una ruta canónica, sin enlaces ni componentes ambiguos."
    [[ "${BACKUP_ROOT}" == "${AUTHORIZED_BACKUP_ROOT}" || "${BACKUP_ROOT}" == /opt/backupZimbra26 || "${BACKUP_ROOT}" == /opt/backupZimbra ]] \
        || die 2 "Raíz no autorizada. Use ${AUTHORIZED_BACKUP_ROOT} o una de las dos raíces heredadas documentadas."
    [[ ! -L "${BACKUP_ROOT}" ]] || die 2 "La raíz de backup no puede ser un enlace simbólico."
    [[ -w "${BACKUP_ROOT}" && -x "${BACKUP_ROOT}" ]] || die 3 "zimbra no puede escribir en ${BACKUP_ROOT}."
    RUNS_DIR="${BACKUP_ROOT}/.runs"
    mkdir -m 700 -p -- "${RUNS_DIR}"
    [[ -d "${RUNS_DIR}" && ! -L "${RUNS_DIR}" ]] || die 3 "El directorio de ejecuciones no es seguro."
    LOCK_FILE="${BACKUP_ROOT}/.backup-mensajes-zimbra88.lock"
}

acquire_lock() {
    exec {LOCK_FD}>"${LOCK_FILE}"
    flock -n "${LOCK_FD}" || die 3 "Ya hay una ejecución activa sobre ${BACKUP_ROOT}."
}

validate_technical_accounts_file() {
    [[ -n "${TECHNICAL_ACCOUNTS_FILE}" ]] || die 2 "Indique --technical-accounts-file; no se adivinan cuentas técnicas."
    [[ -f "${TECHNICAL_ACCOUNTS_FILE}" && ! -L "${TECHNICAL_ACCOUNTS_FILE}" ]] \
        || die 2 "El archivo de cuentas técnicas no existe o no es un archivo regular."
    [[ -r "${TECHNICAL_ACCOUNTS_FILE}" ]] || die 2 "No se puede leer el archivo de cuentas técnicas."
    local permission line
    permission="$(stat -c '%a' -- "${TECHNICAL_ACCOUNTS_FILE}")"
    [[ "${permission}" =~ ^[0-7][0-7][0-7]$ ]] || die 2 "No se pudieron comprobar permisos del archivo de cuentas técnicas."
    (( (8#${permission} & 0137) == 0 )) || die 2 "El archivo de cuentas técnicas debe tener permisos 0640 o más restrictivos."
    while IFS= read -r line || [[ -n "${line}" ]]; do
        [[ -z "${line}" || "${line}" == \#* ]] && continue
        is_safe_account "${line}" || die 2 "El archivo de cuentas técnicas contiene una dirección no válida."
    done <"${TECHNICAL_ACCOUNTS_FILE}"
}

validate_accounts_file() {
    [[ -n "${ACCOUNTS_FILE}" ]] || return 0
    [[ -f "${ACCOUNTS_FILE}" && ! -L "${ACCOUNTS_FILE}" ]] \
        || die 2 "El archivo de cuentas a respaldar no existe o no es un archivo regular."
    [[ -r "${ACCOUNTS_FILE}" ]] || die 2 "No se puede leer el archivo de cuentas a respaldar."
    local permission
    permission="$(stat -c '%a' -- "${ACCOUNTS_FILE}")"
    [[ "${permission}" =~ ^[0-7][0-7][0-7]$ ]] || die 2 "No se pudieron comprobar permisos del archivo de cuentas a respaldar."
    (( (8#${permission} & 0137) == 0 )) || die 2 "El archivo de cuentas a respaldar debe tener permisos 0640 o más restrictivos."
    grep -Eqv '^[[:space:]]*(#.*)?$' -- "${ACCOUNTS_FILE}" || die 2 "El archivo de cuentas a respaldar no contiene cuentas."
}

is_technical_account() {
    local account="$1"
    grep -Fqx -- "${account}" "${TECHNICAL_ACCOUNTS_FILE}"
}

choose_scope_interactively() {
    local answer
    printf '\nAlcance del respaldo:\n  1) Solo mensajes de los últimos 365 días\n  2) Todos los mensajes disponibles\n  3) Mensajes de los últimos N días\n' >&2
    read -r -p 'Seleccione 1, 2 o 3: ' answer
    case "${answer}" in
        1) SCOPE="last365"; set_scope ;;
        2) SCOPE="full"; set_scope ;;
        3) SCOPE="days"; read -r -p 'Indique N (1 a 3650): ' SCOPE_DAYS; set_scope ;;
        *) die 2 "Selección de alcance inválida." ;;
    esac
}

# Entrada: alcance y número de días. Salida: corte UTC fijo para esta ejecución.
set_scope() {
    local cutoff_seconds days
    case "${SCOPE}" in
        last365|days)
            if [[ "${SCOPE}" == last365 ]]; then
                [[ -z "${SCOPE_DAYS}" ]] || die 2 "--days solo se admite con --scope days."
                SCOPE_DAYS=365
            fi
            [[ "${SCOPE_DAYS}" =~ ^[1-9][0-9]{0,3}$ ]] && (( 10#${SCOPE_DAYS} <= 3650 )) \
                || die 2 "--days debe ser un entero entre 1 y 3650."
            days=$((10#${SCOPE_DAYS}))
            cutoff_seconds="$(date -u -d "${days} days ago" +'%s')" || die 2 "No se pudo calcular el corte temporal."
            CUT_OFF_EPOCH_MS=$((cutoff_seconds * 1000))
            CUT_OFF_UTC="$(date -u -d "@${cutoff_seconds}" +'%Y-%m-%dT%H:%M:%SZ')"
            ;;
        full)
            [[ -z "${SCOPE_DAYS}" ]] || die 2 "--days solo se admite con --scope days."
            CUT_OFF_UTC=""; CUT_OFF_EPOCH_MS=""
            ;;
        *) die 2 "Alcance no válido." ;;
    esac
}

is_valid_gpg_fingerprint() {
    [[ "$1" =~ ^[A-Fa-f0-9]{40}([A-Fa-f0-9]{24})?$ ]]
}

choose_protection_interactively() {
    local answer confirmation
    printf '\nProtección del contenido:\n  1) GPG (recomendada): cifra cada archivo con una clave pública existente.\n  2) Sin cifrado: requiere un volumen local restringido y aceptación explícita.\n' >&2
    read -r -p 'Seleccione 1 o 2: ' answer
    case "${answer}" in
        1)
            PROTECTION="gpg"
            read -r -p 'Fingerprint GPG del destinatario: ' GPG_RECIPIENT
            is_valid_gpg_fingerprint "${GPG_RECIPIENT}" || die 2 "Indique un fingerprint GPG válido de 40 o 64 caracteres hexadecimales."
            gpg --batch --list-keys -- "${GPG_RECIPIENT}" >/dev/null 2>&1 \
                || die 2 "El destinatario GPG no está disponible para el usuario zimbra."
            ;;
        2)
            PROTECTION="plain"
            read -r -p 'Escriba ACEPTO-RIESGO-DATOS-SENSIBLES para continuar sin cifrado: ' confirmation
            [[ "${confirmation}" == "ACEPTO-RIESGO-DATOS-SENSIBLES" ]] \
                || die 2 "No se aceptó el riesgo de respaldo sin cifrar."
            PLAINTEXT_RISK_ACCEPTED=1
            ;;
        *) die 2 "Selección de protección inválida." ;;
    esac
}

confirm_plaintext_resume_risk() {
    local confirmation
    read -r -p 'Esta reanudación generará nuevos archivos sin cifrar. Escriba ACEPTO-RIESGO-DATOS-SENSIBLES: ' confirmation \
        || die 2 "No se pudo obtener la confirmación para reanudar sin cifrado."
    [[ "${confirmation}" == "ACEPTO-RIESGO-DATOS-SENSIBLES" ]] \
        || die 2 "No se aceptó el riesgo de reanudar el respaldo sin cifrar."
}

validate_new_options() {
    normalize_components "${COMPONENTS}"
    if [[ -n "${DOMAIN_FILTER}" ]]; then
        is_safe_domain "${DOMAIN_FILTER}" || die 2 "--domain debe ser un dominio completo y válido."
        DOMAIN_FILTER="${DOMAIN_FILTER,,}"
    fi
    case "${SCOPE}" in
        last365|full|days) set_scope ;;
        "") choose_scope_interactively ;;
        *) die 2 "Alcance no válido." ;;
    esac
    if [[ -z "${PROTECTION}" ]]; then
        choose_protection_interactively
    fi
    case "${PROTECTION}" in
        gpg)
            is_valid_gpg_fingerprint "${GPG_RECIPIENT}" || die 2 "--gpg-recipient debe ser un fingerprint GPG válido."
            gpg --batch --list-keys -- "${GPG_RECIPIENT}" >/dev/null 2>&1 \
                || die 2 "El destinatario GPG no está disponible para zimbra."
            ;;
        plain)
            [[ -z "${GPG_RECIPIENT}" ]] || die 2 "No combine GPG recipient con protección sin cifrado."
            (( PLAINTEXT_RISK_ACCEPTED == 1 )) || die 2 "La protección sin cifrado solo puede seleccionarse y confirmarse desde el menú interactivo."
            ;;
        *) die 2 "Protección no válida." ;;
    esac
    (( EXPORT_TIMEOUT_SECONDS >= 60 && EXPORT_TIMEOUT_SECONDS <= 86400 )) \
        || die 2 "--timeout debe estar entre 60 y 86400 segundos."
}

bytes_available() {
    df -B1 --output=avail -- "${BACKUP_ROOT}" | awk 'NR==2 {print $1}'
}

inodes_available() {
    df --output=iavail -- "${BACKUP_ROOT}" | awk 'NR==2 {print $1}'
}

extract_mailbox_bytes() {
    local account="$1" output
    output="${ATTEMPT_DIR}/${ACCOUNT_ID}.size.out"
    run_observed medicion "${CAPACITY_TIMEOUT_SECONDS}" "${output}" "${ZMMAILBOX}" -z -m "${account}" gms -v || return 1
    MEASURED_BYTES="$(tr -d '[:space:]' <"${output}")"
    if [[ ! "${MEASURED_BYTES}" =~ ^[0-9]{1,16}$ ]]; then
        COMMAND_RC=65; COMMAND_CATEGORY="respuesta-tamano-invalida"
        return 1
    fi
    MEASURED_BYTES=$((10#${MEASURED_BYTES}))
}
account_status() {
    local account="$1" output
    output="${ATTEMPT_DIR}/${ACCOUNT_ID}.status.out"
    run_observed estado 120 "${output}" "${ZMPROV}" ga "${account}" zimbraAccountStatus || return 1
    MEASURED_STATUS="$(awk -F ': ' '$1 == "zimbraAccountStatus" {print tolower($2); exit}' "${output}")"
    case "${MEASURED_STATUS}" in
        active|locked|lockout|closed|maintenance|pending) ;;
        *) COMMAND_RC=65; COMMAND_CATEGORY="respuesta-estado-invalida"; return 1 ;;
    esac
}
encode_user_id() {
    local localpart="$1"
    printf '%s' "${localpart}" | base64 -w 0 | tr '+/' '-_' | tr -d '='
}

write_atomic_text() {
    local target="$1" content="$2" temp
    temp="$(mktemp "${target}.tmp.XXXXXX")"
    printf '%b' "${content}" >"${temp}"
    chmod 600 -- "${temp}"
    mv -f -- "${temp}" "${target}"
}

write_run_state() {
    write_atomic_text "${RUN_DIR}/RUN_STATE" "$1\n"
}

write_run_config() {
    local config
    config="backup_id\t${RUN_ID}\ncreated_at_utc\t$(date -u +'%Y-%m-%dT%H:%M:%SZ')\ntool_version\t${SCRIPT_VERSION}\nartifact_format\t${ARTIFACT_FORMAT}\ncomponents\t${COMPONENTS}\nsource_profile\t${BACKUP_PROFILE}\nsource_version\t${DETECTED_ZIMBRA_VERSION}\nscope\t${SCOPE}\ndays\t${SCOPE_DAYS}\ndomain_filter\t${DOMAIN_FILTER}\ncut_off_utc\t${CUT_OFF_UTC}\ncut_off_epoch_ms\t${CUT_OFF_EPOCH_MS}\nprotection\t${PROTECTION}\nplaintext_risk_accepted\t${PLAINTEXT_RISK_ACCEPTED}\ngpg_recipient\t${GPG_RECIPIENT}\ntechnical_accounts_file\t${TECHNICAL_ACCOUNTS_FILE}\naccounts_file\t${ACCOUNTS_FILE}\ntimeout_seconds\t${EXPORT_TIMEOUT_SECONDS}\n"
    write_atomic_text "${RUN_DIR}/RUN_CONFIG.tsv" "${config}"
}

config_value() {
    local name="$1"
    awk -F '\t' -v key="${name}" '$1 == key {print substr($0, length($1) + 2); exit}' "${RUN_DIR}/RUN_CONFIG.tsv"
}

create_new_run() {
    local host safe_host timestamp
    host="$(hostname -f 2>/dev/null || hostname)"
    safe_host="${host//[^A-Za-z0-9._-]/_}"
    timestamp="$(date -u +'%Y%m%dT%H%M%SZ')"
    RUN_ID="Mensajes-v2-${safe_host}-${timestamp}-${RANDOM}-${RANDOM}"
    RUN_DIR="${RUNS_DIR}/${RUN_ID}"
    [[ ! -e "${RUN_DIR}" ]] || die 3 "Colisión de ID de respaldo; vuelva a ejecutar."
    mkdir -m 700 -- "${RUN_DIR}"
    mkdir -m 700 -p -- "${RUN_DIR}/dominios" "${RUN_DIR}/inventario" "${RUN_DIR}/informes" "${RUN_DIR}/estado/cuentas" "${RUN_DIR}/errores" "${RUN_DIR}/logs"
    LOG_FILE="${RUN_DIR}/logs/backup.log"
    : >"${LOG_FILE}"
    chmod 600 -- "${LOG_FILE}"
    : >"${RUN_DIR}/informes/cuentas_exitosas.txt"
    : >"${RUN_DIR}/informes/cuentas_bloqueadas.txt"
    : >"${RUN_DIR}/informes/cuentas_tecnicas_excluidas.txt"
    chmod 600 -- "${RUN_DIR}/informes/"*.txt
    if [[ -n "${ACCOUNTS_FILE}" ]]; then
        # Copia congelada: la reanudación y la auditoría usan la lista original.
        install -m 600 -- "${ACCOUNTS_FILE}" "${RUN_DIR}/inventario/cuentas_solicitadas.txt"
    fi
    write_run_state "running"
    write_run_config
}

# Recibe versión registrada; devuelve 0 solo para motor actual o historial explícito.
is_supported_record_version() {
    local candidate="$1" previous
    [[ "${candidate}" == "${SCRIPT_VERSION}" ]] && return 0
    for previous in "${PREVIOUS_RUN_VERSIONS[@]}"; do
        [[ "${candidate}" == "${previous}" ]] && return 0
    done
    return 1
}

load_resume_run() {
    is_safe_run_id "${RESUME_ID}" || die 2 "El ID de reanudación no es válido."
    RUN_ID="${RESUME_ID}"
    RUN_DIR="${RUNS_DIR}/${RUN_ID}"
    [[ -d "${RUN_DIR}" && ! -L "${RUN_DIR}" && -f "${RUN_DIR}/RUN_CONFIG.tsv" ]] \
        || die 2 "No existe una ejecución reanudable con ese ID."
    mkdir -m 700 -p -- "${RUN_DIR}/logs"
    LOG_FILE="${RUN_DIR}/logs/backup.log"
    touch "${LOG_FILE}"
    chmod 600 -- "${LOG_FILE}"
    RECORD_VERSION="$(config_value tool_version)"
    is_supported_record_version "${RECORD_VERSION}" ||
        die 2 "Este ID no pertenece a una versión reanudable con ${SCRIPT_VERSION}."
    [[ "$(config_value artifact_format)" == "${ARTIFACT_FORMAT}" ]] \
        || die 2 "Formato de artefacto no compatible con esta versión."
    log "Motor ${SCRIPT_VERSION}; versión registrada del conjunto ${RECORD_VERSION}."
    COMPONENTS="$(config_value components)"
    normalize_components "${COMPONENTS}"
    SCOPE="$(config_value scope)"
    SCOPE_DAYS="$(config_value days)"
    DOMAIN_FILTER="$(config_value domain_filter)"
    CUT_OFF_UTC="$(config_value cut_off_utc)"
    CUT_OFF_EPOCH_MS="$(config_value cut_off_epoch_ms)"
    PROTECTION="$(config_value protection)"
    GPG_RECIPIENT="$(config_value gpg_recipient)"
    EXPORT_TIMEOUT_SECONDS="$(config_value timeout_seconds)"
    [[ "${EXPORT_TIMEOUT_SECONDS}" =~ ^[0-9]{2,5}$ ]] || die 2 "Timeout de reanudación inválido."
    (( EXPORT_TIMEOUT_SECONDS >= 60 && EXPORT_TIMEOUT_SECONDS <= 86400 )) || die 2 "Timeout fuera de rango."
    if [[ "${PROTECTION}" == gpg ]]; then
        is_valid_gpg_fingerprint "${GPG_RECIPIENT}" || die 2 "Fingerprint guardado inválido."
    fi
    REQUESTED_PROFILE="$(config_value source_profile)"
    [[ -n "${REQUESTED_PROFILE}" ]] || die 2 "La ejecución no conserva su perfil de Zimbra."
    case "${SCOPE}" in
        last365|days)
            [[ "${SCOPE_DAYS}" =~ ^[1-9][0-9]{0,3}$ ]] && (( 10#${SCOPE_DAYS} <= 3650 )) \
                || die 2 "La ejecución no conserva un número de días válido."
            [[ "${SCOPE}" != last365 || "${SCOPE_DAYS}" == 365 ]] \
                || die 2 "La ejecución last365 conserva un número de días distinto de 365."
            [[ "${CUT_OFF_EPOCH_MS}" =~ ^[0-9]{13}$ ]] \
                || die 2 "La ejecución no conserva un corte temporal válido."
            [[ "$(date -u -d "@${CUT_OFF_EPOCH_MS:0:10}" +'%Y-%m-%dT%H:%M:%SZ')" == "${CUT_OFF_UTC}" ]] \
                || die 2 "La fecha UTC no coincide con el corte temporal guardado."
            ;;
        full)
            [[ -z "${SCOPE_DAYS}" && -z "${CUT_OFF_EPOCH_MS}" && -z "${CUT_OFF_UTC}" ]] \
                || die 2 "La ejecución completa contiene un corte temporal inesperado."
            ;;
        *) die 2 "La ejecución no conserva un alcance válido." ;;
    esac
    [[ -z "${DOMAIN_FILTER}" ]] || is_safe_domain "${DOMAIN_FILTER}" \
        || die 2 "La ejecución no conserva un filtro de dominio válido."
    case "${PROTECTION}" in gpg|plain) ;; *) die 2 "La ejecución no conserva una protección válida." ;; esac
    if [[ "${PROTECTION}" == "plain" ]]; then
        [[ "$(config_value plaintext_risk_accepted)" == "1" ]] \
            || die 2 "La ejecución sin cifrar no registra aceptación de riesgo."
        confirm_plaintext_resume_risk
    fi
    [[ "$(cat "${RUN_DIR}/RUN_STATE")" != "complete" ]] || die 2 "La ejecución ya está completa; no se reanuda."
    [[ -f "${RUN_DIR}/inventario/cuentas.tsv" ]] || die 2 "La ejecución no conserva un inventario válido."
}

build_inventory_and_capacity_plan() {
    # Congelar todas las cuentas antes de medir evita inventarios truncados.
    local raw="${ATTEMPT_DIR}/discovery.out"
    run_observed descubrimiento 300 "${raw}" "${ZMPROV}" -l gaa ||
        die 3 "No hay inventario fiable; diagnóstico: ${ATTEMPT_DIR}/global.descubrimiento.err"
    local requested=""
    [[ -z "${ACCOUNTS_FILE}" ]] || requested="${RUN_DIR}/inventario/cuentas_solicitadas.txt"
    if ! python3 "${V2_HELPER}" inventory "${RUN_DIR}" "${raw}" "${TECHNICAL_ACCOUNTS_FILE}" "${DOMAIN_FILTER}" "${requested}"; then
        [[ -z "${requested}" ]] || die 2 "Ninguna cuenta del archivo puede respaldarse; revise ${RUN_DIR}/informes/cuentas_no_encontradas.tsv."
        die 2 "Inventario inválido o dominio sin cuentas; revise el alcance."
    fi
    if [[ -n "${requested}" ]]; then
        REQUESTED_NOT_FOUND="$(python3 "${V2_HELPER}" requested "${RUN_DIR}")" || die 3 "No se pudo leer el informe de cuentas solicitadas."
        log "Archivo de cuentas: $(( $(wc -l <"${RUN_DIR}/informes/cuentas_solicitadas.tsv") - 1 )) solicitadas; ${REQUESTED_NOT_FOUND} no se respaldarán (informe: ${RUN_DIR}/informes/cuentas_no_encontradas.tsv)."
    fi
    write_atomic_text "${RUN_DIR}/estado/inventory.complete" "2\n"
    refresh_reports
}
compute_capacity_requirement() {
    REQUIRED_BYTES=$((TOTAL_MAILBOX_BYTES + TOTAL_MAILBOX_BYTES / 5 + MINIMUM_FREE_BYTES))
    # Coexistencia temporal de TGZ y GPG: añadir el mayor pendiente.
    if [[ "${PROTECTION}" == gpg ]]; then
        local size largest=0
        for size in "${SIZES[@]}"; do
            (( size <= largest )) || largest="${size}"
        done
        REQUIRED_BYTES=$((REQUIRED_BYTES + largest + largest / 5))
    fi
}

check_capacity() {
    local free_bytes free_inodes
    free_bytes="$(bytes_available)" || die 3 "No se puede consultar el filesystem destino."
    free_inodes="$(inodes_available)" || die 3 "No se pueden consultar inodos."
    [[ "${free_bytes}" =~ ^[0-9]+$ && "${free_inodes}" =~ ^[0-9]+$ ]] || die 3 "Capacidad del destino desconocida."
    log "Capacidad conocida pendiente=${TOTAL_MAILBOX_BYTES} bytes; estimación=${REQUIRED_BYTES}; libre=${free_bytes}; inodos=${free_inodes}."
    if (( free_bytes < REQUIRED_BYTES )); then
        log "No cabe el conjunto estimado: se intentará cada cuenta que quepa; las restantes quedarán pendientes."
    fi
}
append_config_capacity() {
    # Informe separado: no concatenar la última línea TSV sin salto.
    printf 'known_pending_bytes\t%s\nrequired_bytes\t%s\n' "${TOTAL_MAILBOX_BYTES}" "${REQUIRED_BYTES}" >"${RUN_DIR}/estado/capacidad.tsv"
}
load_inventory_totals() {
    TOTAL_ACCOUNTS="$(python3 "${V2_HELPER}" validate "${RUN_DIR}")" ||
        die 2 "Inventario V2 inválido; no se continúa con datos ambiguos."
}
verify_artifact() {
    local artifact="$1" checksum="$2" allow_missing_marker="${3:-no}" actual expected
    [[ -s "${artifact}" && -s "${checksum}" && ! -L "${artifact}" && ! -L "${checksum}" ]] || return 1
    expected="$(cut -d ' ' -f1 <"${checksum}")"
    [[ "${expected}" =~ ^[a-f0-9]{64}$ ]] || return 1
    actual="$(sha256sum -- "${artifact}")" || return 1
    [[ "${actual%% *}" == "${expected}" ]] || return 1
    if [[ ! -f "${RUN_DIR}/estado/cuentas/${ACCOUNT_ID}.ok" ]]; then
        # La recuperación exige verificar también el contenido del bundle.
        [[ "${allow_missing_marker}" == recover && "${PROTECTION}" == plain ]] || return 1
    fi
    # TGZ validado antes de cifrar; GPG list-packets no prueba recuperabilidad.
    if [[ "${PROTECTION}" == plain ]]; then
        python3 "${V2_HELPER}" bundle "${artifact}" "${COMPONENTS}" >/dev/null || return 1
    fi
}
write_single_checksum() {
    local artifact="$1" checksum="$2" temp relative
    relative="${artifact#"${RUN_DIR}/"}"
    temp="$(mktemp "${checksum}.tmp.XXXXXX")"
    (cd "${RUN_DIR}" && sha256sum -- "${relative}") >"${temp}"
    chmod 600 -- "${temp}"
    mv -f -- "${temp}" "${checksum}"
}

record_success() {
    local id="$1" account="$2"
    write_atomic_text "${RUN_DIR}/estado/cuentas/${id}.ok" "verified-structurally\n" || return 1
    write_status "${id}" ok 0 correcto "-" || return 1
}
show_progress() {
    log "Progreso: $((PROCESSED_ACCOUNTS * 100 / TOTAL_ACCOUNTS))% procesadas (${PROCESSED_ACCOUNTS}/${TOTAL_ACCOUNTS}); correctas=${COMPLETED_ACCOUNTS}; pendientes=$((TOTAL_ACCOUNTS - COMPLETED_ACCOUNTS)); bytes archivados=${ACTUAL_BACKED_UP_BYTES}."
}
restore_or_mark_existing_artifact() {
    local id="$1" account="$2" artifact="$3" checksum="$4"
    if verify_artifact "${artifact}" "${checksum}"; then
        record_success "${id}" "${account}"
        return 0
    fi
    if [[ -e "${artifact}" || -e "${checksum}" ]]; then
        return 2
    fi
    return 1
}

export_one_account() {
    local id="$1" account="$2" domain="$3" user_id="$4"
    local account_dir artifact checksum raw_part encrypted_part staging canonical_staging
    account_dir="${RUN_DIR}/dominios/${domain}/usuarios/${user_id}"
    mkdir -m 700 -p -- "${account_dir}" || return 1
    artifact="${account_dir}/cuenta.tgz"
    [[ "${PROTECTION}" != gpg ]] || artifact+=".gpg"
    checksum="${artifact}.sha256"
    if [[ -e "${artifact}" || -e "${checksum}" ]]; then
        COMMAND_CATEGORY="colision-requiere-revision"; COMMAND_RC=66; return 1
    fi
    staging="$(mktemp -d "${account_dir}/.componentes.part.XXXXXX")" || return 1
    CURRENT_PART="${staging}"
    run_observed exportacion "${EXPORT_TIMEOUT_SECONDS}" "${ATTEMPT_DIR}/${id}.componentes.out" \
        python3 "${V2_COMPONENT_HELPER}" --account "${account}" --components "${COMPONENTS}" \
        --record-version "${RECORD_VERSION}" \
        --scope "${SCOPE}" --days "${SCOPE_DAYS}" --cutoff "${CUT_OFF_EPOCH_MS}" --output-dir "${staging}" || return 1
    raw_part="$(mktemp "${account_dir}/.cuenta.tgz.part.XXXXXX")" || return 1
    CURRENT_PART="${raw_part}"
    run_observed empaquetado "${EXPORT_TIMEOUT_SECONDS}" "${ATTEMPT_DIR}/${id}.tar.out" \
        tar -czf "${raw_part}" -C "${staging}" . || return 1
    run_observed validacion "${EXPORT_TIMEOUT_SECONDS}" "${ATTEMPT_DIR}/${id}.bundle.out" \
        python3 "${V2_HELPER}" bundle "${raw_part}" "${COMPONENTS}" || return 1
    canonical_staging="$(readlink -f -- "${staging}")" || return 1
    [[ "${canonical_staging}" == "${account_dir}/.componentes.part."* ]] || return 1
    find -- "${canonical_staging}" -depth -delete || return 1
    if [[ "${PROTECTION}" == gpg ]]; then
        encrypted_part="$(mktemp "${account_dir}/.cuenta.gpg.part.XXXXXX")" || return 1
        CURRENT_PART="${encrypted_part}"
        run_observed cifrado "${EXPORT_TIMEOUT_SECONDS}" "${ATTEMPT_DIR}/${id}.gpg.out" gpg --batch --yes --encrypt --recipient "${GPG_RECIPIENT}" --output "${encrypted_part}" "${raw_part}" || return 1
        # Retirar únicamente el temporal conocido tras cifrado correcto.
        rm -f -- "${raw_part}" || return 1
        raw_part="${encrypted_part}"
    fi
    # Publicación atómica sin sobrescritura; requiere hard links en destino local.
    ln -- "${raw_part}" "${artifact}" || return 1
    rm -f -- "${raw_part}" || return 1
    CURRENT_PART=""
    run_observed checksum "${EXPORT_TIMEOUT_SECONDS}" "${checksum}" sha256sum -- "${artifact}" || return 1
    record_success "${id}" "${account}" || return 1
}
export_all_accounts() {
    local id account domain bytes status user_id artifact
    COMPLETED_ACCOUNTS=0; PROCESSED_ACCOUNTS=0; ACTUAL_BACKED_UP_BYTES=0
    while IFS=$'\t' read -r id account domain bytes status user_id; do
        [[ "${id}" != id ]] || continue
        ACCOUNT_ID="${id}"
        if [[ "${READY[${id}]:-}" == existing ]]; then
            COMPLETED_ACCOUNTS=$((COMPLETED_ACCOUNTS + 1))
        elif [[ "${READY[${id}]:-}" == yes ]]; then
            COMMAND_RC=1; COMMAND_CATEGORY="fallo-operacion-local"; PHASE=precheck
            if ! account_fits "${SIZES[${id}]}"; then
                COMMAND_CATEGORY="espacio-o-inodos-insuficientes"; COMMAND_RC=28
                fail_account
            elif export_one_account "${id}" "${account}" "${domain}" "${user_id}"; then
                COMPLETED_ACCOUNTS=$((COMPLETED_ACCOUNTS + 1))
                log "Cuenta ${id}: respaldo correcto."
            else
                fail_account
            fi
        fi
        artifact="${RUN_DIR}/dominios/${domain}/usuarios/${user_id}/cuenta.tgz"
        [[ "${PROTECTION}" != gpg ]] || artifact+=".gpg"
        if [[ "${READY[${id}]:-}" != failed && -f "${RUN_DIR}/estado/cuentas/${id}.ok" ]]; then
            bytes="$(stat -c '%s' -- "${artifact}")" || die 3 "No se puede medir el artefacto publicado."
            ACTUAL_BACKED_UP_BYTES=$((ACTUAL_BACKED_UP_BYTES + bytes))
        fi
        PROCESSED_ACCOUNTS=$((PROCESSED_ACCOUNTS + 1))
        refresh_reports
        show_progress
    done <"${RUN_DIR}/inventario/cuentas.tsv"
    FAILED_ACCOUNTS=$((TOTAL_ACCOUNTS - COMPLETED_ACCOUNTS))
}
write_manifest() {
    python3 "${V2_HELPER}" manifest "${RUN_DIR}" "${RECORD_VERSION}" "${TOTAL_MAILBOX_BYTES}" "${ACTUAL_BACKED_UP_BYTES}" ||
        die 5 "No se pudo registrar el manifest."
}
generate_and_verify_checksums() {
    ACCOUNT_ID=global
    run_observed catalogo "${EXPORT_TIMEOUT_SECONDS}" "${ATTEMPT_DIR}/catalogo.out" python3 "${V2_HELPER}" catalog "${RUN_DIR}" || die 5 "No se pudo verificar el catálogo."
}
parse_options() {
    while (($# > 0)); do
        case "$1" in
            --help|-h|--accept-unverified-zimbra10|--accept-unverified-ubuntu18) ;;
            --*) [[ $# -ge 2 && -n "$2" && "$2" != --* ]] || die 2 "Falta valor para $1." ;;
        esac
        case "$1" in
            --backup-root) BACKUP_ROOT="${2:-}"; shift 2 ;;
            --technical-accounts-file) TECHNICAL_ACCOUNTS_FILE="${2:-}"; shift 2 ;;
            --accounts-file) ACCOUNTS_FILE="${2:-}"; shift 2 ;;
            --resume) RESUME_ID="${2:-}"; shift 2 ;;
            --scope) SCOPE="${2:-}"; shift 2 ;;
            --days) SCOPE_DAYS="${2:-}"; shift 2 ;;
            --components) COMPONENTS="${2:-}"; COMPONENTS_SET=1; shift 2 ;;
            --domain) DOMAIN_FILTER="${2:-}"; shift 2 ;;
            --protection) PROTECTION="${2:-}"; shift 2 ;;
            --gpg-recipient) GPG_RECIPIENT="${2:-}"; shift 2 ;;
            --profile) REQUESTED_PROFILE="${2:-}"; shift 2 ;;
            --accept-unverified-zimbra10) ACCEPT_UNVERIFIED_ZIMBRA10=1; shift ;;
            --accept-unverified-ubuntu18) ACCEPT_UNVERIFIED_UBUNTU18=1; shift ;;
            --timeout) EXPORT_TIMEOUT_SECONDS="${2:-}"; shift 2 ;;
            --help|-h) usage; exit 0 ;;
            *) die 2 "Opción desconocida: $1" ;;
        esac
    done
    [[ "${EXPORT_TIMEOUT_SECONDS}" =~ ^[0-9]+$ ]] || die 2 "--timeout debe ser numérico."
    [[ "${TECHNICAL_ACCOUNTS_FILE}" != *$'\n'* && "${TECHNICAL_ACCOUNTS_FILE}" != *$'\t'* && "${TECHNICAL_ACCOUNTS_FILE}" != *\\* ]] || die 2 "Ruta de exclusiones inválida."
    [[ "${ACCOUNTS_FILE}" != *$'\n'* && "${ACCOUNTS_FILE}" != *$'\t'* && "${ACCOUNTS_FILE}" != *\\* ]] || die 2 "Ruta del archivo de cuentas inválida."
    [[ -z "${RESUME_ID}" || ( -z "${SCOPE}" && -z "${SCOPE_DAYS}" && "${COMPONENTS_SET}" == 0 && -z "${DOMAIN_FILTER}" && -z "${PROTECTION}" && -z "${GPG_RECIPIENT}" && -z "${REQUESTED_PROFILE}" && -z "${TECHNICAL_ACCOUNTS_FILE}" && -z "${ACCOUNTS_FILE}" ) ]] \
        || die 2 "--resume no admite cambiar el alcance, protección, perfil o inventario original."
}

# Funciones V2 locales de confianza; nunca cargar archivos de datos con source.
source "${V2_DIR}/backup_mensajes_v2_runtime.bash"

main() {
    parse_options "$@"
    assert_effective_user
    require_command python3
    validate_backup_root
    [[ "$(stat -c '%u' "${BACKUP_ROOT}")" == "$(id -u)" ]] || die 2 "La raíz debe pertenecer a zimbra."
    (( (8#$(stat -c '%a' "${BACKUP_ROOT}") & 077) == 0 )) || die 2 "La raíz requiere permisos 0700."
    acquire_lock
    if [[ -n "${RESUME_ID}" ]]; then
        load_resume_run
        [[ -f "${RUN_DIR}/estado/inventory.complete" ]] || die 2 "El descubrimiento no terminó; cree un conjunto nuevo."
        load_inventory_totals
    else
        validate_new_options
    fi
    assert_dependencies
    assert_supported_platform
    python3 "${V2_DIR}/backup_mensajes_v2_stream.py" --check ||
        die 2 "Exportador: revise ZIMBRA_BACKUP_ADMIN_URL, ZIMBRA_BACKUP_REST_URL, CA y acceso a localconfig."
    FILESYSTEM_ID="$(stat -c '%d' "${BACKUP_ROOT}")"
    if [[ -z "${RESUME_ID}" ]]; then
        validate_technical_accounts_file
        validate_accounts_file
        create_new_run
    fi
    ATTEMPT_DIR="$(mktemp -d "${RUN_DIR}/errores/intento.XXXXXX")"
    log "Ejecución ${RUN_ID}; diagnósticos=${ATTEMPT_DIR}; dominio=${DOMAIN_FILTER:-todos}; componentes=${COMPONENTS}; alcance=${SCOPE}; días=${SCOPE_DAYS:-todos}; corte_utc=${CUT_OFF_UTC:-ninguno}."
    if [[ -z "${RESUME_ID}" ]]; then
        build_inventory_and_capacity_plan
        load_inventory_totals
    else
        REQUESTED_NOT_FOUND="$(python3 "${V2_HELPER}" requested "${RUN_DIR}")" || die 3 "No se pudo leer el informe de cuentas solicitadas."
    fi
    write_run_state running
    measure_pending
    compute_capacity_requirement
    append_config_capacity
    check_capacity
    export_all_accounts
    write_manifest
    generate_and_verify_checksums
    if (( FAILED_ACCOUNTS > 0 || REQUESTED_NOT_FOUND > 0 )); then
        write_run_state partial
        log "Final parcial: correctas=${COMPLETED_ACCOUNTS}; no respaldadas=${FAILED_ACCOUNTS}; del archivo no encontradas=${REQUESTED_NOT_FOUND}. Informe: ${RUN_DIR}/informes/cuentas_no_respaldadas.txt"
        exit 4
    fi
    write_run_state complete
    log "Final completo: ${COMPLETED_ACCOUNTS} cuentas verificadas; restauración de laboratorio pendiente."
}

if [[ "${BASH_SOURCE[0]}" == "$0" ]]; then
    main "$@"
fi
