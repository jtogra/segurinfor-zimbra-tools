#!/usr/bin/env python3
"""Prueba explícita de SOLO 00000001 con gates del restaurador 1.0.13."""
from __future__ import annotations
import argparse
from dataclasses import replace
from pathlib import Path
import os
import runpy
import secrets
import sys

ACCOUNT_ID = "00000001"


def selected_backup(backup):
    """Copia inventario en memoria; conserva respaldo/manifest intactos y selecciona un único ID."""
    if ACCOUNT_ID not in backup.accounts:
        raise ValueError("La cuenta 00000001 no está en el inventario.")
    return replace(backup, accounts={ACCOUNT_ID: backup.accounts[ACCOUNT_ID]})


def run_trial(api, args):
    """Genera plan individual y solo aplica con --execute más confirmación manual del motor."""
    api["emit_event"]("fase_inicio", phase="validar_respaldo_individual")
    backup = selected_backup(api["validate_backup"](args.backup_dir))
    api["emit_event"]("fase_fin", phase="validar_respaldo_individual", count=1)
    _, host = api["preflight_destination"]()
    if api["zimbra_object_exists"](["ga", backup.accounts[ACCOUNT_ID]]):
        raise api["RestoreError"]("La cuenta piloto ya existe: detener y conciliar, no se modificará.")
    mapping = api["load_mailhost_map"](args.mailhost_map, backup, host)
    path, plan, _ = api["create_plan"](backup, "accounts", Path(args.plan_dir), args.restore_password_hashes, mapping)
    plan["selection"] = {"account_ids": [ACCOUNT_ID], "tool": "prueba_cuenta_00000001", "schema": 1}
    api["write_json_atomic"](path, plan)
    digest = api["sha256_file"](path)
    print("PLAN INDIVIDUAL: solo cuenta 00000001; no usar con el CLI general.", flush=True)
    api["print_plan"](path, plan, digest)
    if any(a["action"] == "blocked" for a in plan["actions"]):
        raise api["RestoreError"]("Dependencias bloqueadas: revisar plan individual; no se ejecutará restore.")
    if not args.execute:
        print("Solo planificación. Para probar restore usar --execute con checkpoint real.", flush=True)
        return 0
    # Verificar de nuevo los bytes del plan seleccionado, no reutilizar planes externos.
    checked = api["validate_execution_plan"](path, digest, backup, "accounts", args.restore_password_hashes)
    if checked.get("selection") != {"account_ids": [ACCOUNT_ID], "tool": "prueba_cuenta_00000001", "schema": 1}:
        raise api["RestoreError"]("Selección del plan individual no coincide.")
    if any(a.get("id") != ACCOUNT_ID for a in checked["actions"]):
        raise api["RestoreError"]("El plan incluye objetos fuera de la cuenta autorizada.")
    args.scope = "accounts"
    args.approved_plan = str(path)
    args.approved_plan_sha256 = digest
    args.max_changes = 2
    args.stop_after_errors = 1
    # Nombre exclusivo para esta ejecución; no reutiliza journal de las 299 cuentas.
    args.journal = str(Path(args.work_root) / "journals" / ("prueba-00000001-" + secrets.token_hex(12) + ".jsonl"))
    print("Se comprobará solo esta cuenta y se pedirá confirmación antes de modificar Zimbra.", flush=True)
    return api["run_restore"](args, backup, checked)


def main():
    """Valida autorización/rutas, abre eventos privados y ejecuta prueba acotada sin saltar gates."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", required=True)
    parser.add_argument("--backup-dir", required=True)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--checkpoint-id")
    parser.add_argument("--approver")
    parser.add_argument("--window-id")
    parser.add_argument("--restore-password-hashes", action="store_true")
    parser.add_argument("--accept-plaintext-password-hash-risk", action="store_true")
    parser.add_argument("--mailhost-map")
    parser.add_argument("--plan-dir", default="/opt/backup_tools/informes/restore/cuentas/prueba-00000001")
    parser.add_argument("--work-root", default="/opt/backup_tools/trabajo/restore/cuentas/prueba-00000001")
    parser.add_argument("--log-dir", default="/opt/backup_tools/logs/restore")
    args = parser.parse_args()
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        parser.error("Ejecutar como root en Ubuntu destino.")
    if args.execute and not all((args.checkpoint_id, args.approver, args.window_id)):
        parser.error("--execute exige checkpoint real, aprobador y ventana.")
    for value in (args.engine, args.backup_dir, args.plan_dir, args.work_root, args.log_dir):
        p = Path(value)
        if not p.is_absolute() or p == Path(p.anchor) or any(parent.is_symlink() for parent in (p, *p.parents)) or ".." in p.parts:
            parser.error("Usar rutas absolutas sin enlaces ni '..'.")
    if not Path(args.engine).is_file():
        parser.error("Motor local confiable no encontrado.")
    os.umask(0o077)
    api = runpy.run_path(args.engine)
    if api.get("SCRIPT_VERSION") != "1.0.13":
        parser.error("Se requiere el motor 1.0.13 que verifica creación y errores internos.")
    log = api["EventLog"](Path(args.log_dir))
    # Las funciones de runpy conservan su propio globals; enlazar ahí el log.
    api["emit_event"].__globals__["EVENT_LOG"] = log
    print("Log de eventos: " + str(log.path), file=sys.stderr, flush=True)
    try:
        api["emit_event"]("prueba_individual_inicio", object_id=ACCOUNT_ID)
        result = run_trial(api, args)
        api["emit_event"]("prueba_individual_fin", object_id=ACCOUNT_ID, returncode=result)
        return result
    except KeyboardInterrupt:
        api["emit_event"]("prueba_individual_interrumpida", object_id=ACCOUNT_ID)
        return 130
    except (api["RestoreError"], OSError, ValueError) as exc:
        api["emit_event"]("prueba_individual_error", object_id=ACCOUNT_ID, **api["event_error"](exc))
        # RestoreError del motor/ValueError propio son mensajes controlados; no volcar OSError.
        print("ERROR: " + (str(exc) if isinstance(exc, (api["RestoreError"], ValueError)) and not isinstance(exc, UnicodeError) else "Fallo de E/S; revisar permisos/espacio."), file=sys.stderr)
        return 1
    finally:
        api["emit_event"].__globals__["EVENT_LOG"] = None
        log.close()


if __name__ == "__main__":
    sys.exit(main())
