#!/usr/bin/env python3
# Programa: restaurar_configuracion_cuentas_zimbra10.py
# Versión: 1.0.13; candidato independiente (base bundle 1.0.0-rc3)
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA
# País: Ecuador
# SPDX-License-Identifier: MPL-2.0
"""Restauración lógica, controlada y reanudable de BackupCuentasZimbra V3.

Compatibilidad objetivo: Python 3.8+; origen OSE 8.8.x V3 -> destino Zimbra FOSS 10.x.
El programa no restaura contenido de buzones ni reemplaza objetos existentes.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import os
import re
import secrets
import signal
import stat
import string
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


SCRIPT_VERSION = "1.0.13"
MINIMUM_PYTHON = (3, 8)
ZIMBRA_BIN = Path("/opt/zimbra/bin")
ZMPROV = ZIMBRA_BIN / "zmprov"
ZMCONTROL = ZIMBRA_BIN / "zmcontrol"
ZMHOSTNAME = ZIMBRA_BIN / "zmhostname"
RUNUSER = Path("/usr/sbin/runuser")
DEFAULT_WORK_ROOT = Path("/var/lib/zimbra-restore-v3")
ATTR_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]*):(?: ?)(.*)$")
ENCODED_ATTR_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]*)::(?: ?)([A-Za-z0-9+/=]*)$")
PEM_BEGIN_RE = re.compile(r"^-----BEGIN ([A-Z][A-Z0-9 ]{0,63})-----$")
PEM_BODY_RE = re.compile(r"^[A-Za-z0-9+/=]{1,4096}$")
PEM_HEADER_RE = re.compile(r"^(?:Proc-Type|DEK-Info): [\x20-\x7e]{1,4096}$")
PEM_OMITTED = "<PEM omitido>"
ENCODED_OMITTED = "<base64 omitido>"
OPAQUE_OMITTED = "<valor excluido omitido>"
MAX_PEM_BYTES = 1024 * 1024
# Lista cerrada: no aceptar continuaciones arbitrarias de atributos sensibles.
MULTILINE_ATTRS = frozenset({
    "zimbraPrefMailSignature", "zimbraPrefMailSignatureHTML", "zimbraMailSieveScript",
})
MAX_MULTILINE_BYTES = 1024 * 1024  # Máximo por valor multilínea, en bytes UTF-8.
LDAP_BOUNDARIES = frozenset({
    "objectClass", "uid", "cn", "sn", "givenName", "displayName", "description",
    "mail", "userPassword", "dc", "ou", "o", "l", "st", "c", "telephoneNumber",
    "createTimestamp", "modifyTimestamp", "entryUUID", "entryCSN", "structuralObjectClass",
})
OBJECT_ID_RE = re.compile(r"^[0-9]{8}$")
ADDRESS_RE = re.compile(r"^[^\s@/:\\]+@[^\s@/:\\]+$")
NAME_RE = re.compile(r"^[^\s/:\\][^/:\\]{0,510}$")
HASH_RE = re.compile(r"^\{(SSHA|SHA|SSHA256|SHA256)\}[A-Za-z0-9+/=._-]{8,2048}$")


class RestoreError(RuntimeError):
    """Error operacional que debe presentarse sin datos sensibles."""


class ParseError(RestoreError):
    """El export humano no cumple el subconjunto canónico soportado."""


DEFAULT_LOG_ROOT = Path("/opt/backup_tools/logs/restore")
MAX_EVENT_LOG_BYTES = 16 * 1024 * 1024  # Límite por ejecución, no purga archivos anteriores.
EVENT_LOG = None
EVENT_FIELDS = frozenset({"phase", "status", "object_id", "current", "total", "operation",
                          "returncode", "duration_ms", "error_type", "line", "kind", "count", "reason_code", "zimbra_code"})
LOG_OPERATIONS = frozenset({"gd", "gc", "ga", "gdl", "gcr", "gacf", "gcos", "gs", "ms",
                            "ma", "ca", "mc", "cc", "cd", "md", "mcf", "sac", "aaa", "csig",
                            "msig", "cid", "mid", "adlm", "cad", "cdl", "mdl", "aal", "ccr", "mcr"})


class EventLog(logging.Handler):
    """Log JSONL privado; recibe solo metadatos permitidos y falla ante pérdida de escritura."""

    def __init__(self, directory: Path) -> None:
        """Valida raíz absoluta segura y crea un archivo exclusivo 0600; no modifica existentes."""
        super().__init__()
        self.stream = None
        self.size = 0
        self.started = time.monotonic()
        if not directory.is_absolute() or directory == Path(directory.anchor) or ".." in directory.parts:
            raise RestoreError("--log-dir debe ser una ruta absoluta específica y sin '..'.")
        try:
            for parent in reversed((directory, *directory.parents)):
                if parent.is_symlink():
                    raise RestoreError("La ruta de logs no admite enlaces simbólicos.")
                if parent.exists():
                    info = parent.stat()
                    if not stat.S_ISDIR(info.st_mode):
                        raise RestoreError("La ruta de logs contiene un elemento que no es directorio.")
                    if os.name == "posix":
                        if info.st_uid not in {0, os.geteuid()}:
                            raise RestoreError("La ruta de logs tiene un propietario no permitido.")
                        if info.st_mode & 0o022 and not (info.st_uid == 0 and info.st_mode & stat.S_ISVTX):
                            raise RestoreError("La ruta de logs tiene ancestros modificables por terceros.")
                else:
                    parent.mkdir(mode=0o700)
            info = directory.stat()
            if os.name == "posix" and (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077):
                raise RestoreError("El directorio de logs debe pertenecer al operador y tener permisos 0700.")
            self.run_id = secrets.token_hex(12)
            self.path = directory / ("restore-cuentas-" + utc_now().replace(":", "") + "-" + self.run_id + ".jsonl")
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(str(self.path), flags, 0o600)
            try:
                self.stream = os.fdopen(fd, "w", encoding="utf-8", newline="\n")
            except BaseException:
                os.close(fd)
                raise
        except OSError as exc:
            raise RestoreError("No se pudo crear el log privado; revise ruta, permisos y espacio.") from exc
        self.logger = logging.Logger("restore-events-" + self.run_id, level=logging.INFO)
        self.logger.addHandler(self)

    def emit(self, record: logging.LogRecord) -> None:
        """Escribe y vacía un evento ya serializado; rechaza el límite y fallos de E/S."""
        data = record.getMessage() + "\n"
        size = len(data.encode("utf-8"))
        if self.size + size > MAX_EVENT_LOG_BYTES:
            raise RestoreError("El log alcanzó su límite; ejecución detenida, preserve log y journal.")
        try:
            self.stream.write(data)
            self.stream.flush()
            self.size += size
        except (OSError, ValueError) as exc:
            raise RestoreError("No se pudo escribir el log; ejecución detenida, preserve el journal.") from exc

    def event(self, event: str, **fields: Any) -> None:
        """Serializa metadatos controlados; rechaza claves desconocidas y no recibe excepciones completas."""
        if fields.keys() - EVENT_FIELDS:
            raise RestoreError("Campo de evento no permitido.")
        row = {"time_utc": utc_now(), "run_id": self.run_id, "version": SCRIPT_VERSION,
               "pid": os.getpid(), "event": event,
               "elapsed_ms": int((time.monotonic() - self.started) * 1000), **fields}
        self.logger.info(json.dumps(row, ensure_ascii=False, separators=(",", ":")))

    def close(self) -> None:
        """Sincroniza y cierra el archivo; no borra evidencias ni cambia permisos."""
        if self.stream is not None:
            stream, self.stream = self.stream, None
            try:
                stream.flush()
                os.fsync(stream.fileno())
            except OSError as exc:
                raise RestoreError("No se pudo sincronizar el log de eventos.") from exc
            finally:
                stream.close()
        super().close()


def emit_event(event: str, **fields: Any) -> None:
    """Registra metadatos si main abrió el log; llamadas puras de pruebas no crean archivos."""
    if EVENT_LOG is not None:
        EVENT_LOG.event(event, **fields)


def event_error(exc: BaseException) -> dict[str, Any]:
    """Devuelve tipo y línea de parseo; nunca incluye texto arbitrario de la excepción."""
    fields = {"error_type": type(exc).__name__}
    if isinstance(exc, ParseError):
        match = re.search(r"\.attrs:(\d+) ", str(exc))
        if match:
            fields["line"] = int(match.group(1))
    return fields


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def ensure_root() -> None:
    if os.geteuid() != 0:
        raise RestoreError("Las fases plan y restore deben ejecutarse como root; zmprov se invocará como zimbra.")


def ensure_absolute_existing_dir(value: str, label: str) -> Path:
    path = Path(value)
    if not path.is_absolute() or not path.is_dir():
        raise RestoreError(f"{label} debe ser un directorio absoluto existente.")
    if path.is_symlink():
        raise RestoreError(f"{label} no puede ser un enlace simbólico.")
    return path.resolve(strict=True)


def ensure_private_directory(path: Path) -> None:
    if path.is_symlink():
        raise RestoreError(f"El directorio privado no puede ser un enlace simbólico: {path}.")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & 0o077:
        raise RestoreError(f"El workspace {path} debe tener permisos 0700.")


def write_json_atomic(path: Path, data: dict[str, Any]) -> None:
    ensure_private_directory(path.parent)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".part", dir=path.parent)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_json(path: Path) -> dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise RestoreError(f"No se pudo leer JSON: {path.name}.") from exc
    if not isinstance(data, dict):
        raise RestoreError(f"El JSON {path.name} no contiene un objeto.")
    return data


def validate_object_id(value: str, label: str) -> None:
    if not OBJECT_ID_RE.fullmatch(value):
        raise RestoreError(f"Índice inválido: {label} contiene un ID inesperado.")


def validate_address(value: str, label: str) -> None:
    if len(value) > 512 or not ADDRESS_RE.fullmatch(value) or value.startswith("-"):
        raise RestoreError(f"Índice inválido: {label} contiene una dirección inesperada.")


def validate_name(value: str, label: str) -> None:
    if len(value) > 512 or not NAME_RE.fullmatch(value) or value.startswith("-"):
        raise RestoreError(f"Índice inválido: {label} contiene un nombre inesperado.")


def load_index(path: Path, header_name: str, address: bool = False) -> dict[str, str]:
    if not path.is_file() or path.is_symlink():
        raise RestoreError(f"Falta un índice obligatorio o es inseguro: {path.name}.")
    result: dict[str, str] = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        header = handle.readline().rstrip("\r\n")
        if header != f"id\t{header_name}":
            raise RestoreError(f"Cabecera inesperada en {path.name}.")
        for number, line in enumerate(handle, start=2):
            value = line.rstrip("\r\n")
            fields = value.split("\t")
            if len(fields) != 2:
                raise RestoreError(f"Fila inválida en {path.name}:{number}.")
            object_id, object_name = fields
            validate_object_id(object_id, path.name)
            if address:
                validate_address(object_name, path.name)
            else:
                validate_name(object_name, path.name)
            if object_id in result or object_name in result.values():
                raise RestoreError(f"Índice duplicado en {path.name}.")
            result[object_id] = object_name
    return result


def parse_attrs(path: Path, scope: str | None = None) -> list[tuple[str | None, list[tuple[str, str]]]]:
    """Lee atributos, firmas/filtros acotados y omite cuerpos PEM/base64.

    Entrada: archivo ``.attrs`` de zmprov, por ejemplo un certificado PEM o
    ``atributo:: base64`` multilínea. ``scope='global'`` consume sin guardar
    continuaciones de atributos excluidos. Salida: bloques con marcas no
    restaurables; una línea inesperada en un atributo permitido detiene la
    lectura sin mostrar datos.
    """
    if not path.is_file() or path.is_symlink():
        raise ParseError(f"Falta o es inseguro el archivo de atributos: {path.name}.")
    blocks: list[tuple[str | None, list[tuple[str, str]]]] = []
    current_name: str | None = None
    current: list[tuple[str, str]] = []
    saw_marker = False
    pem_label: str | None = None
    pem_attribute: str | None = None
    pem_size = 0
    encoded_attribute: str | None = None
    encoded_size = 0
    ignored_attribute: str | None = None
    ignored_size = 0
    multiline_size = 0
    with path.open("r", encoding="utf-8", errors="strict") as handle:
        for line_number, raw_line in enumerate(handle, start=1):
            line = raw_line.rstrip("\r\n")
            if "\x00" in line:
                raise ParseError(f"{path.name}:{line_number} contiene NUL; se requiere revisión manual.")
            if current and current[-1][0] in MULTILINE_ATTRS and current[-1][1] not in {
                PEM_OMITTED, ENCODED_OMITTED, OPAQUE_OMITTED
            } and pem_label is None and encoded_attribute is None:
                boundary = ATTR_RE.fullmatch(line)
                is_attribute = boundary is not None and (
                    boundary.group(1).startswith("zimbra") or boundary.group(1) in LDAP_BOUNDARIES
                )
                if not line.startswith("# name ") and not is_attribute:
                    multiline_size += len(("\n" + line).encode("utf-8"))
                    if multiline_size > MAX_MULTILINE_BYTES:
                        raise ParseError(f"{path.name}:{line_number} contiene un atributo multilínea demasiado grande; se requiere revisión manual.")
                    name, previous = current[-1]
                    current[-1] = (name, previous + "\n" + line)
                    continue
            if ignored_attribute is not None:
                if line.startswith("# name ") or ATTR_RE.fullmatch(line):
                    ignored_attribute = None
                    ignored_size = 0
                else:
                    ignored_size += len(raw_line.encode("utf-8"))
                    if ignored_size > MAX_PEM_BYTES:
                        raise ParseError(f"{path.name}:{line_number} contiene un valor excluido demasiado grande; se requiere revisión manual.")
                    continue
            if encoded_attribute is not None:
                if not line or line.startswith("# name ") or ATTR_RE.fullmatch(line):
                    current.append((encoded_attribute, ENCODED_OMITTED))
                    encoded_attribute = None
                    encoded_size = 0
                    if not line:
                        continue
                else:
                    # zmprov puede plegar base64 con o sin espacio inicial.
                    continuation = line[1:] if line.startswith(" ") else line
                    encoded_size += len(raw_line.encode("utf-8"))
                    if encoded_size > MAX_PEM_BYTES or not PEM_BODY_RE.fullmatch(continuation):
                        raise ParseError(f"{path.name}:{line_number} contiene una continuación base64 inválida; se requiere revisión manual.")
                    continue
            if pem_label is not None:
                if line == f"-----END {pem_label}-----":
                    assert pem_attribute is not None
                    current.append((pem_attribute, PEM_OMITTED))
                    pem_label = None
                    pem_attribute = None
                    pem_size = 0
                    continue
                pem_size += len(raw_line.encode("utf-8"))
                if pem_size > MAX_PEM_BYTES or not (
                    PEM_BODY_RE.fullmatch(line)
                    or PEM_HEADER_RE.fullmatch(line)
                    or line == ""
                ):
                    raise ParseError(f"{path.name}:{line_number} contiene un bloque PEM inválido; se requiere revisión manual.")
                continue
            if not line:
                continue
            if line.startswith("# name "):
                if saw_marker or current:
                    blocks.append((current_name, current))
                current_name = line[7:]
                validate_name(current_name, path.name)
                current = []
                saw_marker = True
                continue
            if line.startswith("#"):
                continue
            encoded = ENCODED_ATTR_RE.fullmatch(line)
            if encoded:
                encoded_attribute = encoded.group(1)
                encoded_size = len(raw_line.encode("utf-8"))
                if encoded_size > MAX_PEM_BYTES:
                    raise ParseError(f"{path.name}:{line_number} contiene un valor base64 demasiado grande; se requiere revisión manual.")
                continue
            if re.match(r"^[A-Za-z][A-Za-z0-9]*::", line):
                raise ParseError(f"{path.name}:{line_number} contiene un inicio base64 inválido; se requiere revisión manual.")
            match = ATTR_RE.fullmatch(line)
            if not match:
                raise ParseError(
                    f"{path.name}:{line_number} no usa el formato atributo: valor; se requiere revisión manual."
                )
            name, value = match.groups()
            begin = PEM_BEGIN_RE.fullmatch(value)
            if begin:
                pem_label = begin.group(1)
                pem_attribute = name
                pem_size = len(raw_line.encode("utf-8"))
                continue
            if value.startswith("-----BEGIN "):
                raise ParseError(f"{path.name}:{line_number} contiene un inicio PEM inválido; se requiere revisión manual.")
            if scope is not None and not allowed_attribute(scope, name):
                current.append((name, OPAQUE_OMITTED))
                ignored_attribute = name
                ignored_size = len(raw_line.encode("utf-8"))
                continue
            if name in MULTILINE_ATTRS:
                multiline_size = len(value.encode("utf-8"))
                if multiline_size > MAX_MULTILINE_BYTES:
                    raise ParseError(f"{path.name}:{line_number} contiene un atributo multilínea demasiado grande; se requiere revisión manual.")
            current.append((name, value))
    if pem_label is not None:
        raise ParseError(f"{path.name} termina con un bloque PEM incompleto; se requiere revisión manual.")
    if encoded_attribute is not None:
        current.append((encoded_attribute, ENCODED_OMITTED))
    if saw_marker or current:
        blocks.append((current_name, current))
    return blocks


def attrs_for_single_object(path: Path, scope: str | None = None) -> list[tuple[str, str]]:
    blocks = parse_attrs(path, scope=scope)
    if len(blocks) != 1:
        raise ParseError(f"{path.name} contiene múltiples bloques donde se esperaba uno.")
    return blocks[0][1]


def attr_value(attrs: Iterable[tuple[str, str]], wanted: str) -> str | None:
    for name, value in attrs:
        if name == wanted:
            return value
    return None


@dataclass(frozen=True)
class BackupSet:
    root: Path
    manifest: dict[str, Any]
    accounts: dict[str, str]
    domains: dict[str, str]
    servers: dict[str, str]
    distribution_lists: dict[str, str]
    calendar_resources: dict[str, str]
    manifest_hash: str

    @property
    def backup_id(self) -> str:
        return str(self.manifest["backup_id"])

    @property
    def has_password_hashes(self) -> bool:
        return bool(self.manifest["scope"].get("password_hashes", False))

    @property
    def plaintext_password_hashes(self) -> bool:
        protection = self.manifest.get("protection", {})
        return bool(protection.get("password_hashes_stored_plaintext", False))


def no_symlinks_below(root: Path) -> None:
    for candidate in root.rglob("*"):
        if candidate.is_symlink():
            raise RestoreError("El árbol de backup contiene un enlace simbólico; se rechaza por seguridad.")


def verify_internal_checksums(root: Path) -> None:
    checksum = root / "SHA256SUMS"
    if not checksum.is_file() or checksum.is_symlink():
        raise RestoreError("Falta SHA256SUMS o no es un archivo regular.")
    with checksum.open("r", encoding="utf-8") as handle:
        entries = [line.rstrip("\n") for line in handle if line.strip()]
    if not entries:
        raise RestoreError("SHA256SUMS está vacío.")
    seen: set[str] = set()
    for entry in entries:
        match = re.fullmatch(r"([a-fA-F0-9]{64})  (.+)", entry)
        if not match:
            raise RestoreError("SHA256SUMS contiene una entrada no canónica.")
        expected, relative = match.groups()
        relative_path = Path(relative)
        if relative_path.is_absolute() or ".." in relative_path.parts or "\\" in relative:
            raise RestoreError("SHA256SUMS contiene una ruta insegura.")
        if relative in seen:
            raise RestoreError("SHA256SUMS contiene rutas duplicadas.")
        seen.add(relative)
        target = root / relative_path
        if not target.is_file() or target.is_symlink():
            raise RestoreError("SHA256SUMS referencia un archivo ausente o inseguro.")
        if sha256_file(target).lower() != expected.lower():
            raise RestoreError("Falló la verificación SHA-256 interna del backup.")


def validate_run_status(root: Path) -> None:
    path = root / "RUN_STATUS.tsv"
    if not path.is_file() or path.is_symlink():
        raise RestoreError("Falta RUN_STATUS.tsv.")
    fields = path.read_text(encoding="utf-8").strip().split("\t")
    if len(fields) != 2 or fields[0] != "complete":
        raise RestoreError("El backup no declara estado complete; un staging o parcial no se puede restaurar.")


def validate_backup(backup_dir: str) -> BackupSet:
    root = ensure_absolute_existing_dir(backup_dir, "--backup-dir")
    no_symlinks_below(root)
    manifest_path = root / "MANIFEST.json"
    manifest = read_json(manifest_path)
    required = {"schema_version", "backup_id", "backup_type", "status", "scope", "counts", "integrity"}
    if not required.issubset(manifest):
        raise RestoreError("MANIFEST.json no cumple el esquema V3 mínimo.")
    if manifest["backup_type"] != "zimbra-ose-logical-configuration":
        raise RestoreError("El manifest no corresponde a un backup lógico de configuración Zimbra.")
    if manifest["status"] != "complete":
        raise RestoreError("El manifest no declara un backup completo.")
    if not isinstance(manifest["scope"], dict) or manifest["scope"].get("mailbox_content") is not False:
        raise RestoreError("El alcance del manifest no es el esperado para V3.")
    backup_id = manifest["backup_id"]
    if not isinstance(backup_id, str) or not re.fullmatch(r"BackupConfig-zimbra[0-9]+-v3-[A-Za-z0-9._-]+", backup_id):
        raise RestoreError("backup_id inesperado en MANIFEST.json.")
    validate_run_status(root)
    verify_internal_checksums(root)

    inventory = root / "inventory"
    accounts = load_index(inventory / "accounts-index.tsv", "account", address=True)
    domains = load_index(inventory / "domains-index.tsv", "domain")
    servers = load_index(inventory / "servers-index.tsv", "server")
    distribution_lists = load_index(inventory / "distribution-lists-index.tsv", "distribution_list", address=True)
    resources_path = inventory / "calendar-resources-index.tsv"
    calendar_resources = load_index(resources_path, "calendar_resource", address=True) if resources_path.exists() else {}
    counts = manifest["counts"]
    expected_counts = {
        "accounts": len(accounts),
        "domains": len(domains),
        "servers": len(servers),
        "distribution_lists": len(distribution_lists),
        "calendar_resources": len(calendar_resources),
    }
    for key, actual in expected_counts.items():
        if counts.get(key) != actual:
            raise RestoreError(f"El conteo {key} del manifest no coincide con su índice.")
    for object_id in accounts:
        account_dir = root / "zimbra" / "accounts" / object_id
        required_files = ["account.attrs", "identities.attrs", "signatures.attrs", "data-sources.attrs", "memberships.txt"]
        if not all((account_dir / item).is_file() for item in required_files):
            raise RestoreError("Una cuenta del índice no tiene todos sus componentes obligatorios.")
        marker = root / "status" / "accounts" / f"{object_id}.ok"
        if not marker.is_file():
            raise RestoreError("Una cuenta del índice no tiene marcador de captura correcta.")
        if manifest["scope"].get("password_hashes") and not (
            root / "zimbra" / "sensitive" / "password-hashes" / f"{object_id}.attrs"
        ).is_file():
            raise RestoreError("El manifest declara hashes, pero falta un hash de cuenta.")
    return BackupSet(
        root=root,
        manifest=manifest,
        accounts=accounts,
        domains=domains,
        servers=servers,
        distribution_lists=distribution_lists,
        calendar_resources=calendar_resources,
        manifest_hash=sha256_file(manifest_path),
    )


def print_inspection(backup: BackupSet) -> None:
    print("INSPECCIÓN CORRECTA")
    print(f"Backup ID: {backup.backup_id}")
    print(f"Origen: {backup.manifest.get('zimbra_version', 'no declarado')}")
    print("Alcance: configuración lógica; mensajes, blobs e índices no incluidos.")
    print(
        "Conteos: "
        f"dominios={len(backup.domains)}, COS=verificar en attrs, cuentas={len(backup.accounts)}, "
        f"listas={len(backup.distribution_lists)}, recursos={len(backup.calendar_resources)}"
    )
    print(f"Hashes de contraseña presentes: {'sí' if backup.has_password_hashes else 'no'}")
    if backup.has_password_hashes:
        protection = "texto claro" if backup.plaintext_password_hashes else "contenedor cifrado en origen"
        print(f"Protección declarada para hashes: {protection}.")
    warnings = backup.root / "logs" / "optional_warnings.tsv"
    if warnings.is_file() and warnings.stat().st_size:
        print("Advertencia: existen componentes opcionales no capturados; revise logs/optional_warnings.tsv.")


KNOWN_ZIMBRA_CODES = frozenset({
    "account.NO_SUCH_ACCOUNT", "account.NO_SUCH_DOMAIN", "account.NO_SUCH_COS",
    "account.NO_SUCH_DISTRIBUTION_LIST", "account.NO_SUCH_CALENDAR_RESOURCE",
    "account.ACCOUNT_EXISTS", "account.DOMAIN_EXISTS", "account.COS_EXISTS",
    "account.INVALID_ATTR_NAME", "account.INVALID_ATTR_VALUE", "account.INVALID_NAME",
    "account.INVALID_PASSWORD", "account.PASSWORD_TOO_SHORT", "account.PASSWORD_INVALID",
    "account.PASSWORD_TOO_LONG", "account.PASSWORD_CHANGE_TOO_SOON", "account.PASSWORD_LOCKED",
    "account.CONSTRAINT_VIOLATION", "account.AUTH_FAILED", "account.PERMISSION_DENIED",
    "account.TOO_MANY_ACCOUNTS", "account.LDAP_ERROR", "account.INVALID_COS_ID",
    "service.FAILURE", "service.INVALID_REQUEST", "service.PARSE_ERROR", "service.PERM_DENIED",
    "service.AUTH_REQUIRED", "service.AUTH_EXPIRED", "service.UNAVAILABLE", "service.UNKNOWN_DOCUMENT",
    "zclient.IO_ERROR", "zclient.CLIENT_ERROR", "ldap.INVALID_CREDENTIALS", "ldap.LDAP_ERROR", "relay.TIMEOUT", "relay.PAYLOAD_INVALID", "relay.START_FAILED",
})


class ZimbraCommandError(RestoreError):
    """Fallo de comando con código seguro, sin almacenar respuesta ni argumentos sensibles."""
    def __init__(self, code: str):
        self.code = code
        super().__init__("Zimbra rechazó la operación: " + code)


def response_issue(result: subprocess.CompletedProcess[str]) -> str | None:
    """Detecta error interno en ambos streams o retorno; publica solo códigos catalogados."""
    text = (result.stdout or "") + "\n" + (result.stderr or "")
    match = re.search(r"(?im)^(?:\s*prov>\s*)?\s*ERROR:\s*([a-z][a-z0-9]*\.[A-Z][A-Z0-9_]*)?", text)
    if match:
        code = match.group(1)
        return code if code in KNOWN_ZIMBRA_CODES else "ZIMBRA_ERROR_NO_CATALOGADO"
    if re.search(r"(?im)^(?:\s*prov>\s*)?\s*(?:usage:|Unknown command|zmprov \[args\])", text):
        return "ZIMBRA_SINTAXIS_O_MODO"
    return "ZIMBRA_RETORNO_NO_CERO" if result.returncode != 0 else None


def require_zimbra_success(result: subprocess.CompletedProcess[str]) -> None:
    """Detiene ante falso éxito; no guarda stdout/stderr ni secretos en la excepción."""
    code = response_issue(result)
    if code:
        emit_event("zimbra_error", zimbra_code=code, returncode=result.returncode)
        raise ZimbraCommandError(code)


def verify_created_account(account: str) -> None:
    """Comprueba por lectura ID y estado locked antes de COS/atributos; no modifica la cuenta."""
    output = zmprov_ok(["ga", account, "zimbraAccountStatus", "zimbraId"])
    statuses = re.findall(r"(?m)^zimbraAccountStatus: ([^\r\n]+)$", output)
    identifiers = re.findall(r"(?m)^zimbraId: ([^\r\n]+)$", output)
    if statuses != ["locked"] or len(identifiers) != 1 or not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", identifiers[0]):
        raise ZimbraCommandError("CREACION_NO_VERIFICADA_BLOQUEADA")


BATCH_PYTHON = Path("/usr/bin/python3")
# Código fijo: el dato leído jamás se evalúa como Python o shell.
BATCH_RELAY = """import subprocess, sys
try:
    payload = sys.stdin.buffer.read(16385)
    if not payload or len(payload) > 16384:
        sys.stderr.write("ERROR: relay.PAYLOAD_INVALID\\n")
        sys.exit(64)
    result = subprocess.run(["/opt/zimbra/bin/zmprov", "-l", "-f", "/dev/stdin"],
                            input=payload, timeout=110, check=False)
    sys.exit(result.returncode)
