# SPDX-License-Identifier: MPL-2.0
# Responsable técnico: Javier Togra, Segurinfor CA, Ecuador
"""Operaciones persistentes, estados, confirmación y gates de capacidad para CLI 1.7."""
import argparse
import restore_progress as progress
import contextlib
import json
import os
import sys
import uuid
from pathlib import Path
import restore_capacity as capacity
import partial_recovery

SCHEMA = "zimbra-mailbox-operation-v1"
TARGET_LOCK_ROOT = Path("/opt/backup_tools/locks/restore-buzones")


def private_directory(engine, path):
    """Validar ruta absoluta existente de propietario efectivo y sin acceso de terceros."""
    path = Path(path)
    if not path.is_absolute() or path.is_symlink() or not path.is_dir():
        raise engine.RestoreError("Directorio privado absoluto requerido: {}".format(path))
    if path.stat().st_uid != os.geteuid() or path.stat().st_mode & 0o077:
        raise engine.RestoreError("Directorio debe pertenecer al operador y tener permisos 0700")
    return path.resolve()


def initialize(engine, argv):
    """Crear operación nueva sin sobrescribir rutas; no consulta ni modifica Zimbra."""
    parser = argparse.ArgumentParser(description="Inicializar operación privada de restauración")
    parser.add_argument("--operation", required=True, help="Ruta absoluta nueva a operation.json")
    parser.add_argument("--backup-dir", required=True)
    parser.add_argument("--source-backup-id", required=True)
    parser.add_argument("--compatibility", default=str(Path(__file__).parent / "config/restore/mailbox-compatibility-v1.json"))
    args = parser.parse_args(argv)
    output = Path(args.operation)
    if not output.is_absolute() or output.name != "operation.json" or output.parent.exists():
        raise engine.RestoreError("init requiere operation.json dentro de un directorio nuevo absoluto")
    parent = output.parent.parent
    private_directory(engine, parent)
    backup = Path(args.backup_dir)
    if not backup.is_absolute() or backup.is_symlink() or not backup.is_dir():
        raise engine.RestoreError("Respaldo debe ser directorio absoluto existente")
    engine.validate_backup_id(args.source_backup_id)
    if backup.name != args.source_backup_id:
        raise engine.RestoreError("El ID no coincide con el nombre del directorio de respaldo")
    engine.load_compatibility(args.compatibility)
    output.parent.mkdir(mode=0o700)
    for name in ("informes", "trabajo"):
        (output.parent / name).mkdir(mode=0o700)
    value = {"schema": SCHEMA, "tool_version": engine.TOOL_VERSION, "operation_id": "OP-" + uuid.uuid4().hex,
             "created_at_utc": engine.utc_now(), "backup_dir": str(backup.resolve()),
             "source_backup_id": args.source_backup_id, "compatibility": str(Path(args.compatibility).resolve()),
             "root": str(output.parent.resolve())}
    value["descriptor_sha256"] = engine.sha256_bytes(engine.canonical_bytes(value))
    engine.atomic_json(output, value)
    print(str(output))
    return 0


def load_operation(engine, path):
    """Leer JSON protegido y validar versión, hash y raíz; no ejecuta configuración."""
    path = Path(path)
    if not path.is_absolute() or path.is_symlink():
        raise engine.RestoreError("operation debe ser archivo absoluto regular")
    private_directory(engine, path.parent)
    value = engine.read_json(path)
    expected = dict(value)
    supplied = expected.pop("descriptor_sha256", None)
    if (value.get("schema") != SCHEMA or value.get("tool_version") not in engine.COMPATIBLE_PLAN_VERSIONS
            or value.get("root") != str(path.parent.resolve())
            or supplied != engine.sha256_bytes(engine.canonical_bytes(expected))
            or path.stat().st_mode & 0o077 or path.stat().st_uid != os.geteuid()):
        raise engine.RestoreError("Descriptor de operación inválido o no protegido")
    for name in ("informes", "trabajo"):
        private_directory(engine, path.parent / name)
    return value


