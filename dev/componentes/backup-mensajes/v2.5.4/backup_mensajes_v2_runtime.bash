#!/usr/bin/env bash
# Programa: backup_mensajes_v2_runtime.bash
# Versión: 2.5.4; bundle: 1.0.0-rc1
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA
# País: Ecuador
# SPDX-License-Identifier: MPL-2.0
# Funciones operativas V2. Se cargan exclusivamente desde el motor del programa.
# Los diagnósticos crudos permanecen privados; la consola usa categorías cerradas.

run_observed() {
    local phase="$1" limit="$2" output="$3"
    shift 3
    local err="${ATTEMPT_DIR}/${ACCOUNT_ID}.${phase}.err" start=$SECONDS elapsed free inode component_state
    PHASE="${phase}"; COMMAND_RC=0; COMMAND_CATEGORY=correcto
    log "Cuenta ${ACCOUNT_ID}: fase=${phase}, inicio, límite=${limit}s."
    timeout --kill-after=10s "${limit}" "$@" </dev/null >"${output}" 2>"${err}" &
    ACTIVE_PID=$!
    while kill -0 "${ACTIVE_PID}" 2>/dev/null; do
        sleep 1
        elapsed=$((SECONDS - start))
        if (( elapsed % 10 == 0 )); then
            if [[ -n "${CURRENT_PART}" && -d "${CURRENT_PART}" ]]; then
                component_state="desconocido"
                [[ ! -f "${CURRENT_PART}/.progress" ]] || IFS= read -r component_state <"${CURRENT_PART}/.progress"
                log "Cuenta ${ACCOUNT_ID}: fase=${phase}, ${elapsed}s, componente=${component_state}, staging=$(du -sb -- "${CURRENT_PART}" 2>/dev/null | awk '{print $1}' || printf 0) bytes."
            else
                log "Cuenta ${ACCOUNT_ID}: fase=${phase}, ${elapsed}s, salida=$(stat -c '%s' "${output}" 2>/dev/null || printf 0) bytes."
            fi
        fi
        if [[ "$(stat -c '%d' "${BACKUP_ROOT}" 2>/dev/null)" != "${FILESYSTEM_ID}" ]]; then
            cleanup
            die 3 "Filesystem destino cambió; se conserva estado para revisión."
        fi
        case "${phase}" in exportacion|empaquetado|cifrado)
            free="$(bytes_available)" || { cleanup; die 3 "No se puede medir espacio durante la captura."; }
            inode="$(inodes_available)" || { cleanup; die 3 "No se pueden medir inodos durante la captura."; }
            [[ "${free}" =~ ^[0-9]+$ && "${inode}" =~ ^[0-9]+$ ]] || { cleanup; die 3 "Capacidad desconocida."; }
            if (( free < MINIMUM_FREE_BYTES || inode < MINIMUM_FREE_INODES )); then
                cleanup
                COMMAND_RC=28; COMMAND_CATEGORY=espacio-o-inodos-insuficientes
                return 1
            fi ;;
        esac
    done
    wait "${ACTIVE_PID}" || COMMAND_RC=$?
    ACTIVE_PID=""
    if (( COMMAND_RC != 0 )); then
        COMMAND_CATEGORY="$(python3 "${V2_HELPER}" classify "${err}" "${COMMAND_RC}")"
        log "Cuenta ${ACCOUNT_ID}: fase=${phase}, rc=${COMMAND_RC}, causa=${COMMAND_CATEGORY}; detalle=${err}"
        return 1
    fi
    log "Cuenta ${ACCOUNT_ID}: fase=${phase}, terminada en $((SECONDS - start))s."
}

write_status() {
    local id="$1" state="$2" rc="$3" category="$4" detail="$5" temp
    temp="$(mktemp "${RUN_DIR}/estado/cuentas/${id}.tmp.XXXXXX")" || return 1
    printf '%s\t%s\t%s\t%s\t%s\n' "${state}" "${PHASE}" "${rc}" "${category}" "${detail}" >"${temp}" || return 1
    mv -f -- "${temp}" "${RUN_DIR}/estado/cuentas/${id}.tsv" || return 1
}

refresh_reports() {
    python3 "${V2_HELPER}" reports "${RUN_DIR}" || die 3 "No se pueden mantener informes fiables; revisar filesystem."
}

