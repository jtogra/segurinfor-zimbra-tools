#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Compatibilidad V3 extraída de restore-cuentas 1.0.13; no contiene CLI mutante V1.
from __future__ import annotations

import argparse
import base64
import binascii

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

SCRIPT_VERSION = "2.0.10"

MINIMUM_PYTHON = (3, 8)

ZIMBRA_BIN = Path("/opt/zimbra/bin")

ZMPROV = ZIMBRA_BIN / "zmprov"

ZMCONTROL = ZIMBRA_BIN / "zmcontrol"

ZMHOSTNAME = ZIMBRA_BIN / "zmhostname"

RUNUSER = Path("/usr/sbin/runuser")

DEFAULT_WORK_ROOT = Path("/var/lib/zimbra-restore-v3")

ATTR_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]*):(?: ?)(.*)$")

# Aviso JVM observado antes de la salida de zmprov. Solo se admite en la primera línea.
JVM_PERFDATA_LOCK_RE = re.compile(
    r"\[[0-9]+(?:\.[0-9]+)?s\]\[warning\]\[perf,memops\] "
    r"Cannot use file /tmp/hsperfdata_zimbra/[1-9][0-9]* "
    r"because it is locked by another process \(errno = 11\)"
)

ENCODED_ATTR_RE = re.compile(r"^([A-Za-z][A-Za-z0-9]*)::(?: ?)([A-Za-z0-9+/=]*)$")

PEM_BEGIN_RE = re.compile(r"^-----BEGIN ([A-Z][A-Z0-9 ]{0,63})-----$")

PEM_BODY_RE = re.compile(r"^[A-Za-z0-9+/=]{1,4096}$")

PEM_HEADER_RE = re.compile(r"^(?:Proc-Type|DEK-Info): [\x20-\x7e]{1,4096}$")

PEM_OMITTED = "<PEM omitido>"

ENCODED_OMITTED = "<base64 omitido>"

OPAQUE_OMITTED = "<valor excluido omitido>"

MAX_PEM_BYTES = 1024 * 1024

MULTILINE_ATTRS = frozenset({
    "zimbraPrefMailSignature", "zimbraPrefMailSignatureHTML", "zimbraMailSieveScript", "zimbraMailOutgoingSieveScript",
})

MAX_MULTILINE_BYTES = 1024 * 1024

LDAP_BOUNDARIES = frozenset({
    "objectClass", "uid", "cn", "sn", "givenName", "displayName", "description",
    "mail", "userPassword", "dc", "ou", "o", "l", "st", "c", "telephoneNumber",
    "createTimestamp", "modifyTimestamp", "entryUUID", "entryCSN", "structuralObjectClass",
})

OBJECT_ID_RE = re.compile(r"^[0-9]{8}$")

ADDRESS_RE = re.compile(r"^[^\s@/:\\]+@[^\s@/:\\]+$")

NAME_RE = re.compile(r"^[^\s/:\\][^/:\\]{0,510}$")

HASH_RE = re.compile(r"^\{(SSHA|SHA|SSHA256|SHA256|SSHA512)\}[A-Za-z0-9+/=._-]{8,2048}$")


def valid_password_hash(value: str) -> bool:
    """Valida esquema seguro; SSHA512 exige base64 canónico, digest de 64 bytes y sal.

    Solo valida formato en memoria; no convierte, recalcula ni publica el valor.
    Los esquemas previos conservan sus reglas para reanudar trabajos compatibles.
    """
    match = HASH_RE.fullmatch(value)
    if not match:
        return False
    if match.group(1) != 'SSHA512':
        return True
    body = value[len('{SSHA512}'):]
    try:
        decoded = base64.b64decode(body, validate=True)
    except (ValueError, binascii.Error):
        return False
    return len(decoded) > 64 and base64.b64encode(decoded).decode('ascii') == body

class RestoreError(RuntimeError):
    """Error operacional que debe presentarse sin datos sensibles."""

class ParseError(RestoreError):
    """El export humano no cumple el subconjunto canónico soportado."""

DEFAULT_LOG_ROOT = Path("/opt/backup_tools/logs/restore")

MAX_EVENT_LOG_BYTES = 16 * 1024 * 1024

EVENT_LOG = None

EVENT_FIELDS = frozenset({"email", "pipeline_phase", "operation_id", "phase", "status", "object_id", "current", "total", "operation",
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
            if line_number == 1 and JVM_PERFDATA_LOCK_RE.fullmatch(line):
                continue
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
    if manifest['schema_version'] != '1.1' or not isinstance(manifest['counts'], dict) or not isinstance(manifest['integrity'], dict):
        raise RestoreError('MANIFEST.json no usa schema 1.1 o tipos admitidos.')
    protection = manifest.get('protection', {})
    if not isinstance(protection, dict) or type(protection.get('password_hashes_stored_plaintext', False)) is not bool:
        raise RestoreError('Declaración de protección no válida.')
    if manifest["backup_type"] != "zimbra-ose-logical-configuration":
        raise RestoreError("El manifest no corresponde a un backup lógico de configuración Zimbra.")
    if manifest["status"] != "complete":
        raise RestoreError("El manifest no declara un backup completo.")
    if not isinstance(manifest["scope"], dict) or manifest["scope"].get("mailbox_content") is not False:
        raise RestoreError("El alcance del manifest no es el esperado para V3.")
    if type(manifest['scope'].get('password_hashes', False)) is not bool:
        raise RestoreError('Declaración de hashes no válida.')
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

BATCH_PYTHON = Path("/usr/bin/python3")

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

HARD_DENY = {
    "objectClass", "entryUUID", "creatorsName", "modifiersName", "createTimestamp", "modifyTimestamp",
    "zimbraId", "zimbraAccountId", "zimbraMailAlias", "zimbraDomainAlias", "zimbraMailHost",
    "zimbraMailTransport", "zimbraHomeServer", "zimbraIsAdminAccount", "zimbraIsDelegatedAdminAccount",
    "userPassword", "zimbraPasswordHistory", "zimbraPasswordModifiedTime", "zimbraAuthTokenLifetime",
}

def allowed_attribute(scope: str, name: str) -> bool:
    """V2 no autoriza importaciones por prefijo; un scope de exclusión solo puede omitir."""
    return False

PASSWORD_POLICY_FIELDS = (
    "zimbraPasswordMinLength", "zimbraPasswordMaxLength", "zimbraPasswordMinUpperCaseChars",
    "zimbraPasswordMinLowerCaseChars", "zimbraPasswordMinNumericChars", "zimbraPasswordMinPunctuationChars",
    "zimbraPasswordMinAlphaChars", "zimbraPasswordMinDigitsOrPuncs",
    "zimbraPasswordAllowedChars", "zimbraPasswordAllowedPunctuationChars",
    "zimbraFeatureAllowUsernameInPassword", "zimbraPasswordBlockCommonEnabled",
)

TEMP_PUNCTUATION = "!@%+=_-."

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