def journal_status(engine, plan, path):
    """Verificar cadena, pertenencia y estados conocidos; devolver resumen sin mutaciones."""
    path = Path(path)
    if path.is_symlink():
        raise engine.RestoreError("Journal no puede ser enlace simbólico")
    if path.exists():
        engine.require_regular_file(path, engine.MAX_TEXT)
        if path.stat().st_size:
            with path.open("rb") as handle:
                handle.seek(-1, 2)
                if handle.read(1) != b"\n":
                    raise engine.RestoreError("Journal truncado: falta terminador; no se reintenta")
    events, _ = engine.parse_journal_events(path)
    allowed = {engine.action_unit_id(plan, a): a for a in plan["actions"] if a["status"] == "pending"}
    known = ("running", "restored", "verified", "failed", "pending")
    previous_states = {}
    for event in events:
        action = allowed.get(event.get("unit_id"))
        if (action is None or event.get("plan_sha256") != plan["plan_sha256"]
                or event.get("account_id") != action["account_id"] or event.get("kind") != action["kind"]
                or event.get("status") not in known):
            raise engine.RestoreError("Journal ajeno al plan o con estados no admitidos")
        import restore_retry
        restore_retry.validate_transition(engine, event, previous_states.get(event["unit_id"]))
        previous_states[event["unit_id"]] = event
    states = engine.read_journal(path)
    counts = {key: 0 for key in ("pending", "running", "restored", "verified", "failed")}
    counts["blocked"] = sum(1 for action in plan["actions"] if action["status"] == "blocked")
    for unit in allowed:
        counts[states.get(unit, {}).get("status", "pending")] += 1
    return {"plan_id": plan["plan_id"], "plan_sha256": plan["plan_sha256"], "counts": counts,
            "excluded_accounts": plan.get("excluded_accounts", []),
            "excluded_count": len(plan.get("excluded_accounts", [])),
            "completion_scope": "selected-recoverable-accounts",
            "resume_allowed": not (counts["running"] or counts["failed"]),
            "complete": not (counts["running"] or counts["failed"] or counts["pending"] or counts["blocked"])}


def fresh_report(directory, kind):
    """Elegir nombre único sin reemplazar informes de fases anteriores."""
    return str(Path(directory) / (kind + "-" + uuid.uuid4().hex + ".json"))