except subprocess.TimeoutExpired:
    sys.stderr.write("ERROR: relay.TIMEOUT\\n")
    sys.exit(124)
except OSError:
    sys.stderr.write("ERROR: relay.START_FAILED\\n")
    sys.exit(70)
"""


def run_as_zimbra(arguments: list[str], *, input_text: str | None = None, timeout: int = 120) -> subprocess.CompletedProcess[str]:
    command = [str(RUNUSER), "-u", "zimbra", "--", str(ZMPROV), "-l", *arguments]
    operation = arguments[0] if arguments and arguments[0] in LOG_OPERATIONS else "entrada_controlada"
    if input_text is not None:
        if arguments:
            raise RestoreError("La entrada batch no admite argumentos de comandos simultáneos.")
        command = [str(RUNUSER), "-u", "zimbra", "--", str(BATCH_PYTHON), "-I", "-c", BATCH_RELAY]
        batch_operation = input_text.split(" ", 1)[0]
        if batch_operation not in {"ca", "ma", "gc"}:
            raise RestoreError("Operación batch no permitida.")
        operation = batch_operation
        input_text = input_text.rstrip("\n") + "\nexit\n"
    started = time.monotonic()
    emit_event("consulta_inicio", operation=operation)
    try:
        result = subprocess.run(
            command, input=input_text, stdin=subprocess.DEVNULL if input_text is None else None,
            capture_output=True, text=True,
            timeout=timeout, check=False, encoding="utf-8", errors="replace",
        )
    except subprocess.TimeoutExpired as exc:
        emit_event("consulta_timeout", operation=operation,
                   duration_ms=int((time.monotonic() - started) * 1000))
        raise RestoreError("Timeout al consultar o modificar Zimbra.") from exc
    except OSError as exc:
        emit_event("consulta_error", operation=operation, **event_error(exc))
        raise RestoreError("No se pudo iniciar la consulta Zimbra.") from exc
    emit_event("consulta_fin", operation=operation, returncode=result.returncode,
               duration_ms=int((time.monotonic() - started) * 1000))
    return result


def zmprov_ok(arguments: list[str], *, input_text: str | None = None) -> str:
    result = run_as_zimbra(arguments, input_text=input_text)
    require_zimbra_success(result)
    return result.stdout


def zimbra_object_exists(command: list[str]) -> bool:
    result = run_as_zimbra(command)
    code = response_issue(result)
    if code is None:
        return True
    missing = {"ga": "account.NO_SUCH_ACCOUNT", "gd": "account.NO_SUCH_DOMAIN",
               "gc": "account.NO_SUCH_COS", "gdl": "account.NO_SUCH_DISTRIBUTION_LIST",
               "gcr": "account.NO_SUCH_CALENDAR_RESOURCE"}
    if code == missing.get(command[0]):
        return False
    require_zimbra_success(result)
    return False


def preflight_destination() -> tuple[str, str]:
    ensure_root()
    for binary in (ZMPROV, ZMCONTROL, ZMHOSTNAME, RUNUSER, BATCH_PYTHON):
        if not binary.is_file() or not os.access(binary, os.X_OK):
            raise RestoreError(f"Falta una dependencia Zimbra o del sistema: {binary}.")
    emit_event("fase_inicio", phase="preflight_version")
    version_process = subprocess.run(
        [str(RUNUSER), "-u", "zimbra", "--", str(ZMCONTROL), "-v"],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
        encoding="utf-8",
        errors="replace",
    )
    emit_event("fase_fin", phase="preflight_version", returncode=version_process.returncode)
    version = (version_process.stdout + version_process.stderr).strip()
    lowered = version.lower()
    if version_process.returncode != 0 or not re.search(r"\b10\.[0-9]+", version):
        raise RestoreError("El destino no declara Zimbra 10.x mediante zmcontrol -v.")
    if "network edition" in lowered:
        raise RestoreError("El destino declara Network Edition; este restaurador es exclusivo para FOSS/OSE.")
    if "foss" not in lowered and "open source" not in lowered:
        raise RestoreError("No se pudo confirmar la edición FOSS/OSE del destino desde zmcontrol -v.")
    emit_event("fase_inicio", phase="preflight_hostname")
    hostname_process = subprocess.run(
        [str(RUNUSER), "-u", "zimbra", "--", str(ZMHOSTNAME)],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
        encoding="utf-8",
        errors="replace",
    )
    emit_event("fase_fin", phase="preflight_hostname", returncode=hostname_process.returncode)
    destination_host = hostname_process.stdout.strip()
    validate_name(destination_host, "zmhostname")
    zmprov_ok(["gacf"])
    return version, destination_host


def load_mailhost_map(path_value: str | None, backup: BackupSet, destination_host: str) -> dict[str, str]:
    if path_value is None:
        if len(backup.servers) != 1:
            raise RestoreError("El backup tiene varios servidores; debe indicar --mailhost-map.")
        return {next(iter(backup.servers.values())): destination_host}
    path = Path(path_value)
    if not path.is_absolute() or not path.is_file() or path.is_symlink():
        raise RestoreError("--mailhost-map debe ser un archivo absoluto regular.")
    mapping: dict[str, str] = {}
    with path.open("r", encoding="utf-8") as handle:
        for number, raw in enumerate(handle, start=1):
            line = raw.rstrip("\r\n")
            if not line or line.startswith("#"):
                continue
            fields = line.split("\t")
            if len(fields) != 2:
                raise RestoreError(f"--mailhost-map tiene una fila inválida: {number}.")
            source, target = fields
            validate_name(source, "--mailhost-map")
            validate_name(target, "--mailhost-map")
            if source in mapping:
                raise RestoreError("--mailhost-map contiene un origen duplicado.")
            mapping[source] = target
    missing = set(backup.servers.values()) - set(mapping)
    if missing:
        raise RestoreError("--mailhost-map no cubre todos los servidores origen del backup.")
    return mapping


HARD_DENY = {
    "objectClass", "entryUUID", "creatorsName", "modifiersName", "createTimestamp", "modifyTimestamp",
    "zimbraId", "zimbraAccountId", "zimbraMailAlias", "zimbraDomainAlias", "zimbraMailHost",
    "zimbraMailTransport", "zimbraHomeServer", "zimbraIsAdminAccount", "zimbraIsDelegatedAdminAccount",
    "userPassword", "zimbraPasswordHistory", "zimbraPasswordModifiedTime", "zimbraAuthTokenLifetime",
}


def allowed_attribute(scope: str, name: str) -> bool:
    if (
        name in HARD_DENY
        or name.startswith("zimbraAuth")
        or name.startswith("zimbraDataSource")
        or "password" in name.lower()
        or "credential" in name.lower()
        or "token" in name.lower()
    ):
        return False
    prefixes: dict[str, tuple[str, ...]] = {
        "global": ("zimbraMta", "zimbraSmtp", "zimbraLmtp", "zimbraSpam", "zimbraAmavis", "zimbraClam", "zimbraVirus"),
        "cos": ("zimbraMail", "zimbraPref", "zimbraFeature", "zimbraQuota", "zimbraCOS"),
        "domain": ("zimbraDomain", "zimbraMail", "zimbraAuth", "zimbraGal", "zimbraVirtualHost"),
        "list": ("displayName", "description", "zimbraMail", "zimbraHide"),
        "resource": ("displayName", "description", "zimbraCalRes", "zimbraPref", "zimbraMail", "zimbraHide", "zimbraAccountStatus"),
        "account": ("displayName", "givenName", "sn", "initials", "company", "department", "title", "telephoneNumber", "mobile", "street", "l", "st", "postalCode", "description", "zimbraPref", "zimbraFeature", "zimbraMail", "zimbraQuota", "zimbraCOS", "zimbraAllow", "zimbraHide", "zimbraAccountStatus"),
        "identity": ("zimbraPref", "zimbraIdentity", "displayName", "givenName", "sn", "replyTo"),
        "signature": ("zimbraSignature", "zimbraPrefMailSignature"),
    }
    explicit = {
        "global": {"zimbraDefaultDomainName", "zimbraMailPort", "zimbraMailSSLPort"},
        "domain": {"dc"},
        "account": {"mail"},
    }
    return name in explicit.get(scope, set()) or name.startswith(prefixes.get(scope, ()))


def usable_attrs(scope: str, attrs: Iterable[tuple[str, str]]) -> tuple[list[tuple[str, str]], set[str]]:
    accepted: list[tuple[str, str]] = []
    omitted: set[str] = set()
    for name, value in attrs:
        if value not in {PEM_OMITTED, ENCODED_OMITTED, OPAQUE_OMITTED} and allowed_attribute(scope, name):
            accepted.append((name, value))
        else:
            omitted.add(name)
    return accepted, omitted


def cos_blocks(backup: BackupSet) -> list[tuple[str, list[tuple[str, str]]]]:
    blocks = parse_attrs(backup.root / "zimbra" / "cos" / "all-cos.attrs")
    result: list[tuple[str, list[tuple[str, str]]]] = []
    for name, attrs in blocks:
        if not name:
            raise ParseError("Un bloque de COS no posee '# name'.")
        result.append((name, attrs))
    return result


def object_plan_action(exists: bool) -> tuple[str, str]:
    return ("skip", "colisión: objeto ya existe") if exists else ("create", "objeto ausente en destino")


def plan_configuration(backup: BackupSet) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    global_attrs, omitted = usable_attrs("global", attrs_for_single_object(backup.root / "zimbra" / "global" / "global-config.attrs", scope="global"))
    actions.append({"kind": "global-config", "id": "global", "action": "modify" if global_attrs else "manual", "reason": "atributos permitidos" if global_attrs else "sin atributos permitidos"})
    for name in sorted(omitted):
        actions.append({"kind": "attribute", "id": f"global:{name}", "action": "manual", "reason": "atributo no permitido"})
    for cos_name, _attrs in cos_blocks(backup):
        action, reason = object_plan_action(zimbra_object_exists(["gc", cos_name]))
        actions.append({"kind": "cos", "id": hashlib.sha256(cos_name.encode()).hexdigest()[:16], "action": action, "reason": reason})
    for object_id, domain in backup.domains.items():
        action, reason = object_plan_action(zimbra_object_exists(["gd", domain]))
        actions.append({"kind": "domain", "id": object_id, "action": action, "reason": reason})
    for object_id, address in backup.distribution_lists.items():
        action, reason = object_plan_action(zimbra_object_exists(["gdl", address]))
        actions.append({"kind": "distribution-list", "id": object_id, "action": action, "reason": reason})
    for object_id in backup.calendar_resources:
        resource = backup.calendar_resources[object_id]
        action, reason = object_plan_action(zimbra_object_exists(["gcr", resource]))
        actions.append({"kind": "calendar-resource", "id": object_id, "action": action, "reason": reason})
    return actions


def plan_accounts(backup: BackupSet, restore_hashes: bool) -> list[dict[str, str]]:
    actions: list[dict[str, str]] = []
    source_cos = source_cos_name_map(backup)
    for number, (object_id, account) in enumerate(backup.accounts.items(), start=1):
        emit_event("cuenta_inicio", phase="plan_accounts", object_id=object_id,
                   current=number, total=len(backup.accounts))
        print(f"Plan de cuentas: {number}/{len(backup.accounts)} | ID {object_id}", file=sys.stderr, flush=True)
        failed = False
        try:
            domain = account.rsplit("@", 1)[1]
            if not zimbra_object_exists(["gd", domain]):
                actions.append({"kind": "account", "id": object_id, "action": "blocked", "reason": "dominio no existe en destino"})
                continue
            account_attrs = attrs_for_single_object(backup.root / "zimbra" / "accounts" / object_id / "account.attrs")
            source_cos_id = attr_value(account_attrs, "zimbraCOSId")
            if source_cos_id and (
                source_cos_id not in source_cos or not zimbra_object_exists(["gc", source_cos[source_cos_id]])
            ):
                actions.append({"kind": "account", "id": object_id, "action": "blocked", "reason": "COS origen no puede traducirse al destino"})
                continue
            action, reason = object_plan_action(zimbra_object_exists(["ga", account]))
            actions.append({"kind": "account", "id": object_id, "action": action, "reason": reason})
            datasource = backup.root / "zimbra" / "accounts" / object_id / "data-sources.attrs"
            if datasource.stat().st_size:
                actions.append({"kind": "data-source", "id": object_id, "action": "manual", "reason": "puede contener credenciales o tokens externos"})
            if restore_hashes:
                actions.append({"kind": "password-hash", "id": object_id, "action": "apply" if action == "create" else "skip", "reason": "opt-in autorizado" if action == "create" else "cuenta existente no se modifica"})
        except Exception as exc:
            failed = True
            emit_event("cuenta_error", phase="plan_accounts", object_id=object_id,
                       current=number, total=len(backup.accounts), **event_error(exc))
            raise
        finally:
            if not failed:
                status = next((item["action"] for item in reversed(actions)
                               if item["kind"] == "account" and item["id"] == object_id), "unknown")
                emit_event("cuenta_fin", phase="plan_accounts", object_id=object_id,
                           current=number, total=len(backup.accounts), status=status)
    return actions


def summarise(actions: list[dict[str, str]]) -> dict[str, int]:
    summary: dict[str, int] = {}
    for action in actions:
        key = action["action"]
        summary[key] = summary.get(key, 0) + 1
    return summary


def create_plan(
    backup: BackupSet,
    scope: str,
    plan_dir: Path,
    restore_hashes: bool,
    mailhost_map: dict[str, str],
) -> tuple[Path, dict[str, Any], str]:
    emit_event("fase_inicio", phase="plan_preflight")
    version, destination_host = preflight_destination()
    emit_event("fase_fin", phase="plan_preflight")
    if restore_hashes and not backup.has_password_hashes:
        raise RestoreError("Se solicitó restaurar hashes, pero el backup no los contiene.")
    emit_event("fase_inicio", phase="plan_" + scope)
    actions = plan_configuration(backup) if scope == "configuration" else plan_accounts(backup, restore_hashes)
    emit_event("fase_fin", phase="plan_" + scope, count=len(actions))
    plan = {
        "schema_version": 1,
        "tool": {"name": Path(__file__).name, "version": SCRIPT_VERSION},
        "created_utc": utc_now(),
        "backup": {"id": backup.backup_id, "manifest_sha256": backup.manifest_hash},
        "target": {"hostname": destination_host, "zimbra_version": version},
        "scope": scope,
        "collision_policy": "skip",
        "restore_password_hashes": restore_hashes,
        "mailhost_map": mailhost_map,
        "actions": actions,
        "summary": summarise(actions),
        "limits": {"default_max_changes": 10000, "default_stop_after_errors": 3},
        "limits_note": "Sin replace, merge, borrado ni privilegios administrativos.",
    }
    ensure_private_directory(plan_dir)
    seed = f"{backup.backup_id}-{scope}-{backup.manifest_hash[:16]}-{destination_host}-{utc_now()}"
    plan_id = hashlib.sha256(seed.encode()).hexdigest()[:20]
    path = plan_dir / f"restore-plan-{backup.backup_id}-{scope}-{plan_id}.json"
    write_json_atomic(path, plan)
    plan_hash = sha256_file(path)
    emit_event("plan_guardado", phase="plan_" + scope, count=len(actions))
    return path, plan, plan_hash


def print_plan(path: Path, plan: dict[str, Any], plan_hash: str) -> None:
    summary = ", ".join(f"{key}={value}" for key, value in sorted(plan["summary"].items()))
    print("PLAN CREADO SIN MODIFICAR ZIMBRA")
    print(f"Archivo: {path}")
    print(f"SHA-256 del plan: {plan_hash}")
    print(f"Ámbito: {plan['scope']}; política de colisiones: skip.")
    print(f"Resumen: {summary or 'sin acciones'}.")
    print("Revise el plan y cree/verifique el checkpoint antes de ejecutar restore.")


class Journal:
    def __init__(self, path: Path) -> None:
        ensure_private_directory(path.parent)
        self.path = path
        self.completed: set[tuple[str, str]] = set()
        if path.exists():
            if path.is_symlink():
                raise RestoreError("El journal no puede ser un enlace simbólico.")
            for raw in path.read_text(encoding="utf-8").splitlines():
                try:
                    event = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise RestoreError("El journal existente está corrupto.") from exc
                if event.get("status") == "restored":
                    self.completed.add((str(event.get("kind")), str(event.get("id"))))
        else:
            path.touch(mode=0o600)
            os.chmod(path, 0o600)

    def done(self, kind: str, object_id: str) -> bool:
        return (kind, object_id) in self.completed

    def record(self, kind: str, object_id: str, status: str, reason: str) -> None:
        event = {"time_utc": utc_now(), "kind": kind, "id": object_id, "status": status, "reason": reason}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
            handle.flush()
            os.fsync(handle.fileno())
        safe_id = object_id if re.fullmatch(r"[0-9]{8}(?::[0-9]{6})?", object_id) else "omitido"
        emit_event("journal_estado", kind=kind, object_id=safe_id, status=status)
        if status == "restored":
            self.completed.add((kind, object_id))


def apply_attrs(command: str, target: str | None, attrs: list[tuple[str, str]]) -> None:
    """Aplica valores por argv, sin evaluar contenido como shell."""
    already_set: set[str] = set()
    for name, value in attrs:
        attribute = name if name not in already_set else f"+{name}"
        args = [command]
        if target is not None:
            args.append(target)
        args.extend([attribute, value])
        zmprov_ok(args)
        already_set.add(name)


def source_cos_name_map(backup: BackupSet) -> dict[str, str]:
    result: dict[str, str] = {}
    for name, attrs in cos_blocks(backup):
        # Las cuentas referencian zimbraCOSId; en la entrada COS el UUID suele
        # ser el atributo genérico zimbraId. Se tolera ambos formatos V3.
        source_id = attr_value(attrs, "zimbraId") or attr_value(attrs, "zimbraCOSId")
        if source_id:
            result[source_id] = name
    return result


def translated_account_attrs(
    attrs: list[tuple[str, str]], host_map: dict[str, str]
) -> tuple[list[tuple[str, str]], str, list[str], set[str]]:
    accepted, omitted = usable_attrs("account", attrs)
    result: list[tuple[str, str]] = []
    aliases: list[str] = []
    status = "locked"
    for name, value in attrs:
        if name == "zimbraAccountStatus":
            status = value.lower()
        elif name == "zimbraMailAlias":
            validate_address(value, "alias de cuenta")
            aliases.append(value)
    for name, value in accepted:
        if name in {"mail", "zimbraAccountStatus", "zimbraMailAlias"}:
            continue
        if name == "zimbraCOSId":
            # Se aplica después mediante `sac cuenta nombre-COS`, nunca como
            # UUID de origen dentro del LDAP nuevo.
            continue
        elif name == "zimbraMailHost":
            if value not in host_map:
                omitted.add(name)
                continue
            result.append((name, host_map[value]))
        else:
            result.append((name, value))
    # zimbraMailHost es deliberadamente denegado por la política común: solo se
    # vuelve admisible si se traduce mediante el mapa de topología aprobado.
    for name, value in attrs:
        if name == "zimbraMailHost":
            if value not in host_map:
                omitted.add(name)
            else:
                result.append((name, host_map[value]))
                omitted.discard(name)
    if status not in {"active", "locked", "closed", "pending", "maintenance"}:
        omitted.add("zimbraAccountStatus")
        status = "locked"
    return result, status, aliases, omitted


def restore_global(backup: BackupSet, journal: Journal, errors: list[str]) -> None:
    if journal.done("global-config", "global"):
        return
    attrs, omitted = usable_attrs("global", attrs_for_single_object(backup.root / "zimbra" / "global" / "global-config.attrs", scope="global"))
    try:
        apply_attrs("mcf", None, attrs)
        journal.record("global-config", "global", "restored", f"aplicados={len(attrs)};omitidos={len(omitted)}")
    except RestoreError:
        journal.record("global-config", "global", "failed", "zmprov falló")
        errors.append("global-config")


def restore_cos(backup: BackupSet, journal: Journal, errors: list[str]) -> None:
    for name, attrs in cos_blocks(backup):
        object_id = hashlib.sha256(name.encode()).hexdigest()[:16]
        if journal.done("cos", object_id):
            continue
        if zimbra_object_exists(["gc", name]):
            journal.record("cos", object_id, "skipped", "colisión")
            continue
        allowed, omitted = usable_attrs("cos", attrs)
        allowed = [(key, value) for key, value in allowed if key not in {"cn", "zimbraCOSId"}]
        try:
            zmprov_ok(["cc", name])
            apply_attrs("mc", name, allowed)
            journal.record("cos", object_id, "restored", f"omitidos={len(omitted)}")
        except RestoreError:
            journal.record("cos", object_id, "failed", "zmprov falló")
            errors.append("cos")


def restore_domains(backup: BackupSet, journal: Journal, errors: list[str]) -> None:
    for object_id, domain in backup.domains.items():
        if journal.done("domain", object_id):
            continue
        if zimbra_object_exists(["gd", domain]):
            journal.record("domain", object_id, "skipped", "colisión")
            continue
        attrs = attrs_for_single_object(backup.root / "zimbra" / "domains" / f"{object_id}.attrs")
        allowed, omitted = usable_attrs("domain", attrs)
        aliases = [value for name, value in attrs if name == "zimbraDomainAlias"]
        allowed = [(name, value) for name, value in allowed if name not in {"dc", "zimbraDomainName", "zimbraDomainAlias", "zimbraDomainDefaultCOSId"}]
        try:
            zmprov_ok(["cd", domain])
            apply_attrs("md", domain, allowed)
            for alias in aliases:
                validate_name(alias, "alias de dominio")
                zmprov_ok(["cad", alias, domain])
            journal.record("domain", object_id, "restored", f"aliases={len(aliases)};omitidos={len(omitted)}")
        except RestoreError:
            journal.record("domain", object_id, "failed", "zmprov falló")
            errors.append("domain")


def restore_calendar_resources(backup: BackupSet, journal: Journal, errors: list[str]) -> None:
    for object_id, resource in backup.calendar_resources.items():
        if journal.done("calendar-resource", object_id):
            continue
        if zimbra_object_exists(["gcr", resource]):
            journal.record("calendar-resource", object_id, "skipped", "colisión")
            continue
        attrs = attrs_for_single_object(backup.root / "zimbra" / "calendar-resources" / f"{object_id}.attrs")
        allowed, omitted = usable_attrs("resource", attrs)
        allowed = [(name, value) for name, value in allowed if name not in {"mail", "zimbraMailHost"}]
        try:
            zmprov_ok(["ccr", resource])
            apply_attrs("mcr", resource, allowed)
            journal.record("calendar-resource", object_id, "restored", f"omitidos={len(omitted)}")
        except RestoreError:
            journal.record("calendar-resource", object_id, "failed", "zmprov falló")
            errors.append("calendar-resource")


def restore_distribution_lists(backup: BackupSet, journal: Journal, errors: list[str]) -> None:
    for object_id, address in backup.distribution_lists.items():
        if journal.done("distribution-list", object_id):
            continue
        if zimbra_object_exists(["gdl", address]):
            journal.record("distribution-list", object_id, "skipped", "colisión")
            continue
        attrs = attrs_for_single_object(backup.root / "zimbra" / "distribution-lists" / f"{object_id}.attrs")
        allowed, omitted = usable_attrs("list", attrs)
        aliases = [value for name, value in attrs if name == "zimbraMailAlias"]
        allowed = [(name, value) for name, value in allowed if name not in {"mail", "zimbraMailAlias"}]
        try:
            zmprov_ok(["cdl", address])
            apply_attrs("mdl", address, allowed)
            for alias in aliases:
                validate_address(alias, "alias de lista")
                zmprov_ok(["adla", address, alias])
            journal.record("distribution-list", object_id, "restored", f"aliases={len(aliases)};omitidos={len(omitted)}")
        except RestoreError:
            journal.record("distribution-list", object_id, "failed", "zmprov falló")
            errors.append("distribution-list")


def restore_list_members(backup: BackupSet, journal: Journal, errors: list[str]) -> None:
    for object_id, address in backup.distribution_lists.items():
        member_file = backup.root / "zimbra" / "distribution-lists" / f"{object_id}.members"
        if not member_file.is_file():
            continue
        for sequence, raw in enumerate(member_file.read_text(encoding="utf-8").splitlines(), start=1):
            member = raw.strip()
            if not member:
                continue
            validate_address(member, "miembro de lista")
            member_id = f"{object_id}:{sequence:06d}"
            if journal.done("distribution-list-member", member_id):
                continue
            if not zimbra_object_exists(["ga", member]):
                journal.record("distribution-list-member", member_id, "manual", "miembro ausente en destino")
                continue
            try:
                zmprov_ok(["adlm", address, member])
                journal.record("distribution-list-member", member_id, "restored", "miembro agregado")
            except RestoreError:
                journal.record("distribution-list-member", member_id, "failed", "zmprov falló")
                errors.append("distribution-list-member")


def restore_signatures(backup: BackupSet, object_id: str, account: str, journal: Journal, errors: list[str]) -> None:
    blocks = parse_attrs(backup.root / "zimbra" / "accounts" / object_id / "signatures.attrs")
    for sequence, (name, attrs) in enumerate(blocks, start=1):
        if not name or not attrs:
            continue
        sub_id = f"{object_id}:{sequence:04d}"
        if journal.done("signature", sub_id):
            continue
        allowed, omitted = usable_attrs("signature", attrs)
        allowed = [(key, value) for key, value in allowed if key not in {"zimbraSignatureName", "zimbraPrefMailSignature"}]
        if not allowed:
            journal.record("signature", sub_id, "manual", "sin atributos de firma permitidos")
            continue
        try:
            first_name, first_value = allowed[0]
            zmprov_ok(["csig", account, name, first_name, first_value])
            if len(allowed) > 1:
                journal.record("signature", sub_id, "manual", f"firma creada; atributos adicionales={len(allowed)-1};omitidos={len(omitted)}")
            else:
                journal.record("signature", sub_id, "restored", f"omitidos={len(omitted)}")
        except RestoreError:
            journal.record("signature", sub_id, "failed", "zmprov falló")
            errors.append("signature")


def restore_identities(backup: BackupSet, object_id: str, account: str, journal: Journal, errors: list[str]) -> None:
    blocks = parse_attrs(backup.root / "zimbra" / "accounts" / object_id / "identities.attrs")
    for sequence, (name, attrs) in enumerate(blocks, start=1):
        if not name or not attrs:
            continue
        sub_id = f"{object_id}:{sequence:04d}"
        if journal.done("identity", sub_id):
            continue
        allowed, omitted = usable_attrs("identity", attrs)
        allowed = [(key, value) for key, value in allowed if key != "zimbraPrefIdentityName"]
        try:
            arguments = ["mid" if name == "DEFAULT" else "cid", account, name]
            for key, value in allowed:
                arguments.extend([key, value])
            zmprov_ok(arguments)
            journal.record("identity", sub_id, "restored", f"omitidos={len(omitted)}")
        except RestoreError:
            journal.record("identity", sub_id, "failed", "zmprov falló")
            errors.append("identity")


def read_password_hash(backup: BackupSet, object_id: str) -> str:
    attrs = attrs_for_single_object(backup.root / "zimbra" / "sensitive" / "password-hashes" / f"{object_id}.attrs")
    value = attr_value(attrs, "userPassword")
    if not value or not HASH_RE.fullmatch(value):
        raise RestoreError("El formato del hash no pertenece al conjunto permitido.")
    return value


def restore_password_hash(account: str, hash_value: str) -> None:
    # stdin evita que el hash aparezca en argv, plan, journal o trazas de shell.
    command = f"ma {account} userPassword {hash_value}\n"
    result = run_as_zimbra([], input_text=command)
    require_zimbra_success(result)


def restore_account_memberships(backup: BackupSet, object_id: str, account: str, journal: Journal, errors: list[str]) -> None:
    path = backup.root / "zimbra" / "accounts" / object_id / "memberships.txt"
    for sequence, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        list_address = raw.strip()
        if not list_address:
            continue
        validate_address(list_address, "membresía")
        membership_id = f"{object_id}:{sequence:06d}"
        if journal.done("membership", membership_id):
            continue
        if not zimbra_object_exists(["gdl", list_address]):
            journal.record("membership", membership_id, "manual", "lista ausente en destino")
            continue
        try:
            zmprov_ok(["adlm", list_address, account])
            journal.record("membership", membership_id, "restored", "membresía agregada")
        except RestoreError:
            journal.record("membership", membership_id, "failed", "zmprov falló")
            errors.append("membership")


PASSWORD_POLICY_FIELDS = (
    "zimbraPasswordMinLength", "zimbraPasswordMaxLength", "zimbraPasswordMinUpperCaseChars",
    "zimbraPasswordMinLowerCaseChars", "zimbraPasswordMinNumericChars", "zimbraPasswordMinPunctuationChars",
    "zimbraPasswordMinAlphaChars", "zimbraPasswordMinDigitsOrPuncs",
    "zimbraPasswordAllowedChars", "zimbraPasswordAllowedPunctuationChars",
)
TEMP_PUNCTUATION = "!@%+=_-."  # Sin espacios, comillas ni escapes para parseLine de zmprov.


def policy_number(policy: dict[str, str], key: str, required: bool = False) -> int:
    """Lee entero decimal 0..4096 sin exponer valores externos; ausente opcional vale cero."""
    value = policy.get(key)
    if value is None and not required:
        return 0
    if value is None or not re.fullmatch(r"[0-9]{1,4}", value) or int(value) > 4096:
        raise ZimbraCommandError("POLITICA_NUMERICA_INVALIDA")
    return int(value)


def password_satisfies_policy(secret: str, policy: dict[str, str]) -> bool:
    """Verifica longitud y categorías ASCII localmente; no imprime secreto ni ejecuta regex externo."""
    if any(policy.get(key, "") for key in ("zimbraPasswordAllowedChars", "zimbraPasswordAllowedPunctuationChars")):
        raise ZimbraCommandError("POLITICA_REGEX_REQUIERE_REVISION")
    minimum = policy_number(policy, "zimbraPasswordMinLength", True)
    maximum = policy_number(policy, "zimbraPasswordMaxLength", True)
    if not 1 <= len(secret) <= 256 or not minimum <= len(secret) <= maximum:
        return False
    if any(c not in string.ascii_letters + string.digits + TEMP_PUNCTUATION for c in secret):
        return False
    upper = sum(c in string.ascii_uppercase for c in secret)
    lower = sum(c in string.ascii_lowercase for c in secret)
    digits = sum(c in string.digits for c in secret)
    punctuation = sum(c in TEMP_PUNCTUATION for c in secret)
    return all((
        upper >= max(1, policy_number(policy, "zimbraPasswordMinUpperCaseChars")),
        lower >= max(1, policy_number(policy, "zimbraPasswordMinLowerCaseChars")),
        digits >= max(1, policy_number(policy, "zimbraPasswordMinNumericChars")),
        punctuation >= max(1, policy_number(policy, "zimbraPasswordMinPunctuationChars")),
        upper + lower >= policy_number(policy, "zimbraPasswordMinAlphaChars"),
        digits + punctuation >= policy_number(policy, "zimbraPasswordMinDigitsOrPuncs"),
    ))


def generate_temporary_password(policy: dict[str, str]) -> str:
    """Genera por CSPRNG un secreto que cumple restricciones soportadas; falla antes de mutar si no puede."""
    if any(policy.get(key, "") for key in ("zimbraPasswordAllowedChars", "zimbraPasswordAllowedPunctuationChars")):
        raise ZimbraCommandError("POLITICA_REGEX_REQUIERE_REVISION")
    minimum = policy_number(policy, "zimbraPasswordMinLength", True)
    maximum = min(256, policy_number(policy, "zimbraPasswordMaxLength", True))
    upper = max(1, policy_number(policy, "zimbraPasswordMinUpperCaseChars"))
    lower = max(1, policy_number(policy, "zimbraPasswordMinLowerCaseChars"))
    digits = max(1, policy_number(policy, "zimbraPasswordMinNumericChars"))
    punctuation = max(1, policy_number(policy, "zimbraPasswordMinPunctuationChars"))
    lower += max(0, policy_number(policy, "zimbraPasswordMinAlphaChars") - upper - lower)
    digits += max(0, policy_number(policy, "zimbraPasswordMinDigitsOrPuncs") - digits - punctuation)
    needed = upper + lower + digits + punctuation
    if maximum < max(minimum, needed):
        raise ZimbraCommandError("POLITICA_NO_SATISFACIBLE")
    length = min(maximum, max(32, minimum, needed))
    pieces = [secrets.choice(pool) for pool, count in (
        (string.ascii_uppercase, upper), (string.ascii_lowercase, lower),
        (string.digits, digits), (TEMP_PUNCTUATION, punctuation)) for _ in range(count)]
    pool = string.ascii_letters + string.digits + TEMP_PUNCTUATION
    pieces.extend(secrets.choice(pool) for _ in range(length - needed))
    secrets.SystemRandom().shuffle(pieces)
    secret = "".join(pieces)
    if not password_satisfies_policy(secret, policy):
        raise ZimbraCommandError("GENERADOR_NO_CUMPLE_POLITICA")
    return secret


def creation_cos_policy(account: str, explicit_cos: str | None) -> tuple[str, dict[str, str]]:
    """Consulta COS destino para crear con UUID correcto y política de esa COS, sin escribir configuración."""
    selector = explicit_cos
    if selector is None:
        domain = account.rsplit("@", 1)[1]
        output = zmprov_ok(["gd", domain, "zimbraDomainDefaultCOSId"])
        ids = re.findall(r"(?m)^zimbraDomainDefaultCOSId: ([^\r\n]+)$", output)
        if len(ids) > 1:
            raise ZimbraCommandError("COS_DOMINIO_AMBIGUA")
        selector = ids[0] if ids else "default"
    validate_name(selector, "COS destino")
    output = zmprov_ok(["gc", selector, "zimbraId", *PASSWORD_POLICY_FIELDS])
    ids = re.findall(r"(?m)^zimbraId: ([^\r\n]+)$", output)
    if len(ids) != 1 or not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", ids[0]):
        raise ZimbraCommandError("COS_DESTINO_NO_VERIFICABLE")
    policy = {}
    for field in PASSWORD_POLICY_FIELDS:
        values = re.findall(r"(?m)^" + re.escape(field) + r": ?([^\r\n]*)$", output)
        if len(values) > 1:
            raise ZimbraCommandError("POLITICA_AMBIGUA")
        if values:
            policy[field] = values[0]
    return ids[0], policy


def restore_accounts(
    backup: BackupSet,
    journal: Journal,
    errors: list[str],
    restore_hashes: bool,
    host_map: dict[str, str],
    stop_after_errors: int,
) -> None:
    source_cos = source_cos_name_map(backup)
    policy_cache = {}
    for number, (object_id, account) in enumerate(backup.accounts.items(), start=1):
        if len(errors) >= stop_after_errors:
            print(f"Progreso cuentas: {number - 1}/{len(backup.accounts)} (detenido por errores)")
            break
        emit_event("cuenta_inicio", phase="restore_accounts", object_id=object_id,
                   current=number, total=len(backup.accounts))
        if journal.done("account", object_id):
            print(f"Progreso cuentas: {number}/{len(backup.accounts)} (reanudado)")
            continue
        if zimbra_object_exists(["ga", account]):
            journal.record("account", object_id, "skipped", "colisión")
            print(f"Progreso cuentas: {number}/{len(backup.accounts)} (omitida)")
            continue
        attrs = attrs_for_single_object(backup.root / "zimbra" / "accounts" / object_id / "account.attrs")
        account_attrs, source_status, aliases, omitted = translated_account_attrs(attrs, host_map)
        source_cos_id = attr_value(attrs, "zimbraCOSId")
        if source_cos_id and (
            source_cos_id not in source_cos or not zimbra_object_exists(["gc", source_cos[source_cos_id]])
        ):
            journal.record("account", object_id, "blocked", "COS origen no está disponible en destino")
            errors.append("account")
            print(f"Progreso cuentas: {number}/{len(backup.accounts)} (bloqueada)")
            continue
        hash_applied = False
        errors_before_account = len(errors)
        stage = "politica_contrasena"
        try:
            emit_event("etapa_cuenta", phase=stage, object_id=object_id)
            explicit_cos = source_cos[source_cos_id] if source_cos_id else None
            cache_key = (explicit_cos, account.rsplit("@", 1)[1] if explicit_cos is None else "")
            if cache_key not in policy_cache:
                policy_cache[cache_key] = creation_cos_policy(account, explicit_cos)
            destination_cos_id, policy = policy_cache[cache_key]
            temporary_secret = generate_temporary_password(policy)
            stage = "crear_cuenta"
            emit_event("etapa_cuenta", phase=stage, object_id=object_id)
            # Se crea bloqueada incluso antes de restaurar atributos o hash.
            create_command = f"ca {account} {temporary_secret} zimbraAccountStatus locked zimbraCOSId {destination_cos_id}\n"
            result = run_as_zimbra([], input_text=create_command)
            require_zimbra_success(result)
            stage = "verificar_creacion"
            emit_event("etapa_cuenta", phase=stage, object_id=object_id)
            verify_created_account(account)
            if source_cos_id:
                stage = "asignar_cos"
                emit_event("etapa_cuenta", phase=stage, object_id=object_id)
                zmprov_ok(["sac", account, source_cos[source_cos_id]])
            stage = "atributos_cuenta"
            emit_event("etapa_cuenta", phase=stage, object_id=object_id)
            apply_attrs("ma", account, account_attrs)
            if restore_hashes:
                stage = "hash_contrasena"
                emit_event("etapa_cuenta", phase=stage, object_id=object_id)
                restore_password_hash(account, read_password_hash(backup, object_id))
                hash_applied = True
            stage = "firmas_identidades_alias_membresias"
            emit_event("etapa_cuenta", phase=stage, object_id=object_id)
            restore_signatures(backup, object_id, account, journal, errors)
            restore_identities(backup, object_id, account, journal, errors)
            for sequence, alias in enumerate(aliases, start=1):
                alias_id = f"{object_id}:{sequence:06d}"
                if journal.done("account-alias", alias_id):
                    continue
                try:
                    zmprov_ok(["aaa", account, alias])
                    journal.record("account-alias", alias_id, "restored", "alias agregado")
                except RestoreError:
                    journal.record("account-alias", alias_id, "failed", "colisión o error de zmprov")
                    errors.append("account-alias")
            restore_account_memberships(backup, object_id, account, journal, errors)
            # Si un subcomponente falló, nunca se habilita la cuenta parcialmente
            # restaurada; queda bloqueada para la conciliación posterior.
            final_status = source_status if hash_applied and len(errors) == errors_before_account else "locked"
            stage = "estado_final"
            emit_event("etapa_cuenta", phase=stage, object_id=object_id)
            zmprov_ok(["ma", account, "zimbraAccountStatus", final_status])
            detail = f"hash={'aplicado' if hash_applied else 'no_aplicado'};omitidos={len(omitted)};estado={final_status}"
            if len(errors) == errors_before_account:
                journal.record("account", object_id, "restored", detail)
                print(f"Progreso cuentas: {number}/{len(backup.accounts)} (restaurada)")
            else:
                journal.record("account", object_id, "partial", detail)
                print(f"Progreso cuentas: {number}/{len(backup.accounts)} (parcial y bloqueada)")
        except (RestoreError, ParseError) as exc:
            code = exc.code if isinstance(exc, ZimbraCommandError) else "RESTORE_ERROR"
            emit_event("cuenta_error", phase=stage, object_id=object_id, zimbra_code=code)
            print(f"Fallo ID {object_id}: etapa={stage}; código={code}", file=sys.stderr, flush=True)
            # La cuenta queda bloqueada si alcanzó a crearse; no se borra automáticamente.
            journal.record("account", object_id, "failed", f"etapa={stage};codigo={code};revisar y reconciliar")
            errors.append("account")
            print(f"Progreso cuentas: {number}/{len(backup.accounts)} (fallida)")


def validate_execution_plan(plan_path: Path, expected_sha: str, backup: BackupSet, scope: str, restore_hashes: bool) -> dict[str, Any]:
    if not plan_path.is_absolute() or not plan_path.is_file() or plan_path.is_symlink():
        raise RestoreError("--approved-plan debe ser un archivo absoluto regular.")
    actual = sha256_file(plan_path)
    if not re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha) or actual.lower() != expected_sha.lower():
        raise RestoreError("El hash del plan aprobado no coincide; genere y revise un plan nuevo.")
    plan = read_json(plan_path)
    if plan.get("backup", {}).get("id") != backup.backup_id or plan.get("backup", {}).get("manifest_sha256") != backup.manifest_hash:
        raise RestoreError("El plan no corresponde al backup indicado.")
    if plan.get("scope") != scope or bool(plan.get("restore_password_hashes")) != restore_hashes:
        raise RestoreError("El plan no coincide con el ámbito o la política de hashes solicitada.")
    if plan.get("collision_policy") != "skip":
        raise RestoreError("Solo se admite la política de colisiones skip.")
    return plan


def count_changes(plan: dict[str, Any]) -> int:
    return sum(1 for item in plan.get("actions", []) if item.get("action") in {"create", "modify", "apply"})


def action_fingerprint(actions: Iterable[dict[str, str]]) -> list[tuple[str, str, str]]:
    """Compara el plan contra el inventario destino sin registrar nombres reales."""
    return [(str(item.get("kind")), str(item.get("id")), str(item.get("action"))) for item in actions]


def confirmation_reason(answer: str, plan_sha256: str) -> str:
    """Valida texto con separadores acotados y envoltura pareada de pegado; retorna código sin contenido."""
    text = answer.strip()
    if text.startswith("\x1b[200~") and text.endswith("\x1b[201~"):
        text = text[6:-6].strip()
    if any(ord(char) < 32 and char != "\t" for char in text) or "\x7f" in text:
        return "control_terminal"
    match = re.fullmatch(r"RESTAURAR[ \t\u00a0\u202f]+([0-9a-fA-F]{64})", text)
    if not match:
        return "formato_o_caracter_no_admitido"
    if match.group(1).lower() != plan_sha256.lower():
        return "hash_distinto"
    return "aceptada"


def confirm_restore(plan_sha256: str) -> None:
    """Exige intención y hash completos en tres intentos; informa motivos sin exponer entrada."""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", plan_sha256):
        raise RestoreError("El SHA-256 de confirmación debe tener 64 dígitos hexadecimales ASCII.")
    expected = "RESTAURAR " + plan_sha256.lower()
    for attempt in range(1, 4):
        emit_event("espera_operador", phase="confirmacion_restore", current=attempt, total=3)
        try:
            answer = input(f"Intento {attempt}/3. Escriba exactamente {expected} para continuar: ").strip()
        except EOFError as exc:
            emit_event("confirmacion_cancelada", phase="confirmacion_restore", current=attempt, total=3)
            raise RestoreError("Entrada cerrada; confirmación cancelada, no se realizaron cambios.") from exc
        reason = confirmation_reason(answer, plan_sha256)
        if reason == "aceptada":
            emit_event("confirmacion_aceptada", phase="confirmacion_restore", current=attempt, total=3)
            return
        emit_event("confirmacion_rechazada", phase="confirmacion_restore", current=attempt, total=3, reason_code=reason)
        print(f"Motivo: {reason}. No se registra el texto ingresado.", file=sys.stderr, flush=True)
        if attempt < 3:
            print(f"La entrada no coincide. Quedan {3 - attempt} intentos; no se han aplicado cambios. "
                  "Escriba RESTAURAR, un espacio normal y el hash indicado.", file=sys.stderr, flush=True)
    raise RestoreError("Confirmación no aceptada tras 3 intentos; no se realizaron cambios.")


def run_restore(args: argparse.Namespace, backup: BackupSet, plan: dict[str, Any]) -> int:
    version, destination_host = preflight_destination()
    target = plan.get("target", {})
    if target.get("hostname") != destination_host or target.get("zimbra_version") != version:
        raise RestoreError("El destino cambió desde la planificación; genere un nuevo plan.")
    current_actions = (
        plan_configuration(backup)
        if args.scope == "configuration"
        else plan_accounts(backup, args.restore_password_hashes)
    )
    if action_fingerprint(current_actions) != action_fingerprint(plan.get("actions", [])):
        raise RestoreError("El inventario del destino cambió desde el plan; genere, revise y apruebe uno nuevo.")
    if not args.checkpoint_id or not args.approver or not args.window_id:
        raise RestoreError("restore requiere --checkpoint-id, --approver y --window-id.")
    if args.max_changes <= 0 or args.stop_after_errors <= 0:
        raise RestoreError("Los límites de cambios y errores deben ser positivos.")
    changes = count_changes(plan)
    if changes > args.max_changes:
        raise RestoreError("El plan supera --max-changes; ajuste el límite únicamente tras revisión.")
    if args.restore_password_hashes:
        if not backup.has_password_hashes:
            raise RestoreError("El backup no contiene hashes de contraseña.")
        if backup.plaintext_password_hashes and not args.accept_plaintext_password_hash_risk:
            raise RestoreError("Los hashes proceden de texto claro: agregue la aceptación explícita del riesgo.")
    plan_map = plan.get("mailhost_map", {})
    if not isinstance(plan_map, dict):
        raise RestoreError("El plan contiene un mailhost_map inválido.")
    work_root = Path(args.work_root)
    if not work_root.is_absolute() or work_root == Path("/"):
        raise RestoreError("--work-root debe ser una ruta absoluta específica, distinta de /.")
    ensure_private_directory(work_root)
    work_root = work_root.resolve(strict=True)
    journal_dir = work_root / "journals"
    journal_path = Path(args.journal).resolve() if args.journal else journal_dir / f"restore-{backup.backup_id}-{args.scope}-{utc_now().replace(':', '')}.jsonl"
    if not journal_path.is_absolute():
        raise RestoreError("--journal debe ser una ruta absoluta.")
    journal = Journal(journal_path)
    confirm_restore(args.approved_plan_sha256)
    errors: list[str] = []
    print("Inicio de restauración. Los nombres y secretos se mantienen fuera de consola.")
    if args.scope == "configuration":
        restore_global(backup, journal, errors)
        if len(errors) < args.stop_after_errors:
            restore_cos(backup, journal, errors)
        if len(errors) < args.stop_after_errors:
            restore_domains(backup, journal, errors)
        if len(errors) < args.stop_after_errors:
            restore_calendar_resources(backup, journal, errors)
        if len(errors) < args.stop_after_errors:
            restore_distribution_lists(backup, journal, errors)
        if len(errors) < args.stop_after_errors:
            restore_list_members(backup, journal, errors)
    else:
        restore_accounts(
            backup,
            journal,
            errors,
            args.restore_password_hashes,
            {str(k): str(v) for k, v in plan_map.items()},
            args.stop_after_errors,
        )
    print(f"Journal: {journal_path}")
    if errors:
        print(f"RESTORE INCOMPLETO: errores={len(errors)}. No se eliminaron objetos ni evidencias.")
        return 2
    print("RESTORE FINALIZADO: ejecute la verificación funcional y conciliación indicadas en el manual.")
    return 0


def common_backup_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--log-dir", default=str(DEFAULT_LOG_ROOT), help="Directorio privado de eventos (0700), archivos JSONL 0600.")
    parser.add_argument("--backup-dir", required=True, help="Directorio absoluto del árbol V3 ya extraído.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Restauración lógica V3 hacia Zimbra FOSS 10.x. Usuario: root para plan y restore; zmprov como zimbra. inspect requiere lectura. Use inspect --help, plan --help o restore --help para parámetros.")
    parser.add_argument("--version", action="version", version=SCRIPT_VERSION)
    sub = parser.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("inspect", help="Validar el árbol de backup sin conectar al destino.")
    common_backup_argument(inspect)
    plan = sub.add_parser("plan", help="Crear plan sin modificar Zimbra.")
    common_backup_argument(plan)
    plan.add_argument("--scope", choices=("configuration", "accounts"), required=True)
    plan.add_argument("--plan-dir", default=str(DEFAULT_WORK_ROOT / "plans"), help="Raíz privada para planes.")
    plan.add_argument("--mailhost-map", help="TSV absoluto origen<TAB>destino; obligatorio en backup multinodo.")
    plan.add_argument("--restore-password-hashes", action="store_true", help="Incluir la fase sensible de hashes en el plan de cuentas.")
    restore = sub.add_parser("restore", help="Ejecutar un plan exacto previamente aprobado.")
    common_backup_argument(restore)
    restore.add_argument("--scope", choices=("configuration", "accounts"), required=True)
    restore.add_argument("--approved-plan", required=True, help="Plan absoluto generado por este script.")
    restore.add_argument("--approved-plan-sha256", required=True, help="SHA-256 exacto del plan aprobado.")
    restore.add_argument("--checkpoint-id", required=True, help="ID verificable de snapshot/backup del destino.")
    restore.add_argument("--approver", required=True, help="Identificador del aprobador de la ventana.")
    restore.add_argument("--window-id", required=True, help="Identificador de la ventana de cambio.")
    restore.add_argument("--work-root", default=str(DEFAULT_WORK_ROOT), help="Directorio absoluto 0700 de trabajo.")
    restore.add_argument("--journal", help="Journal absoluto para reanudar una misma ejecución.")
    restore.add_argument("--max-changes", type=int, default=10000)
    restore.add_argument("--stop-after-errors", type=int, default=3)
    restore.add_argument("--restore-password-hashes", action="store_true")
    restore.add_argument("--accept-plaintext-password-hash-risk", action="store_true")
    menu = sub.add_parser("menu", help="Menú interactivo: configuración o cuentas; crea un plan sin cambios.")
    common_backup_argument(menu)
    menu.add_argument("--plan-dir", default=str(DEFAULT_WORK_ROOT / "plans"))
    menu.add_argument("--mailhost-map")
    test = sub.add_parser("test-confirmation", help="Prueba solo la entrada de confirmación; no consulta ni modifica Zimbra.")
    test.add_argument("--approved-plan-sha256", required=True)
    test.add_argument("--log-dir", default=str(DEFAULT_LOG_ROOT))
    batch_test = sub.add_parser("test-batch-input", help="Prueba relay por lectura de COS default; no crea ni modifica objetos.")
    batch_test.add_argument("--log-dir", default=str(DEFAULT_LOG_ROOT))
    policy_test = sub.add_parser("test-password-policy", help="Consulta COS y prueba generador sin mostrar secreto ni crear cuentas.")
    policy_test.add_argument("--cos", default="default")
    policy_test.add_argument("--log-dir", default=str(DEFAULT_LOG_ROOT))
    return parser


def interactive_menu(args: argparse.Namespace, backup: BackupSet) -> int:
    print("Seleccione qué desea planificar (no se aplicarán cambios):")
    print("  1) Restaurar configuración lógica: global permitida, COS, dominios y listas")
    print("  2) Restaurar cuentas: cuentas, hash opcional, alias, firmas, filtros y membresías")
    print("  0) Salir")
    emit_event("espera_operador", phase="menu")
    choice = input("Opción: ").strip()
    if choice == "0":
        return 0
    if choice not in {"1", "2"}:
        raise RestoreError("Opción de menú inválida.")
    scope = "configuration" if choice == "1" else "accounts"
    emit_event("ambito_elegido", phase="plan_" + scope)
    restore_hashes = False
    if scope == "accounts" and backup.has_password_hashes:
        restore_hashes = input("¿Incluir hashes actuales de contraseña en el plan? [s/N]: ").strip().lower() in {"s", "si", "sí"}
    plan_dir = Path(args.plan_dir)
    if not plan_dir.is_absolute():
        raise RestoreError("--plan-dir debe ser absoluto.")
    destination_version, destination_host = preflight_destination()
    del destination_version, destination_host
    host_map = load_mailhost_map(args.mailhost_map, backup, preflight_destination()[1])
    path, plan, plan_hash = create_plan(backup, scope, plan_dir, restore_hashes, host_map)
    print_plan(path, plan, plan_hash)
    return 0


def main(argv: list[str] | None = None) -> int:
    if sys.version_info < MINIMUM_PYTHON:
        raise RestoreError("El restaurador de cuentas requiere Python 3.8 o posterior.")
    os.umask(0o077)
    parser = build_parser()
    arguments = list(sys.argv[1:] if argv is None else argv)
    # Conservar el menú abreviado sin interceptar opciones globales informativas.
    if arguments and arguments[0].startswith("-") and arguments[0] not in {"--version", "--help", "-h"}:
        arguments.insert(0, "menu")
    args = parser.parse_args(arguments)
    global EVENT_LOG
    EVENT_LOG = EventLog(Path(args.log_dir))
    print(f"Log de eventos: {EVENT_LOG.path}", file=sys.stderr, flush=True)
    try:
        emit_event("ejecucion_inicio", phase=args.command)
        result = execute_command(args)
        emit_event("ejecucion_fin", phase=args.command, returncode=result)
        return result
    except BaseException as exc:
        try:
            emit_event("ejecucion_interrumpida" if isinstance(exc, KeyboardInterrupt) else "ejecucion_error",
                       phase=args.command, **event_error(exc))
        except RestoreError:
            print("No se pudo registrar el error final; preserve el log y el journal.", file=sys.stderr, flush=True)
        if isinstance(exc, OSError):
            raise RestoreError("Error de E/S durante la ejecución; consulte el log protegido.") from exc
        raise
    finally:
        log, EVENT_LOG = EVENT_LOG, None
        log.close()


def execute_command(args: argparse.Namespace) -> int:
    """Ejecuta el comando ya validado; las fases de observabilidad no modifican el plan."""
    if args.command == "test-password-policy":
        ensure_root()
        validate_name(args.cos, "COS de prueba")
        _, policy = creation_cos_policy("diagnostico@example.invalid", args.cos)
        generate_temporary_password(policy)
        print("POLÍTICA COMPATIBLE: generador validado; no se mostró el secreto ni se creó ninguna cuenta.", flush=True)
        return 0
    if args.command == "test-batch-input":
        ensure_root()
        print("PRUEBA DE PIPE: solo lectura de COS default; no se restaurarán cuentas.", flush=True)
        output = zmprov_ok([], input_text="gc default zimbraId\n")
        ids = re.findall(r"(?m)^zimbraId: ([^\r\n]+)$", output)
        if len(ids) != 1 or not re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", ids[0]):
            raise RestoreError("La prueba de pipe no obtuvo una COS verificable.")
        print("PIPE CORRECTO: COS default leída; no se modificó Zimbra.", flush=True)
        return 0
    if args.command == "test-confirmation":
        print("PRUEBA DE ENTRADA: no se consultará ni modificará Zimbra.", flush=True)
        confirm_restore(args.approved_plan_sha256)
        print("CONFIRMACIÓN CORRECTA EN PRUEBA; no se ejecutó restauración.", flush=True)
        return 0
    emit_event("fase_inicio", phase="validar_respaldo")
    backup = validate_backup(args.backup_dir)
    emit_event("fase_fin", phase="validar_respaldo", count=len(backup.accounts))
    if args.command == "inspect":
        print_inspection(backup)
        return 0
    if args.command == "menu":
        return interactive_menu(args, backup)
    if args.command == "plan":
        emit_event("fase_inicio", phase="preflight_y_mapa")
        plan_dir = Path(args.plan_dir)
        if not plan_dir.is_absolute():
            raise RestoreError("--plan-dir debe ser una ruta absoluta.")
        _version, destination_host = preflight_destination()
        host_map = load_mailhost_map(args.mailhost_map, backup, destination_host)
        emit_event("fase_fin", phase="preflight_y_mapa")
        path, plan, plan_hash = create_plan(backup, args.scope, plan_dir, args.restore_password_hashes, host_map)
        print_plan(path, plan, plan_hash)
        return 0
    if args.command == "restore":
        emit_event("fase_inicio", phase="validar_plan_aprobado")
        approved_plan = Path(args.approved_plan)
        plan = validate_execution_plan(approved_plan, args.approved_plan_sha256, backup, args.scope, args.restore_password_hashes)
        emit_event("fase_fin", phase="validar_plan_aprobado")
        emit_event("fase_inicio", phase="restore_" + args.scope)
        result = run_restore(args, backup, plan)
        emit_event("fase_fin", phase="restore_" + args.scope, returncode=result)
        return result
    raise RestoreError("Comando no reconocido.")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrumpido; no se marcaron unidades incompletas como correctas.", file=sys.stderr)
        raise SystemExit(130)
    except RestoreError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