fail_account() {
    READY["${ACCOUNT_ID}"]=failed
    write_status "${ACCOUNT_ID}" failed "${COMMAND_RC}" "${COMMAND_CATEGORY}" "${ATTEMPT_DIR#"$RUN_DIR/"}" ||
        die 3 "No se puede registrar el fallo; detener para preservar consistencia."
    log "Cuenta ${ACCOUNT_ID}: pendiente; fase=${PHASE}; rc=${COMMAND_RC}; causa=${COMMAND_CATEGORY}; diagnósticos=${ATTEMPT_DIR}"
    refresh_reports
}

account_fits() {
    local size="$1" free inode factor=1 required
    free="$(bytes_available)" || die 3 "No se puede consultar capacidad."
    inode="$(inodes_available)" || die 3 "No se puede consultar inodos."
    [[ "${free}" =~ ^[0-9]+$ && "${inode}" =~ ^[0-9]+$ ]] || die 3 "Capacidad desconocida."
    [[ "${PROTECTION}" != gpg ]] || factor=2
    required=$((size * factor + size / 5 + MINIMUM_FREE_BYTES + 1048576))
    (( free >= required && inode >= MINIMUM_FREE_INODES + 10 ))
}

measure_pending() {
    local id account domain bytes status user_id artifact processed=0
    TOTAL_MAILBOX_BYTES=0
    while IFS=$'\t' read -r id account domain bytes status user_id; do
        [[ "${id}" != id ]] || continue
        ACCOUNT_ID="${id}"; processed=$((processed + 1))
        log "Preflight ${processed}/${TOTAL_ACCOUNTS}: cuenta ${id}."
        if [[ "${status}" == invalid ]]; then
            PHASE=validacion-entrada; COMMAND_RC=65; COMMAND_CATEGORY=cuenta-invalida
            fail_account; continue
        fi
        artifact="${RUN_DIR}/dominios/${domain}/usuarios/${user_id}/cuenta.tgz"
        [[ "${PROTECTION}" != gpg ]] || artifact+=".gpg"
        if [[ -e "${artifact}" || -e "${artifact}.sha256" ]]; then
            PHASE=reverificacion
            verify_artifact "${artifact}" "${artifact}.sha256" recover 2>"${ATTEMPT_DIR}/${id}.reverificacion.err" &
            ACTIVE_PID=$!
            local started=$SECONDS result=0
            while kill -0 "${ACTIVE_PID}" 2>/dev/null; do
                sleep 1
                if (( (SECONDS - started) % 10 == 0 )); then
                    log "Cuenta ${id}: verificando copia previa, $((SECONDS - started))s."
                fi
            done
            wait "${ACTIVE_PID}" || result=$?
            ACTIVE_PID=""
            if (( result == 0 )); then
                if [[ ! -f "${RUN_DIR}/estado/cuentas/${id}.ok" ]]; then
                    write_atomic_text "${RUN_DIR}/estado/cuentas/${id}.ok" "verified-structurally\n" ||
                        die 3 "No se pudo registrar la recuperación verificada de la cuenta ${id}."
                    log "Cuenta ${id}: marcador reconstruido tras SHA-256 y validación del bundle."
                fi
                READY["${id}"]=existing
                write_status "${id}" ok 0 verificado "-"
                log "Cuenta ${id}: copia verificada; se omite nueva exportación."
            else
                COMMAND_RC=66; COMMAND_CATEGORY=colision-o-checksum-invalido
                fail_account
            fi
            continue
        fi
        # No usar command substitution: conservar variables de fase y código.
        if ! extract_mailbox_bytes "${account}"; then
            fail_account; continue
        fi
        SIZES["${id}"]="${MEASURED_BYTES}"
        if ! account_status "${account}"; then
            fail_account; continue
        fi
        if [[ "${MEASURED_STATUS}" == locked || "${MEASURED_STATUS}" == lockout ]]; then
            grep -Fqx -- "${account}" "${RUN_DIR}/informes/cuentas_bloqueadas.txt" ||
                printf '%s\n' "${account}" >>"${RUN_DIR}/informes/cuentas_bloqueadas.txt"
        fi
        TOTAL_MAILBOX_BYTES=$((TOTAL_MAILBOX_BYTES + MEASURED_BYTES))
        READY["${id}"]=yes
        write_status "${id}" pending 0 medido "-"
        printf '%s\t%s\t%s\n' "${id}" "${MEASURED_BYTES}" "${MEASURED_STATUS}" >>"${ATTEMPT_DIR}/mediciones.tsv"
    done <"${RUN_DIR}/inventario/cuentas.tsv"
    refresh_reports
}