def install_hooks(engine, options):
    """Instalar gates en este proceso CLI; la fuente 1.6.1 permanece intacta."""
    original_build = engine.build_plan
    original_precheck = engine.precheck_plan
    original_execute = engine.execute_restore
    original_inspect = engine.inspect_backup
    original_verify = engine.verify_plan
    original_reconcile = engine.reconcile_plan

    def inspect(*args, **kwargs):
        """Añadir mediciones a inspect sin cambiar la validación original del respaldo."""
        backup = original_inspect(*args, **kwargs)
        if options.get("command") == "inspect":
            rows = backup["accounts"]
            selected = backup.get("inspected_source_accounts")
            if selected is not None:
                rows = [r for r in rows if r["account"] in selected]
            try:
                measured = capacity.inventory(engine, backup, rows)
                backup["capacity_estimate"] = {"status": "measured-source-only",
                    "expanded_bytes": sum(m["expanded_bytes"] for m in measured.values()),
                    "files": sum(m["files"] for m in measured.values()),
                    "peak_temporary_bytes": max((m["temporary_bytes"] for m in measured.values()), default=0),
                    "note": "La aprobación por partición requiere plan y selección destino"}
            except engine.RestoreError as exc:
                backup["capacity_estimate"] = {"status": "indeterminate", "reason": str(exc)}
        progress.update("inspeccion-completada", force=True, activity="inspeccion",
                        verified_accounts=backup.get("verified_account_count", 0),
                        total_accounts=len(backup["accounts"]))
        return backup

    def build(backup, target, compatibility, selected, *args, **kwargs):
        """Ligar mediciones, rutas y margen al hash de un plan nuevo."""
        plan = original_build(backup, target, compatibility, selected, *args, **kwargs)
        plan["excluded_accounts"] = partial_recovery.exclusions(backup, selected)
        plan["source_capture_status"] = backup["manifest"]["capture_status"]
        plan["source_pending_accounts"] = backup["manifest"].get("pending")
        plan["source_requested_accounts_summary"] = backup["manifest"].get("requested_accounts")
        config = {"margin_percent": options["margin"], "work_root": str(options["work"]),
                  "report_root": str(options["reports"]), "operation_id": options.get("operation_id"),
                  "compatibility_path": options["compatibility"]}
        try:
            config["volumes"] = capacity.discover_volumes(engine)
            blocks = capacity.volume_block_sizes(config["volumes"])
            config["measures"] = capacity.inventory(engine, backup, selected, blocks)
            config["assessment"] = capacity.evaluate(config["measures"], config["volumes"],
                config["work_root"], engine.mailbox_temp_root(), config["report_root"], config["margin_percent"])
        except (engine.RestoreError, capacity.CapacityMeasurementError) as exc:
            config["assessment"] = {"status": "indeterminate", "reason": str(exc), "margin_percent": options["margin"]}
        plan["capacity"] = config
        if config["assessment"]["status"] != "sufficient":
            plan["plan_status"] = "blocked"
        plan.pop("plan_sha256", None)
        plan.pop("plan_id", None)
        plan["plan_id"] = "RP-" + engine.sha256_bytes(engine.canonical_bytes(plan))[:20]
        plan["plan_sha256"] = engine.plan_hash(plan)
        return plan

    def guard(plan, journal=None):
        """Revalidar volúmenes y capacidad restante; conserva el margen y rutas del plan."""
        cfg = plan.get("capacity", {})
        if "measures" not in cfg or "volumes" not in cfg:
            capacity.assert_sufficient(engine, cfg.get("assessment", {}))
        if capacity.discover_volumes(engine) != cfg["volumes"]:
            raise engine.RestoreError("Cambió la topología de almacenamiento desde plan")
        if journal:
            journal_status(engine, plan, journal)
        done = engine.read_journal(Path(journal)) if journal else {}
        pending_ids = {a["account_id"] for a in plan["actions"] if a["status"] == "pending"
                       and done.get(engine.action_unit_id(plan, a), {}).get("status") not in ("restored", "verified")}
        if not pending_ids.issubset(cfg["measures"]):
            raise engine.RestoreError("Faltan mediciones para cuentas pendientes; genere un plan nuevo")
        measures = {key: item for key, item in cfg["measures"].items() if key in pending_ids}
        try:
            assessment = capacity.evaluate(measures, cfg["volumes"], cfg["work_root"], engine.mailbox_temp_root(),
                                           cfg["report_root"], cfg["margin_percent"])
        except capacity.CapacityMeasurementError as exc:
            raise engine.RestoreError(str(exc)) from exc
        capacity.assert_sufficient(engine, assessment)
        return assessment

    def precheck(plan, checkpoint_id, approver, window_id, matrix_path, work_root, **kwargs):
        """Exigir ruta ligada al plan y capacidad actual antes del precheck original."""
        if str(Path(work_root).resolve()) != plan.get("capacity", {}).get("work_root"):
            raise engine.RestoreError("work-root difiere del plan")
        assessment = guard(plan)
        report = original_precheck(plan, checkpoint_id, approver, window_id, matrix_path, work_root, **kwargs)
        report["capacity"] = assessment
        report.pop("report_sha256", None)
        report["report_sha256"] = engine.sha256_bytes(engine.canonical_bytes(report))
        return report

    def execute(plan, precheck, journal_path, confirmation, stop_after_errors=1, **kwargs):
        """Bloquear journals inciertos y ejecuciones simultáneas por cuenta destino."""
        status = journal_status(engine, plan, journal_path)
        import restore_retry
        engine.RETRY_OPTIONS = options
        restore_retry.validate_selection(engine, plan, options)
        if not status["resume_allowed"] and not restore_retry.selection_can_run(engine, plan, journal_path, options):
            raise engine.RestoreError("running/failed: conciliar y recuperar checkpoint; no se repite importación")
        guard(plan, journal_path)
        # Raíz fija por host para bloquear cuentas incluso entre operaciones/usuarios.
        lock_root = TARGET_LOCK_ROOT
        if not lock_root.exists():
            if os.geteuid() != 0:
                raise engine.RestoreError("root debe preparar /opt/backup_tools/locks/restore-buzones 0700")
            lock_root.mkdir(mode=0o700, parents=True, exist_ok=True)
        private_directory(engine, lock_root)
        with contextlib.ExitStack() as stack:
            for account in sorted({engine.destination_account(row) for row in plan["accounts"]}):
                key = engine.sha256_bytes(account.encode("utf-8"))
                stack.enter_context(engine.exclusive_lock(lock_root / (key + ".lock")))
            journal_status(engine, plan, journal_path)
            # Reutilizar el precheck aprobado y confirmar los datos vigentes del destino.
            latest = original_precheck(plan, precheck["checkpoint_id"], precheck["approver"],
                precheck["window_id"], options.get("compatibility", str(Path(__file__).parent /
                    "config/restore/mailbox-compatibility-v1.json")), precheck["work_root"],
                check_external_artifacts=False)
            latest["capacity"] = guard(plan, journal_path)
            latest.pop("report_sha256", None)
            latest["report_sha256"] = engine.sha256_bytes(engine.canonical_bytes(latest))
            engine.atomic_json(Path(fresh_report(plan["capacity"]["report_root"], "execution-precheck")), latest)
            return original_execute(plan, precheck, journal_path, confirmation, stop_after_errors,
                                    source_revalidated=True, **kwargs)

    def verify(plan, journal):
        """Validar pertenencia antes de anexar eventos de verificación."""
        journal_status(engine, plan, journal)
        return original_verify(plan, journal)

    def reconcile(plan, journal):
        """Validar pertenencia antes de informar resultados."""
        journal_status(engine, plan, journal)
        return original_reconcile(plan, journal)

    originals = {name: getattr(engine, name, None) for name in ("inspect_backup", "build_plan", "precheck_plan",
                 "execute_restore", "verify_plan", "reconcile_plan", "capacity_guard")}
    engine.inspect_backup = inspect
    engine.build_plan = build
    engine.precheck_plan = precheck
    engine.execute_restore = execute
    engine.verify_plan = verify
    engine.reconcile_plan = reconcile
    engine.capacity_guard = guard
    return originals


