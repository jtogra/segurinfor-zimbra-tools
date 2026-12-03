#!/usr/bin/env bash
# Fixture ficticio: invoca funciones del productor; nunca conecta con Zimbra.
set -Eeuo pipefail
IFS=$'\n\t'
TEST_SCRIPT_DIR="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly TEST_SCRIPT_DIR
# shellcheck source=../BackupCuentasZimbra-v3.bash
source "${TEST_SCRIPT_DIR}/../BackupCuentasZimbra-v3.bash"
trap - EXIT ERR INT TERM
readonly TEST_ROOT="$1"
readonly TEST_OPERATION="${2:-create}"
WORK_ROOT="${TEST_ROOT}/work"
BACKUP_ROOT="${TEST_ROOT}/out"
WORK_ROOT+="/.staging"
STAGING_PARENT="${WORK_ROOT}"
BACKUP_ID=BackupConfig-zimbra88-v3-fixture-20261028T000000Z-312
STAGING_DIR="${STAGING_PARENT}/${BACKUP_ID}"
SENSITIVE_DIR="${STAGING_DIR}/sensitive-working"
BACKUP_STARTED_UTC=2026-10-28T00:00:00Z
HOST_FQDN=mail.example.invalid
ZIMBRA_VERSION='Release 8.8.15.GA.4179.UBUNTU20.64 FOSS edition'
UBUNTU_VERSION='Ubuntu fixture; no servidor'
BACKUP_PROFILE=zimbra-8.8
INCLUDE_PASSWORD_HASHES=1
ALLOW_PLAINTEXT=1
ACCEPT_PLAINTEXT_PASSWORD_HASH_RISK=1
mkdir -p -- "${STAGING_DIR}/logs" "${STAGING_DIR}/inventory" "${STAGING_DIR}/status/accounts" "${BACKUP_ROOT}"
CHECKPOINT_DIR="${STAGING_DIR}/status/resume"
mkdir -p -- "${CHECKPOINT_DIR}"
ATTEMPT=1
set_publication_paths
LOG_FILE="${STAGING_DIR}/logs/backup.log"
ISSUES_FILE="${STAGING_DIR}/logs/optional_warnings.tsv"
: >"${LOG_FILE}"
printf 'section\treason\n' >"${ISSUES_FILE}"

# Sustituye únicamente consultas externas; la captura/manifest/SHA son reales.
timeout() {
    shift 3
    [[ "$1" == /opt/zimbra/bin/zmprov ]] || return 1
    shift
    if [[ "$1" == -l ]]; then shift; fi
    case "$1" in
        gaa) printf '%s\n' 'persona@example.invalid' ;;
        gas) printf '%s\n' 'mail.example.invalid' ;;
        gad) printf '%s\n' 'example.invalid' ;;
        ga)
            if [[ "${3:-}" == userPassword ]]; then
                printf '# name persona@example.invalid\nuserPassword: {SSHA512}%096d\n' 0
            else
                printf '%s\n' '# name persona@example.invalid' 'givenName: Persona' 'sn: Ficticia' 'zimbraAccountStatus: active' 'zimbraId: 00000000-0000-0000-0000-000000000001'
            fi
            ;;
        gs) printf '%s\n' '# name mail.example.invalid' 'zimbraServiceEnabled: mailbox' ;;
        gd) printf '%s\n' '# name example.invalid' 'zimbraDomainName: example.invalid' ;;
        gacf) printf '%s\n' 'zimbraDefaultDomainName: example.invalid' ;;
        gac) printf '%s\n' '# name default' 'cn: default' ;;
        gaaa|gaal|gafbp|garpu|gamau|gamcs|gadl|gacr|gid|gsig|gds|gam) : ;;
        *) return 1 ;;
    esac
}

freeze_accounts
reset_shared_capture
export_global_configuration
export_servers
export_domains
export_distribution_lists
export_calendar_resources
export_accounts
finalize_sensitive_scope
write_manifest
generate_and_verify_checksums

case "${TEST_OPERATION}" in
    create) create_private_archive "${BACKUP_ROOT}/.${BACKUP_ID}.tar.gz.part" ;;
    publish) publish_archive ;;
    encrypted)
        # Sustituto de GPG solo para probar flujo/metadata; NO prueba criptografía.
        GPG_RECIPIENT=fixture-only
        set_publication_paths
        gpg() {
            local previous="" output="" argument=""
            for argument in "$@"; do
                [[ "${argument}" == --list-packets ]] && return 0
                if [[ "${previous}" == --output ]]; then output="${argument}"; fi
                previous="${argument}"
            done
            [[ -n "${output}" && -n "${argument}" ]] || return 1
            cp -- "${argument}" "${output}"
        }
        publish_archive
        ;;
    failure)
        tar() { return 1; }
        publish_archive
        ;;
    outside) create_private_archive "${TEST_ROOT}/outside.tar.gz.part" ;;
    non-gnu)
        tar() { printf '%s\n' 'bsdtar fixture'; }
        validate_archive_tool
        ;;
    existing)
        printf '%s\n' 'NO_SOBRESCRIBIR' >"${BACKUP_ROOT}/.${BACKUP_ID}.tar.gz.part"
        create_private_archive "${BACKUP_ROOT}/.${BACKUP_ID}.tar.gz.part"
        ;;
    *) exit 2 ;;
esac
