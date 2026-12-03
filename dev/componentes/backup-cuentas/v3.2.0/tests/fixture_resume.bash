#!/usr/bin/env bash
# Ejecuta el flujo real con consultas Zimbra ficticias y fallos controlados.
set -Eeuo pipefail
# shellcheck source=../BackupCuentasZimbra-v3.bash
source "$(dirname -- "$0")/../BackupCuentasZimbra-v3.bash"
TEST_ROOT="$1"
TEST_MODE="$2"
shift 2
BACKUP_ROOT="${TEST_ROOT}/out"
WORK_ROOT="${TEST_ROOT}/work"
LOCK_ROOT="${TEST_ROOT}/lock"
LOG_ROOT="${TEST_ROOT}/log"
HOST_FQDN=mail.example.invalid
UBUNTU_VERSION=fixture
ZIMBRA_VERSION='Release 8.8.15 FOSS edition'
DETECTED_ZIMBRA_SERIES=8.8
BACKUP_PROFILE=zimbra-8.8
UUID_ONE=00000000-0000-0000-0000-000000000001
UUID_TWO=00000000-0000-0000-0000-000000000002
UUID_OTHER=00000000-0000-0000-0000-000000000003
validate_zimbra_environment() { :; }
export_runtime_context() { printf 'fixture\n' >"${STAGING_DIR}/system/context/fixture.txt"; }
export_system_configuration() { :; }
timeout() {
    shift 3
    [[ "$1" == /opt/zimbra/bin/zmprov ]] || return 1
    shift
    if [[ "$1" == -l ]]; then shift; fi
    local uuid
    case "$1" in
        gaa) printf '%s\n' 'uno@example.invalid' 'dos@example.invalid' ;;
        ga)
            case "$2" in
                uno@example.invalid) uuid="${UUID_ONE}" ;;
                dos@example.invalid)
                    uuid="${UUID_TWO}"
                    if [[ "${TEST_MODE}" == drift ]]; then uuid="${UUID_OTHER}"; fi
                    ;;
                *) uuid="$2" ;;
            esac
            if [[ "${3:-}" == userPassword ]]; then
                printf 'userPassword: FICTICIO\n'
            else
                printf 'zimbraId: %s\n' "${uuid}"
            fi
            ;;
        gas) printf '%s\n' 'mail.example.invalid' ;;
        gad) printf '%s\n' 'example.invalid' ;;
        gs) printf '%s\n' 'zimbraServiceEnabled: mailbox' ;;
        gd) printf '%s\n' 'zimbraDomainName: example.invalid' ;;
        gacf) printf '%s\n' 'zimbraDefaultDomainName: example.invalid' ;;
        gac) printf '%s\n' 'cn: default' ;;
        gsig)
            if [[ "${TEST_MODE}" == timeout && "$2" == "${UUID_TWO}" ]]; then return 124; fi
            if [[ "${TEST_MODE}" == account-failure && "$2" == "${UUID_TWO}" ]]; then return 1; fi
            printf '%s\n' "$2" >>"${TEST_ROOT}/account-captures"
            ;;
        gaaa|gaal|gafbp|garpu|gamau|gamcs|gadl|gacr|gid|gds|gam) : ;;
        *) return 1 ;;
    esac
}
mv() {
    command mv "$@" || return 1
    if [[ "${TEST_MODE}" == kill-publish && "${*: -1}" == "${BACKUP_ROOT}/"*".tar.gz.sha256" ]]; then
        kill -KILL "$BASHPID"
    fi
}
df() {
    if [[ "${TEST_MODE}" == no-space && "$1" == -Pm ]]; then
        printf 'Filesystem 1048576-blocks Used Available Capacity Mounted\nfixture 2000 1999 1 99%% /\n'
    else
        command df "$@"
    fi
}
main --allow-plaintext --jobs 1 --min-free-mib 128 "$@"