def status_parser(prog=None):
    """Define la consulta de estado por rutas explícitas, sin invocar Zimbra."""
    parser = argparse.ArgumentParser(prog=prog, description="Consultar el estado del plan y journal.")
    parser.add_argument("--plan", required=True, help="Plan JSON de la operación")
    parser.add_argument("--plan-sha256", required=True, help="SHA-256 aprobado del plan")
    parser.add_argument("--journal", required=True, help="Journal de la operación")
    return parser


def add_recovery_arguments(parser):
    """Añade opciones de selección y aplazamiento de restore y resume."""
    parser.add_argument("--account", help="Seleccionar una sola cuenta destino del plan")
    parser.add_argument("--defer-uncertain", action="store_true", help="Dejar aparte las cuentas inciertas")


def print_recovery_help(engine, command):
    """Escribe la ayuda de status o resume sin abrir archivos de la operación."""
    prog = "{} {}".format(Path(sys.argv[0]).name, command)
    if command == "status":
        parser = status_parser(prog=prog)
    else:
        parser = argparse.ArgumentParser(prog=prog, description="Continuar una restauración en laboratorio.")
        engine.add_restore_arguments(parser)
        add_recovery_arguments(parser)
    parser.add_argument("--operation", help="Descriptor que resuelve las rutas de la operación")
    parser.epilog = (
        "Los argumentos obligatorios corresponden al modo de rutas explícitas. "
        "Con --operation, el descriptor resuelve esas rutas. Consulte GUIA-DE-USO.md."
    )
    parser.print_help()


