#!/usr/bin/env python3
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA; país: Ecuador
# SPDX-License-Identifier: MPL-2.0
"""Preparación administrativa 2.1.0: plan -> journal -> crear/corregir -> verificar.

Solo root en Ubuntu/POSIX. No recorre datos ni ejecuta motores. La política y el
release son fijos; todo acceso mutante usa descriptores sin seguir enlaces.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import PurePosixPath
import stat
import sys

from .directory_policy import ROOT, RELEASE_VERSION, POLICY_VERSION, directories

MAX_CATALOG_BYTES = 2 * 1024 * 1024
MAX_JOURNAL_BYTES = 8 * 1024 * 1024


def timestamp():
    """Devuelve instante UTC para evidencia administrativa."""
    return datetime.now(timezone.utc).isoformat()


def validate_path(value):
    """Normaliza ruta absoluta dentro de la raíz fija; rechaza ambigüedades."""
    path = PurePosixPath(value)
    if (not path.is_absolute() or ".." in path.parts or str(path) != str(value)
            or not (str(path) == ROOT or str(path).startswith(ROOT + "/"))):
        raise ValueError("Ruta fuera de política o no canónica")
    return path


def no_acl(fd):
    """Bloquea ACL POSIX ampliadas/default; no las modifica ni las oculta."""
    names = os.listxattr(fd)
    if any(name in names for name in ("system.posix_acl_access", "system.posix_acl_default")):
        raise ValueError("ACL POSIX no prevista; revisar manualmente")


def safe_directory(fd):
    """Exige padre root, sin escritura de terceros ni ACL ampliadas."""
    info = os.fstat(fd)
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
        raise ValueError("Padre inseguro: requiere root y ausencia de escritura de grupo/otros")
    no_acl(fd)


@contextmanager
def parent_fd(value):
    """Abre padre mediante recorrido seguro desde /; no sigue enlaces."""
    path = PurePosixPath(value)
    if not path.is_absolute() or ".." in path.parts or str(path) != str(value):
        raise ValueError("Ruta absoluta canónica requerida")
    fd = os.open("/", os.O_RDONLY | os.O_DIRECTORY)
    try:
        safe_directory(fd)
        for part in path.parts[1:-1]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            safe_directory(fd)
        yield fd, path.name
    finally:
        os.close(fd)


def inspect(value):
    """Devuelve stat sin enlaces; None si la ruta o un padre aún no existe."""
    validate_path(value)
    try:
        with parent_fd(value) as (fd, name):
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if not (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode)):
                raise ValueError("Objeto no regular/directorio o enlace")
            target = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            try:
                if identity(os.fstat(target)) != identity(info):
                    raise ValueError("El objeto cambió durante inspección")
                no_acl(target)
            finally:
                os.close(target)
            return info
    except FileNotFoundError:
        return None


def identity(info):
    """Identidad persistida para detectar reemplazos entre fases."""
    return [info.st_dev, info.st_ino]


def attributes(info):
    """UID, GID y bits de modo, sin contenido de archivos."""
    return [info.st_uid, info.st_gid, stat.S_IMODE(info.st_mode)]


def read_trusted(value, limit):
    """Lee archivo root privado/no escribible por terceros con tamaño acotado."""
    with parent_fd(value) as (fd, name):
        target = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        try:
            info = os.fstat(target)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022 or info.st_nlink != 1:
                raise ValueError("Archivo administrativo/código inseguro")
            no_acl(target)
            if info.st_size > limit:
                raise ValueError("Archivo excede límite administrativo")
            with os.fdopen(os.dup(target), "rb") as stream:
                data = stream.read(limit + 1)
            if len(data) > limit:
                raise ValueError("Archivo creció durante lectura")
            return data
        finally:
            os.close(target)


def code_policy():
    """Verifica catálogo del release propio y devuelve objetos explícitos de código.

    La autenticidad del paquete se verifica antes de invocar esta herramienta.
    No incluye otros releases ni archivos no catalogados.
    """
    release = ROOT + "/versiones/" + RELEASE_VERSION
    catalog = read_trusted(release + "/SHA256SUMS", MAX_CATALOG_BYTES).decode("utf-8")
    names = set()
    for line in catalog.splitlines():
        digest, relative = line.split("  ", 1)
        rel = PurePosixPath(relative)
        if (len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)
                or rel.is_absolute() or ".." in rel.parts or str(rel) != relative
                or relative in names or relative in (".", "SHA256SUMS")):
            raise ValueError("Catálogo de código inválido")
        names.add(relative)
        actual = hashlib.sha256(read_trusted(release + "/" + relative, 32 * 1024 * 1024)).hexdigest()
        if actual != digest:
            raise ValueError("Integridad del código no coincide con catálogo")
    required = {"RELEASE.json", "bin/szt-permisos", "lib/common/permissions.py"}
    if not required.issubset(names):
        raise ValueError("Catálogo incompleto")
    metadata = json.loads(read_trusted(release + "/RELEASE.json", MAX_CATALOG_BYTES))
    if metadata.get("bundle") != RELEASE_VERSION:
        raise ValueError("Release instalado no coincide con herramienta")
    result = {release: ("root", "zimbra", 0o750, "directory")}
    for name in sorted(names | {"SHA256SUMS"}):
        path = PurePosixPath(release) / name
        for parent in path.parents:
            if str(parent) == release or str(parent).startswith(release + "/"):
                result[str(parent)] = ("root", "zimbra", 0o750, "directory")
        mode = 0o750 if path.parent == PurePosixPath(release) / "bin" else 0o640
        result[str(path)] = ("root", "zimbra", mode, "file")
    return result


def policy(include_code=True):
    """Resuelve una única lista de rutas autorizadas y UID/GID locales."""
    import grp
    import pwd
    result = {str(PurePosixPath(ROOT) / name): (user, group, mode, "directory")
              for name, user, group, mode in directories()}
    if include_code:
        result.update(code_policy())
    entries = []
    for path, (user, group, mode, kind) in result.items():
        entries.append({"path": path, "after": [pwd.getpwnam(user).pw_uid, grp.getgrnam(group).gr_gid, mode], "kind": kind})
    return sorted(entries, key=lambda row: (len(PurePosixPath(row["path"]).parts), row["path"]))


def plan(entries):
    """Audita todas las rutas; acumula ausencias, diferencias y bloqueos sin escribir."""
    rows = []
    for entry in entries:
        row = dict(entry)
        try:
            info = inspect(row["path"])
            if info is None:
                if row["kind"] != "directory":
                    raise ValueError("Código ausente: reinstale paquete verificado")
                row.update(action="create", before=None, identity=None)
            else:
                directory = stat.S_ISDIR(info.st_mode)
                if directory != (row["kind"] == "directory"):
                    raise ValueError("Tipo de objeto incorrecto")
                if not directory and info.st_nlink != 1:
                    raise ValueError("Enlace duro no admitido en código")
                row.update(before=attributes(info), identity=identity(info))
                row["action"] = "keep" if row["before"] == row["after"] else "correct"
        except (OSError, ValueError) as error:
            row.update(action="blocked", reason=str(error))
        rows.append(row)
    return rows


def write_event(stream, event):
    """Persiste un evento JSONL y fuerza escritura antes del siguiente paso."""
    stream.write(json.dumps({"utc": timestamp(), **event}, sort_keys=True) + "\n")
    stream.flush()
    os.fsync(stream.fileno())


@contextmanager
def private_file(path, create):
    """Abre journal exclusivo/lectura directamente bajo /root, sin seguir enlaces."""
    pure = PurePosixPath(path)
    if pure.parent != PurePosixPath("/root") or str(pure) != path or pure.name in (".", ".."):
        raise ValueError("Journal debe ser un archivo directamente bajo /root")
    with parent_fd(path) as (fd, name):
        info = os.fstat(fd)
        if info.st_mode & 0o077:
            raise ValueError("/root debe ser privado (0700)")
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL if create else os.O_RDONLY
        target = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=fd)
        with os.fdopen(target, "w" if create else "r", encoding="utf-8") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077 or info.st_nlink != 1:
                raise ValueError("Journal no privado o no regular")
            if info.st_size > MAX_JOURNAL_BYTES:
                raise ValueError("Journal demasiado grande")
            yield stream


@contextmanager
def admin_lock():
    """Exclusión mutua de esta herramienta en /root, sin crear árbol operativo."""
    import fcntl
    with parent_fd("/root/.szt-permisos.lock") as (fd, name):
        if os.fstat(fd).st_mode & 0o077:
            raise ValueError("/root debe ser privado")
        target = os.open(name, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=fd)
        try:
            info = os.fstat(target)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077 or info.st_nlink != 1:
                raise ValueError("Lock administrativo inseguro")
            fcntl.flock(target, fcntl.LOCK_EX | fcntl.LOCK_NB)
            yield
        finally:
            os.close(target)


def mutate(row):
    """Crea o corrige objeto exacto, validando identidad por descriptor."""
    path = row["path"]
    validate_path(path)
    with parent_fd(path) as (fd, name):
        if row["action"] == "create":
            os.mkdir(name, 0o700, dir_fd=fd)
        target = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        try:
            info = os.fstat(target)
            if stat.S_ISDIR(info.st_mode) != (row["kind"] == "directory"):
                raise ValueError("Tipo de objeto cambió")
            if row["action"] == "correct" and (identity(info) != row["identity"] or attributes(info) != row["before"]):
                raise ValueError("Objeto cambió desde la planificación")
            no_acl(target)
            os.fchown(target, *row["after"][:2])
            os.fchmod(target, row["after"][2])
            result = os.fstat(target)
            if attributes(result) != row["after"]:
                raise ValueError("No coincide la verificación posterior")
            return identity(result)
        finally:
            os.close(target)


def capacity(rows, minimum_mib, minimum_inodes):
    """Verifica filesystem escribible y reserva mínima en cada padre existente."""
    if minimum_mib < 1 or minimum_inodes < 1:
        raise ValueError("Reservas mínimas deben ser positivas")
    checked = set()
    for row in rows:
        if row["action"] in ("keep", "blocked"):
            continue
        candidate = PurePosixPath(row["path"]).parent
        while True:
            try:
                with parent_fd(str(candidate / ".szt-capacity-probe")) as (fd, _):
                    device = os.fstat(fd).st_dev
                    if device not in checked:
                        values = os.fstatvfs(fd)
                        if values.f_flag & os.ST_RDONLY:
                            raise ValueError("Filesystem de solo lectura")
                        if values.f_bavail * values.f_frsize < minimum_mib * 1024 * 1024 or values.f_favail < minimum_inodes:
                            raise ValueError("Reserva de espacio/inodos administrativos insuficiente")
                        checked.add(device)
                break
            except FileNotFoundError:
                if candidate == candidate.parent:
                    raise
                candidate = candidate.parent


def apply_plan(rows, journal, create_missing, fix_existing, on_mutation=None):
    """Aplica un plan completo autorizado, con evidencia antes/después de cada acción."""
    if any(row["action"] == "blocked" for row in rows):
        raise ValueError("Hay rutas bloqueadas; revise el plan")
    changes = [row for row in rows if row["action"] != "keep"]
    if any(row["action"] == "create" for row in changes) and not create_missing:
        raise ValueError("Faltan directorios; indique --create-missing")
    if any(row["action"] == "correct" for row in changes) and not fix_existing:
        raise ValueError("Hay permisos existentes distintos; revise y autorice --fix-existing")
    with private_file(journal, True) as stream:
        write_event(stream, {"event": "header", "schema": "szt-permissions-v2", "release": RELEASE_VERSION, "policy": POLICY_VERSION})
        for index, row in enumerate(changes):
            write_event(stream, {"event": "intent", "id": index, "row": row})
            if on_mutation is not None:
                on_mutation()
            object_id = mutate(row)
            write_event(stream, {"event": "done", "id": index, "identity": object_id})
    return len(changes)


def rollback_rows(journal, entries):
    """Valida journal propio y devuelve acciones completas en orden inverso.

    Una intención sin cierre requiere revisión manual: no se adivina si cambió
    el objeto tras una caída entre el syscall y la escritura del evento.
    """
    with private_file(journal, False) as stream:
        events = [json.loads(line) for line in stream]
    if not events or events[0].get("schema") != "szt-permissions-v2" or events[0].get("release") != RELEASE_VERSION or events[0].get("policy") != POLICY_VERSION:
        raise ValueError("Journal de otra política/release")
    allowed = {row["path"]: row for row in entries}
    pending = {}
    completed = []
    for event in events[1:]:
        index = event["id"]
        if event["event"] == "intent":
            row = event["row"]
            expected = allowed.get(row["path"])
            if not expected or row["after"] != expected["after"] or row["kind"] != expected["kind"] or row["action"] not in ("create", "correct") or index in pending:
                raise ValueError("Acción del journal fuera de política")
            if row["action"] == "correct":
                before = row["before"]
                if (not isinstance(before, list) or len(before) != 3
                        or any(type(x) is not int or x < 0 for x in before)
                        or before[2] > 0o7777):
                    raise ValueError("Estado anterior inválido")
            pending[index] = row
        elif event["event"] == "done" and index in pending:
            completed.append({**pending.pop(index), "identity": event["identity"]})
        else:
            raise ValueError("Secuencia de journal inválida")
    if pending:
        raise ValueError("Journal contiene acción sin cierre; revisión manual requerida")
    return list(reversed(completed))


def undo(row):
    """Revierte objeto sin reemplazos; rmdir solo elimina directorios vacíos."""
    validate_path(row["path"])
    with parent_fd(row["path"]) as (fd, name):
        target = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
        try:
            info = os.fstat(target)
            if identity(info) != row["identity"] or attributes(info) != row["after"]:
                raise ValueError("Objeto cambió después de aplicar; no se revierte")
            no_acl(target)
            if row["action"] == "create":
                if not stat.S_ISDIR(info.st_mode):
                    raise ValueError("No es directorio creado")
                os.rmdir(name, dir_fd=fd)
            else:
                os.fchown(target, *row["before"][:2])
                os.fchmod(target, row["before"][2])
                if attributes(os.fstat(target)) != row["before"]:
                    raise ValueError("Rollback no verificado")
        finally:
            os.close(target)


def parser():
    """Define interfaz administrativa con auditoría como opción predeterminada."""
    result = argparse.ArgumentParser(description="Preparar árbol y permisos del bundle. Usuario: root en Ubuntu. Sin --apply solo audita/planifica; nunca ejecuta motores.")
    result.add_argument("--version", action="version", version=POLICY_VERSION)
    result.add_argument("--min-free-mib", type=int, default=16, help="Reserva mínima administrativa por filesystem en MiB; defecto 16, no dimensiona respaldos")
    result.add_argument("--min-free-inodes", type=int, default=64, help="Inodos libres mínimos administrativos por filesystem; defecto 64")
    result.add_argument("--plan", action="store_true", help="Mostrar plan sin cambios (igual que auditoría predeterminada)")
    result.add_argument("--apply", action="store_true", help="Aplicar operaciones explícitas; requiere --journal")
    result.add_argument("--create-missing", action="store_true", help="Autorizar creación de directorios faltantes")
    result.add_argument("--fix-existing", action="store_true", help="Autorizar corrección de modos/propietarios existentes")
    result.add_argument("--journal", help="Archivo nuevo /root/archivo.jsonl para aplicar; existente para rollback")
    result.add_argument("--rollback", action="store_true", help="Previsualizar reversión del journal; --apply requiere --rollback-journal nuevo")
    result.add_argument("--rollback-journal", help="Journal nuevo /root/reversion.jsonl para evidencia de rollback")
    result.add_argument("--output", help="Informe NUEVO directamente bajo /root; defecto stdout JSON")
    result.add_argument("--require-mountpoint", action="append", default=[], metavar="RUTA", help="Exigir montaje exacto existente dentro de /opt/backup_tools; repetible")
    return result


def main(argv=None):
    """Ejecuta operación administrativa. Códigos 0 conforme, 1 diferencias, 2 bloqueo, 3 parcial."""
    args = parser().parse_args(argv)
    started = False
    def mark_started():
        """Marca el límite tras el cual puede haber una modificación parcial."""
        nonlocal started
        started = True
    try:
        if os.name != "posix" or sys.platform != "linux" or not hasattr(os, "listxattr"):
            raise ValueError("Requiere Ubuntu/POSIX con soporte de comprobación ACL")
        if os.geteuid() != 0:
            raise ValueError("Ejecute como root; los motores de respaldo se ejecutan como zimbra")
        if args.plan and args.apply or (args.create_missing or args.fix_existing) and not args.apply:
            raise ValueError("Opciones de planificación/aplicación incompatibles")
        if args.apply and not args.journal or args.rollback and not args.journal:
            raise ValueError("Esta operación requiere --journal")
        if args.rollback and (args.create_missing or args.fix_existing) or args.rollback_journal and not (args.rollback and args.apply):
            raise ValueError("Opciones de rollback incompatibles")
        if args.rollback and args.apply and not args.rollback_journal:
            raise ValueError("Rollback mutante requiere --rollback-journal nuevo")
        for value in args.require_mountpoint:
            validate_path(value)
            info = inspect(value)
            if info is None or not stat.S_ISDIR(info.st_mode) or not os.path.ismount(value):
                raise ValueError("Punto de montaje requerido ausente")
        if args.output:
            # Validar salida antes de mutar; crear solo al terminar.
            with parent_fd(args.output) as (fd, name):
                if PurePosixPath(args.output).parent != PurePosixPath("/root") or os.fstat(fd).st_mode & 0o077:
                    raise ValueError("--output debe estar directamente bajo /root privado")
                try:
                    os.stat(name, dir_fd=fd, follow_symlinks=False)
                except FileNotFoundError:
                    pass
                else:
                    raise ValueError("--output ya existe")
        # Código/padres deben estar instalados por root y verificados; no se crean.
        entries = policy()
        if args.rollback:
            rows = rollback_rows(args.journal, entries)
            if args.apply:
                with admin_lock():
                    rows = rollback_rows(args.journal, entries)
                    with private_file(args.rollback_journal, True) as stream:
                        write_event(stream, {"event": "rollback-header", "source": args.journal})
                        for row in rows:
                            write_event(stream, {"event": "undo-intent", "row": row})
                            started = True
                            undo(row)
                            write_event(stream, {"event": "undo-done", "path": row["path"]})
            report = {"kind": "rollback", "applied": args.apply, "actions": rows, "requires_identity_check_on_apply": True}
            code = 0
        else:
            rows = plan(entries)
            if args.apply:
                with admin_lock():
                    rows = plan(entries)
                    capacity(rows, args.min_free_mib, args.min_free_inodes)
                    # Exclusividad y prechecks de permisos preceden la primera mutación.
                    apply_plan(rows, args.journal, args.create_missing, args.fix_existing, mark_started)
                    rows = plan(entries)
                    if any(row["action"] != "keep" for row in rows):
                        raise ValueError("Verificación final incompleta")
            report = {"kind": "permissions", "release": RELEASE_VERSION, "policy": POLICY_VERSION, "applied": args.apply, "rows": rows}
            code = 2 if any(row["action"] == "blocked" for row in rows) else 1 if any(row["action"] != "keep" for row in rows) else 0
        data = json.dumps(report, indent=2, sort_keys=True)
        if args.output:
            with private_file(args.output, True) as stream:
                stream.write(data + "\n")
        else:
            print(data)
        return code
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"BLOQUEADO: {error}. Conserve los journals; no ejecute motores ante estado parcial.", file=sys.stderr)
        return 3 if started else 2


if __name__ == "__main__":
    raise SystemExit(main())
