# SPDX-License-Identifier: MPL-2.0
"""Reintentos explícitos, sin alterar planes ni eventos anteriores."""
import argparse
import contextlib
import json
import os
import re
import sys
import tempfile
import uuid
from pathlib import Path


def assert_no_local_import(engine):
    """Rechazar clientes REST aún activos; no certifica actividad interna de mailboxd."""
    proc = Path("/proc")
    if os.name != "posix" or not proc.is_dir():
        raise engine.RestoreError("Fix apply requiere Linux y /proc accesible")
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            arguments = (entry / "cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError, ProcessLookupError):
            continue
        except PermissionError:
            raise engine.RestoreError("No se puede descartar importación local; ejecutar fix como root")
        if any(arg.lower() == b"postresturl" for arg in arguments):
            raise engine.RestoreError("Hay un cliente REST local activo; no autorizar reintento")


def validate_selection(engine, plan, options):
    account = options.get("account")
    if account:
        engine.validate_account(account)
        matches = [r for r in plan["accounts"] if engine.destination_account(r) == account]
        if len(matches) != 1:
            raise engine.RestoreError("--account debe identificar un destino único del plan")


def selected(engine, plan, action, options):
    account = options.get("account")
    if not account:
        return True
    row = next(r for r in plan["accounts"] if r["id"] == action["account_id"])
    return engine.destination_account(row) == account


def selection_can_run(engine, plan, journal, options):
    states = engine.read_journal(Path(journal))
    return all(options.get("defer_uncertain") or not selected(engine, plan, a, options)
               or states.get(engine.action_unit_id(plan, a), {}).get("status") not in ("running", "failed")
               for a in plan["actions"] if a["status"] == "pending")


def defer_action(engine, plan, action, states):
    options = getattr(engine, "RETRY_OPTIONS", {})
    if not selected(engine, plan, action, options):
        return True
    return bool(options.get("defer_uncertain") and
                states.get(engine.action_unit_id(plan, action), {}).get("status") in ("running", "failed"))


def validate_transition(engine, event, previous):
    if event["status"] != "pending":
        return
    if (not previous or previous.get("status") not in ("running", "failed")
            or previous.get("verification") is not None
            or event.get("recovery") != "retry-skip-v1"
            or event.get("kind") != "messages"
            or event.get("retry_policy") != "skip"
            or event.get("previous_event_sha256") != previous.get("event_sha256")
            or event.get("server_import_inactive_ack") is not True
            or not re.fullmatch(r"[A-Za-z0-9._-]{3,80}", event.get("operator", ""))
            or not re.fullmatch(r"[A-Za-z0-9._-]{3,120}", event.get("reason", ""))):
        raise engine.RestoreError("Transición pending sin autorización de reintento válida")


def journal_path(engine, plan, precheck, value):
    path = Path(value)
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise engine.RestoreError("Journal absoluto regular existente requerido")
    engine.require_regular_file(path, engine.MAX_TEXT)
    root = Path(precheck["work_root"]).resolve()
    if root != Path(plan["capacity"]["work_root"]).resolve():
        raise engine.RestoreError("work-root contradictorio")
    try:
        path.resolve().relative_to(root)
    except ValueError:
        raise engine.RestoreError("Journal fuera de work-root")
    import restore_operation as ops
    ops.private_directory(engine, root)
    ops.private_directory(engine, path.parent)
    if path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o077:
        raise engine.RestoreError("Journal debe pertenecer al operador y ser privado")
    return path


def fix_unit(engine, args):
    import restore_operation as ops
    plan = engine.load_and_validate_plan(args.plan, args.plan_sha256)
    precheck = engine.load_precheck(args.precheck_report, plan)
    path = journal_path(engine, plan, precheck, args.journal)
    if plan.get("collision_policy") != "skip" or plan["source"].get("validation_mode") == "trust-prevalidated":
        raise engine.RestoreError("Fix exige skip y artefactos de validación estricta")
    matches = [a for a in plan["actions"] if a["status"] == "pending" and a["kind"] == "messages"
               and (a["account_id"] == args.account_id if args.account_id else
                    selected(engine, plan, a, {"account": args.account}))]
    if len(matches) != 1:
        raise engine.RestoreError("Seleccionar exactamente una unidad messages del plan")
    action = matches[0]
    unit = engine.action_unit_id(plan, action)
    # Mismo orden de locks que restore: ejecución, cuentas destino, journal.
    with contextlib.ExitStack() as stack:
        stack.enter_context(engine.exclusive_lock(path.parent / ".execution.lock"))
        if args.apply:
            if not args.confirm_no_active_import:
                raise engine.RestoreError("Confirmar ausencia de importación activa en Zimbra")
            ops.private_directory(engine, ops.TARGET_LOCK_ROOT)
            for account in sorted({engine.destination_account(r) for r in plan["accounts"]}):
                key = engine.sha256_bytes(account.encode("utf-8"))
                stack.enter_context(engine.exclusive_lock(ops.TARGET_LOCK_ROOT / (key + ".lock")))
            assert_no_local_import(engine)
        stack.enter_context(engine.exclusive_lock(Path(str(path) + ".lock")))
        ops.journal_status(engine, plan, path)
        states = engine.read_journal(path)
        previous = states.get(unit, {})
        if previous.get("status") == "pending" and previous.get("recovery") == "retry-skip-v1":
            return {"status": "already-pending", "unit_id": unit}
        if previous.get("status") not in ("running", "failed") or previous.get("verification") is not None:
            raise engine.RestoreError("Solo running/failed de importación admite fix; no fallo de verificación")
        expected = "FIX " + plan["plan_sha256"] + " " + action["account_id"]
        if args.apply and args.confirmation != expected:
            raise engine.RestoreError("Confirmación requerida: " + expected)
        # Verificar respaldo y extraer estrictamente el TGZ, sin enviar nada a Zimbra.
        backup = engine.inspect_plan_backup(plan)
        if backup["manifest_sha256"] != plan["source"]["manifest_sha256"]:
            raise engine.RestoreError("Respaldo modificado")
        with tempfile.TemporaryDirectory(prefix="fix-check-", dir=str(Path(precheck["work_root"]))) as temp:
            engine.extract_messages_bundle(Path(plan["source"]["backup_root"]), action["artifact"],
                Path(temp), plan["source"], trust_prevalidated=False,
                expected_sha256=action.get("expected_sha256"))
        report = {"status": "dry-run", "unit_id": unit, "account_id": action["account_id"],
                  "previous_status": previous["status"], "retry_policy": "skip",
                  "confirmation_required": expected,
                  "warning": "Reimportación completa; skip no certifica ausencia de duplicados"}
        if not args.apply:
            return report
        # Copia exclusiva y durable antes de anexar; no se reescribe el original.
        snapshot = path.with_name(path.name + ".before-fix-" + uuid.uuid4().hex)
        data = path.read_bytes()
        with snapshot.open("xb") as handle:
            os.chmod(snapshot, 0o600)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        event = {"timestamp_utc": engine.utc_now(), "unit_id": unit,
                 "plan_sha256": plan["plan_sha256"], "account_id": action["account_id"],
                 "kind": "messages", "status": "pending", "recovery": "retry-skip-v1",
                 "retry_policy": "skip", "previous_event_sha256": previous["event_sha256"],
                 "operator": args.operator, "reason": args.reason,
                 "server_import_inactive_ack": True,
                 "artifact_sha256": action.get("expected_sha256"),
                 "journal_before_sha256": engine.sha256_bytes(data)}
        validate_transition(engine, event, previous)
        engine.append_jsonl(path, event)
        ops.journal_status(engine, plan, path)
        report.update(status="pending", journal_snapshot=str(snapshot))
        return report


def main(engine, argv):
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Autorizar reintento skip sin editar plan/precheck")
    for flag in ("plan", "plan-sha256", "precheck-report", "journal"):
        parser.add_argument("--" + flag, required=True)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--account-id")
    group.add_argument("--account", help="Cuenta destino exacta dentro del plan")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    parser.add_argument("--confirm-no-active-import", action="store_true")
    parser.add_argument("--operator")
    parser.add_argument("--reason")
    parser.add_argument("--confirmation")
    parser.add_argument("--retry-policy", choices=("skip",), default="skip")
    parser.add_argument("--kind", choices=("messages",), default="messages")
    args = parser.parse_args(argv)
    try:
        if args.account:
            engine.validate_account(args.account)
        if args.apply and (not re.fullmatch(r"[A-Za-z0-9._-]{3,80}", args.operator or "")
                           or not re.fullmatch(r"[A-Za-z0-9._-]{3,120}", args.reason or "")):
            raise engine.RestoreError("Operador/motivo: identificadores 3..80/120 sin PII ni espacios")
        print(json.dumps(fix_unit(engine, args), sort_keys=True))
        return 0
    except (engine.RestoreError, OSError, ValueError, KeyError) as exc:
        print("BLOQUEADO: " + str(exc), file=sys.stderr)
        return 2
