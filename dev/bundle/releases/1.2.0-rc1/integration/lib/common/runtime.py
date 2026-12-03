# SPDX-License-Identifier: MPL-2.0
"""Dispatch rc4: allowlist por composición, Python por rol y configuración aislada."""
import json
import os
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]


def composition(root=ROOT):
    """Leer composición instalada local; no consulta red ni importa motores."""
    with (Path(root) / "COMPOSITION.json").open(encoding="utf-8") as stream:
        return json.load(stream)


def configuration_arguments(arguments):
    """Limitar motor 1.x a configuración; rechazar cuentas y comandos de diagnóstico."""
    args = list(arguments)
    if args in (["--help"], ["-h"]):
        return args
    if not args or args[0] not in ("inspect", "plan", "restore"):
        raise ValueError("Configuración solo admite inspect, plan y restore; NO PROBADA")
    allowed = {"--help", "--backup-dir", "--log-dir", "--scope", "--plan-dir", "--mailhost-map",
               "--approved-plan", "--approved-plan-sha256", "--checkpoint-id", "--approver", "--window-id",
               "--work-root", "--journal", "--max-changes", "--stop-after-errors"}
    if any(arg.startswith("--") and arg.split("=", 1)[0] not in allowed for arg in args):
        raise ValueError("Opción no admitida: use nombres completos de configuración; cuentas usa 2.0.10")
    if any(arg.split("=", 1)[0] in ("--restore-password-hashes", "--accept-plaintext-password-hash-risk") for arg in args):
        raise ValueError("Para cuentas/hashes use szt-restore-cuentas 2.0.10")
    scopes = []
    for index, arg in enumerate(args):
        if arg == "--scope":
            if index + 1 >= len(args):
                raise ValueError("Falta valor de scope")
            scopes.append(args[index + 1])
        elif arg.startswith("--scope="):
            scopes.append(arg.split("=", 1)[1])
    if len(scopes) > 1 or any(scope != "configuration" for scope in scopes):
        raise ValueError("szt-restore-configuracion solo permite --scope configuration")
    if args[0] in ("plan", "restore") and not scopes and not any(a in args for a in ("--help", "-h")):
        args.extend(["--scope", "configuration"])
    return args


def build_command(program, arguments, root, definition=None):
    """Construir argv sin shell; conservar opciones excepto scope fijo de configuración."""
    definition = definition or composition(root)
    if program not in definition["components"]:
        raise ValueError("Programa fuera de allowlist")
    item = definition["components"][program]
    if any(not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value)
           for value in (program, item["version"], item["engine"])):
        raise ValueError("Nombre de motor/versión no permitido")
    args = configuration_arguments(arguments) if program == "restore-configuracion" else list(arguments)
    engine = Path(root) / "libexec" / program / item["version"] / item["engine"]
    if engine.is_symlink() or not engine.is_file():
        raise ValueError("Motor ausente o no regular")
    engine.resolve().relative_to(Path(root).resolve())
    for parent in engine.parents:
        if parent.is_symlink():
            raise ValueError("Padre de motor no puede ser enlace")
        if parent == Path(root):
            break
    executable = "/usr/bin/bash" if item["kind"] == "bash" else sys.executable
    return [executable, str(engine)] + args


def dispatch(program, arguments, root):
    """Resolver motor/version; códigos informativos sin mutación y exec solo POSIX."""
    try:
        data = composition(root)
        item = data["components"].get(program)
        if item is None:
            raise ValueError("Programa fuera de allowlist")
        minimum = tuple(item["minimum_python"])
        if sys.version_info[:2] < minimum:
            raise ValueError("{} requiere Python {}.{}; no actualiza Python del servidor".format(program, *minimum))
        if program == "restore-configuracion":
            print("AVISO: restore-configuracion 1.0.13 — NO PROBADA; solo configuración", file=sys.stderr)
        if arguments == ["--version"]:
            print(item["version"])
            return 0
        if arguments == ["--operator-help"]:
            print("Usuario: {}. Bundle {}. Python {}.{}+. Estado: {}. {}".format(
                item["user"], data["bundle"], *minimum, item["validation"],
                "NO PROBADA. Solo scope configuration." if program == "restore-configuracion" else
                "Use --help y la guía del componente. Backup y restore tienen formatos separados."))
            return 0
        if arguments == ["--bundle-layout"]:
            print(json.dumps({"bundle": data["bundle"], "release": str(root),
                "operations": "/opt/backup_tools/operaciones/restore",
                "components": {name: value["version"] for name, value in data["components"].items()}}, sort_keys=True))
            return 0
        if program == "restore-configuracion" and any(arg in ("--help", "-h") for arg in arguments):
            configuration_arguments(arguments)
            print("NO PROBADA — szt-restore-configuracion 1.0.13\n"
                  "Uso: inspect|plan|restore --backup-dir RUTA [opciones]\n"
                  "Alcance exclusivo: --scope configuration. No expone el menú ni otros alcances.\n"
                  "inspect: --backup-dir, --log-dir\n"
                  "plan: --backup-dir, --plan-dir, --mailhost-map, --log-dir\n"
                  "restore: --backup-dir, --approved-plan, --approved-plan-sha256,\n"
                  "  --checkpoint-id, --approver, --window-id, --work-root, --journal,\n"
                  "  --max-changes, --stop-after-errors, --log-dir\n"
                  "Revise la guía y el plan; la configuración puede afectar globales, COS,\n"
                  "dominios, recursos y listas. Requiere checkpoint externo recuperable.")
            return 0
        if os.name != "posix":
            raise ValueError("Ejecute las fases operativas en Ubuntu/Zimbra")
        command = build_command(program, arguments, root, data)
        os.execv(command[0], command)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print("BLOQUEADO: {}".format(exc), file=sys.stderr)
        return 2