def main(engine, argv=None):
    """Resolver operación/CLI clásica, instalar controles y devolver 0 o 2."""
    os.umask(0o077)
    engine.RETRY_OPTIONS = {}
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "init":
        try:
            return initialize(engine, argv[1:])
        except (engine.RestoreError, OSError) as exc:
            print("BLOQUEADO: {}".format(exc), file=sys.stderr)
            return 2
    if not argv or "--help" in argv or "-h" in argv or argv == ["--version"]:
        if argv and argv[0] in ("resume", "status"):
            print_recovery_help(engine, argv[0])
            return 0
        return engine.legacy_main(argv)
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--operation")
    if argv[0] in ("resume", "restore"):
        add_recovery_arguments(parser)
    parser.add_argument("--capacity-margin", type=int, default=30)
    special, args = parser.parse_known_args(argv)
    command = args[0]
    options = {"command": command, "margin": special.capacity_margin,
               "account": getattr(special, "account", None),
               "defer_uncertain": getattr(special, "defer_uncertain", False)}
    try:
        if not 30 <= special.capacity_margin <= 1000:
            raise engine.RestoreError("--capacity-margin debe estar entre 30 y 1000")
        operation = load_operation(engine, special.operation) if special.operation else None
        root = Path(operation["root"]) if operation else None
        if operation:
            reports, work = root / "informes", root / "trabajo"
            options.update(reports=reports, work=work, operation_id=operation["operation_id"], compatibility=operation["compatibility"])
            def supply(flag, value):
                """Añadir valor ligado a operación; rechazar overrides contradictorios."""
                supplied = []
                for index, argument in enumerate(args):
                    if argument == flag:
                        if index + 1 >= len(args):
                            raise engine.RestoreError("Falta valor para {}".format(flag))
                        supplied.append(args[index + 1])
                    elif argument.startswith(flag + "="):
                        supplied.append(argument.split("=", 1)[1])
                if any(item != str(value) for item in supplied):
                    raise engine.RestoreError("{} contradice la operación".format(flag))
                if not supplied:
                    args.extend([flag, str(value)])
            if command in ("inspect", "plan"):
                supply("--backup-dir", operation["backup_dir"])
                supply("--source-backup-id", operation["source_backup_id"])
            if command in ("plan", "precheck"):
                supply("--compatibility", operation["compatibility"])
            if command == "plan":
                supply("--work-root", work)
            if command in ("precheck", "restore", "resume", "verify", "reconcile", "status", "rollback-plan"):
                plan = engine.load_and_validate_plan(reports / "plan.json")
                if plan.get("capacity", {}).get("operation_id") != operation["operation_id"]:
                    raise engine.RestoreError("Plan ajeno a operación")
                if command == "status":
                    print(json.dumps(journal_status(engine, plan, work / "mensajes.jsonl"), sort_keys=True))
                    return 0
                supply("--plan", reports / "plan.json")
                supply("--plan-sha256", plan["plan_sha256"])
            if command in ("restore", "resume"):
                candidates = sorted(reports.glob("precheck-*.json"), key=lambda p: p.stat().st_mtime_ns)
                if not candidates:
                    raise engine.RestoreError("Falta precheck de esta operación")
                supply("--precheck-report", candidates[-1])
            if command in ("restore", "resume", "verify", "reconcile"):
                supply("--journal", work / "mensajes.jsonl")
            if command == "precheck":
                supply("--work-root", work)
            if command in ("inspect", "plan", "precheck", "verify", "reconcile", "rollback-plan"):
                supply("--output", reports / "plan.json" if command == "plan" else fresh_report(reports, command))
        elif command == "status":
            parsed = status_parser().parse_args(args[1:])
            plan = engine.load_and_validate_plan(parsed.plan, parsed.plan_sha256)
            print(json.dumps(journal_status(engine, plan, parsed.journal), sort_keys=True))
            return 0
        if command == "resume":
            args[0] = "restore"
        parsed = engine.build_parser().parse_args(args)
        if command == "plan":
            options["work"] = private_directory(engine, parsed.work_root)
            options["reports"] = private_directory(engine, Path(parsed.output).parent)
            options["compatibility"] = str(Path(parsed.compatibility).resolve())
        if hasattr(parsed, "output") and Path(parsed.output).exists():
            raise engine.RestoreError("La salida ya existe; no se sobrescribe evidencia")
        if command in ("restore", "resume"):
            plan = engine.load_and_validate_plan(parsed.plan, parsed.plan_sha256)
            pre = engine.load_precheck(parsed.precheck_report, plan)
            status = journal_status(engine, plan, parsed.journal)
            print("Destino: {}\nPlan: {}\nMensajes: {}\nCheckpoint: {}\nEstados: {}".format(
                plan["target"]["hostname"], plan["plan_id"], plan["messages"],
                pre.get("checkpoint_id", "ver reporte"), status["counts"]), file=sys.stderr)
            for row in plan["accounts"]:
                print("Cuenta: {} -> {}".format(row["account"], engine.destination_account(row)), file=sys.stderr)
            print("Cuentas excluidas del plan: {}. Consulte excluded_accounts en plan/status/reconcile.".format(
                len(plan.get("excluded_accounts", []))), file=sys.stderr)
            print("Política: skip. Para confirmar escriba exactamente:\nRESTAURAR " + plan["plan_sha256"], file=sys.stderr)
        if hasattr(parsed, "output"):
            private_directory(engine, Path(parsed.output).parent)
        if not operation and command in ("restore", "resume"):
            # CLI clásica debe reusar la misma matriz explícita fijada durante plan.
            options["compatibility"] = plan["capacity"]["compatibility_path"]
        originals = install_hooks(engine, options)
        lock_path = root / ".operation.lock" if root else (
            Path(parsed.output).parent / ".evidence.lock" if hasattr(parsed, "output") else
            Path(parsed.journal).parent / ".execution.lock")
        try:
            with engine.exclusive_lock(lock_path):
                if hasattr(parsed, "output") and Path(parsed.output).exists():
                    raise engine.RestoreError("La salida ya existe; no se sobrescribe evidencia")
                return engine.legacy_main(args)
        finally:
            engine.RETRY_OPTIONS = {}
            for name, original in originals.items():
                if original is None:
                    delattr(engine, name)
                else:
                    setattr(engine, name, original)
    except (engine.RestoreError, OSError, ValueError, EOFError) as exc:
        print("BLOQUEADO: {}".format(exc), file=sys.stderr)
        return 2
