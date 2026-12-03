#!/usr/bin/env python3
# Programa: zimbra_mailbox_restore.py
# Versión: 1.8.0-rc2; componente independiente, sin activar en bundle
# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA
# País: Ecuador
# SPDX-License-Identifier: MPL-2.0
"""Motor v1.8.0-rc2 para backups Zimbra OSE/FOSS 2.0.0, 2.2.x y 2.3/2.4/2.5.

La herramienta falla de forma cerrada. La RC solo permite importar mensajes en
laboratorio para perfiles con evidencia parcial; el resto de componentes se
planifica como bloqueado hasta disponer de un adaptador y restore-test propios.
"""

from __future__ import print_function

import argparse
import restore_progress as progress
import base64
import contextlib
import datetime as dt
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import uuid
from pathlib import Path, PurePosixPath


TOOL_VERSION = "1.8.0-rc2"
COMPATIBLE_PLAN_VERSIONS = (
    "1.7.2-rc1", "1.7.4-rc1", "1.7.5-rc1", "1.7.6-rc1", "1.7.7-rc1", "1.8.0-rc1", TOOL_VERSION,
)
# Versiones de backup que registran days y corte UTC en RUN_CONFIG y en cada bundle.
V25_SOURCES = ("2.5.0-rc1", "2.5.1-rc1", "2.5.2-rc1", "2.5.3-rc1", "2.5.4")
DAYS_AWARE_SOURCES = V25_SOURCES + ("2.2.1-rc1", "2.3.0-rc1", "2.4.0-rc1")
PLAN_SCHEMA = "zimbra-mailbox-restore-plan-v1"
REPORT_SCHEMA = "zimbra-mailbox-restore-report-v1"
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,127}$")
ACCOUNT_RE = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")
COMPONENTS = ("contacts", "calendars", "tasks", "tags", "signatures", "filters")
BACKUP_COMPONENTS = ("messages", "contacts", "calendars", "tasks", "signatures", "filters", "tags")
INVENTORY_HEADER = ["id", "account", "domain", "mailbox_bytes", "status", "user_path_id"]
MAX_JSON = 16 * 1024 * 1024
MAX_TEXT = 64 * 1024 * 1024


class RestoreError(Exception):
    """Error controlado que bloquea una operación."""


def utc_now():
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def canonical_bytes(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


@progress.stage("sha256")
def sha256_file(path):
    digest = hashlib.sha256()
    total = path.stat().st_size
    processed = 0
    progress.update("inicio-hash", force=True, activity="sha256", bytes=0, total_bytes=total)
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
            processed += len(chunk)
            progress.update(bytes=processed, total_bytes=total, percent=round(100 * processed / total, 1) if total else 100)
    progress.update("fin-hash", force=True, bytes=processed, total_bytes=total, percent=100)
    return digest.hexdigest()


def require_regular_file(path, maximum=None):
    if path.is_symlink() or not path.is_file():
        raise RestoreError("No es un archivo regular permitido: {}".format(path))
    if maximum is not None and path.stat().st_size > maximum:
        raise RestoreError("El archivo excede el límite permitido: {}".format(path))


def read_json(path, maximum=MAX_JSON):
    require_regular_file(path, maximum)
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, UnicodeError, ValueError) as exc:
        raise RestoreError("JSON inválido en {}: {}".format(path, exc))
    if not isinstance(value, dict):
        raise RestoreError("Se esperaba un objeto JSON en {}".format(path))
    return value


def atomic_json(path, value):
    if path.is_symlink():
        raise RestoreError("La salida no puede ser un enlace simbólico")
    path = path.resolve()
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.parent / (".{}.{}.tmp".format(path.name, uuid.uuid4().hex))
    data = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    descriptor = os.open(str(temporary), flags, 0o600)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(temporary), str(path))
        os.chmod(str(path), 0o600)
    finally:
        if temporary.exists():
            temporary.unlink()


def append_jsonl(path, value):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if "previous_sha256" in value or "event_sha256" in value:
        raise RestoreError("El evento no puede definir campos de la cadena de integridad")
    previous = "0" * 64
    if path.exists():
        _, previous = parse_journal_events(path)
    event = dict(value)
    event["previous_sha256"] = previous
    event["event_sha256"] = sha256_bytes(canonical_bytes(event))
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(str(path), flags, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(canonical_bytes(event).decode("utf-8") + "\n")
        handle.flush()
        os.fsync(handle.fileno())


@contextlib.contextmanager
def exclusive_lock(path):
    if os.name != "posix":
        raise RestoreError("El bloqueo mutante solo está disponible en Linux")
    import fcntl
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(str(path), flags, 0o600)
    handle = os.fdopen(descriptor, "r+")
    try:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RestoreError("Existe otra ejecución usando el mismo journal")
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def safe_relative(value):
    if not value or "\\" in value or "\x00" in value:
        raise RestoreError("Ruta relativa insegura en catálogo")
    path = PurePosixPath(value)
    if path.is_absolute() or any(part in ("", ".", "..") for part in path.parts):
        raise RestoreError("Ruta relativa insegura: {}".format(value))
    return path


def parse_key_values(path):
    require_regular_file(path, MAX_TEXT)
    values = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for number, raw in enumerate(handle, 1):
            line = raw.rstrip("\r\n")
            if not line or line.startswith("#"):
                continue
            fields = line.split("\t")
            if len(fields) != 2 or not fields[0] or fields[0] in values:
                raise RestoreError("RUN_CONFIG.tsv inválido en línea {}".format(number))
            values[fields[0]] = fields[1]
    return values


def parse_inventory(path):
    require_regular_file(path, MAX_TEXT)
    rows = []
    seen_ids = set()
    seen_accounts = set()
    with path.open("r", encoding="utf-8", newline="") as handle:
        for number, raw in enumerate(handle, 1):
            fields = raw.rstrip("\r\n").split("\t")
            if number == 1:
                if fields != INVENTORY_HEADER:
                    raise RestoreError("Cabecera inesperada en inventario/cuentas.tsv")
                continue
            if fields == [""]:
                continue
            if len(fields) != len(INVENTORY_HEADER):
                raise RestoreError("Inventario inválido en línea {}".format(number))
            row = dict(zip(INVENTORY_HEADER, fields))
            account = validate_account(row["account"])
            if row["id"] in seen_ids or account in seen_accounts:
                raise RestoreError("ID o cuenta duplicada en el inventario")
            if row["domain"].lower() != account.rsplit("@", 1)[1]:
                raise RestoreError("Dominio inconsistente en la cuenta {}".format(row["id"]))
            if row["id"] != "{:08d}".format(len(rows) + 1):
                raise RestoreError("ID de inventario inválido")
            expected_path_id = base64.urlsafe_b64encode(account.rsplit("@", 1)[0].encode("utf-8")).decode("ascii").rstrip("=")
            if row["user_path_id"] != expected_path_id:
                raise RestoreError("user_path_id inválido")
            if not re.match(r"^-?[0-9]+$", row["mailbox_bytes"] or "") or not re.match(r"^[A-Za-z0-9_-]{1,64}$", row["status"]):
                raise RestoreError("Metadatos de cuenta inválidos en el inventario")
            row["account"] = account
            seen_ids.add(row["id"])
            seen_accounts.add(account)
            rows.append(row)
    if not rows:
        raise RestoreError("El inventario no contiene cuentas")
    return rows


@progress.stage("integridad-catalogo")
def parse_checksums(root, verify_files=True, verify_paths=None):
    path = root / "SHA256SUMS"
    require_regular_file(path, MAX_TEXT)
    catalog = {}
    with path.open("r", encoding="utf-8", newline="") as handle:
        for number, raw in enumerate(handle, 1):
            line = raw.rstrip("\r\n")
            if not line:
                continue
            match = re.match(r"^([0-9a-fA-F]{64})[ \t]+\*?(.+)$", line)
            if not match:
                raise RestoreError("SHA256SUMS inválido en línea {}".format(number))
            relative = safe_relative(match.group(2)).as_posix()
            if relative in catalog or relative == "SHA256SUMS":
                raise RestoreError("Ruta duplicada o autorreferenciada en SHA256SUMS")
            catalog[relative] = match.group(1).lower()
    if not catalog:
        raise RestoreError("SHA256SUMS está vacío")
    for relative, expected in catalog.items():
        if verify_paths is not None and relative not in verify_paths:
            continue
        candidate = root.joinpath(*PurePosixPath(relative).parts)
        try:
            candidate.resolve().relative_to(root)
        except ValueError:
            raise RestoreError("Ruta fuera del respaldo: {}".format(relative))
        require_regular_file(candidate)
        if verify_files and sha256_file(candidate) != expected:
            raise RestoreError("Checksum incorrecto: {}".format(relative))
    return catalog


def validate_account(value):
    if not isinstance(value, str) or len(value) > 320 or not ACCOUNT_RE.match(value):
        raise RestoreError("Cuenta de correo inválida")
    local, domain = value.rsplit("@", 1)
    labels = domain.split(".")
    if (len(labels) < 2 or any(not re.match(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$", label)
                               for label in labels)):
        raise RestoreError("Cuenta de correo inválida")
    return local + "@" + domain.lower()


def validate_backup_id(value):
    if value.lower() == "latest" or not ID_RE.match(value):
        raise RestoreError("source_backup_id inválido; se exige un ID exacto")
    return value


def manifest_backup_id(manifest):
    direct = manifest.get("backup_id")
    nested = manifest.get("source_and_scope", {})
    nested_id = nested.get("backup_id") if isinstance(nested, dict) else None
    if direct and nested_id and direct != nested_id:
        raise RestoreError("MANIFEST.json contiene IDs de respaldo contradictorios")
    return direct or nested_id


def state_is_ok(path):
    require_regular_file(path, 1024 * 1024)
    first = path.read_text(encoding="utf-8").splitlines()[0].split("\t")[0].lower()
    return first == "ok"


def safe_tar_members(archive):
    seen = set()
    for member in archive.getmembers():
        if member.name in (".", "./") and member.isdir():
            continue
        path = safe_relative(member.name)
        if path.as_posix() in seen:
            raise RestoreError("El bundle contiene una ruta duplicada: {}".format(path))
        seen.add(path.as_posix())
        if member.issym() or member.islnk() or member.isdev():
            raise RestoreError("El bundle contiene un enlace o dispositivo: {}".format(path))
        if not (member.isfile() or member.isdir()):
            raise RestoreError("Tipo de entrada no permitido en bundle: {}".format(path))


def read_bundle_metadata(bundle_path, verify_internal_checksums=True):
    require_regular_file(bundle_path)
    try:
        with tarfile.open(str(bundle_path), "r:gz") as archive:
            safe_tar_members(archive)
            names = {safe_relative(member.name).as_posix(): member for member in archive.getmembers() if member.isfile()}
            member = names.get("COMPONENTS.json")
            if member is None or not member.isfile() or member.size > MAX_JSON:
                raise RestoreError("El bundle no contiene COMPONENTS.json válido")
            extracted = archive.extractfile(member)
            if extracted is None:
                raise RestoreError("COMPONENTS.json no es legible")
            metadata = json.loads(extracted.read().decode("utf-8"))
    except RestoreError:
        raise
    except (tarfile.TarError, OSError, UnicodeError, ValueError) as exc:
        raise RestoreError("Bundle TGZ inválido: {}".format(exc))
    selected = metadata.get("components")
    if (metadata.get("schema_version") != "1" or metadata.get("artifact_format") != "account-bundle-v1"
            or metadata.get("capture_status") != "complete" or not isinstance(selected, list) or not selected
            or len(selected) != len(set(selected)) or selected != [item for item in BACKUP_COMPONENTS if item in selected]):
        raise RestoreError("Bundle incompleto o con formato no soportado")
    records = metadata.get("artifacts")
    if not isinstance(records, list) or not records:
        raise RestoreError("Inventario interno del bundle inválido")
    listed = set()
    represented = set()
    try:
        with tarfile.open(str(bundle_path), "r:gz") as archive:
            safe_tar_members(archive)
            regular = {safe_relative(member.name).as_posix(): member for member in archive.getmembers() if member.isfile()}
            for record in records:
                if not isinstance(record, dict):
                    raise RestoreError("Registro interno de artefacto inválido")
                name = safe_relative(str(record.get("path", ""))).as_posix()
                member = regular.get(name)
                size = record.get("size")
                expected = record.get("sha256")
                component = record.get("component")
                if (name in listed or member is None or type(size) is not int or size < 0 or member.size != size
                        or not isinstance(expected, str) or not re.match(r"^[a-f0-9]{64}$", expected)
                        or component not in BACKUP_COMPONENTS + ("inventory",)):
                    raise RestoreError("Registro interno de artefacto inválido")
                source = archive.extractfile(member)
                if source is None:
                    raise RestoreError("Artefacto interno ilegible")
                if verify_internal_checksums:
                    digest = hashlib.sha256()
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(block)
                    if digest.hexdigest() != expected:
                        raise RestoreError("Checksum interno del bundle incorrecto")
                listed.add(name)
                represented.add(component)
            if set(regular) != listed | {"COMPONENTS.json"}:
                raise RestoreError("El bundle contiene archivos no inventariados")
    except RestoreError:
        raise
    except (tarfile.TarError, OSError) as exc:
        raise RestoreError("No se pudo validar el inventario interno: {}".format(exc))
    if "inventory" not in represented or any(item not in represented for item in selected):
        raise RestoreError("Los componentes declarados no están completamente representados")
    return metadata


def verify_sidecar(path, expected_sha256=None):
    require_regular_file(path)
    sidecar = Path(str(path) + ".sha256")
    require_regular_file(sidecar, 4096)
    match = re.match(r"^([0-9a-fA-F]{64})(?:[ \t]+\*?.*)?$", sidecar.read_text(encoding="utf-8").strip())
    digest = match.group(1).lower() if match else ""
    if (not match or (expected_sha256 and digest != expected_sha256)
            or sha256_file(path) != digest):
        raise RestoreError("Checksum lateral incorrecto para {}".format(path.name))


def validate_v25_contract(root, manifest, config, recover_ok_accounts=False):
    """Valida contrato global 2.5.x; lee RUN_STATE y rechaza contradicciones.

    Entradas: raíz Path, manifest/config dict de la copia privada del conjunto.
    Salida: ninguna; RestoreError bloquea conjuntos parciales o inconsistentes.
    No altera archivos ni deduce la versión del motor de reanudación.
    """
    if str(manifest.get("schema_version")) != "3":
        raise RestoreError("Backup 2.5.x requiere manifest schema 3")
    if manifest.get("tool_version") != config.get("tool_version"):
        raise RestoreError("Versiones registradas contradictorias entre manifest y configuración")
    if manifest.get("source_and_scope") != config:
        raise RestoreError("source_and_scope no coincide con RUN_CONFIG.tsv")
    if recover_ok_accounts:
        import partial_recovery
        partial_recovery.validate_global(sys.modules[__name__], root, manifest)
        return
    state = root / "RUN_STATE"
    require_regular_file(state, 1024)
    if state.read_text(encoding="utf-8").strip() != "complete":
        raise RestoreError("RUN_STATE debe ser complete para backup 2.5.x")
    if (manifest.get("capture_status") != "complete"
            or type(manifest.get("accounts")) is not int or manifest["accounts"] < 1
            or type(manifest.get("successful")) is not int
            or manifest["successful"] != manifest["accounts"]
            or type(manifest.get("pending")) is not int or manifest["pending"] != 0):
        raise RestoreError("Backup 2.5.x incompleto o con conteos inválidos")


def account_artifact_path(row, config):
    """Deriva ruta relativa del bundle desde inventario validado; sin acceso a disco."""
    suffix = ".gpg" if config.get("protection") == "gpg" else ""
    return "dominios/{}/usuarios/{}/cuenta.tgz{}".format(row["domain"], row["user_path_id"], suffix)


def mapped_inspection_sources(mapped_only, account_map_file):
    """Resuelve alcance explícito antes de inspeccionar; devuelve orígenes o None."""
    if not mapped_only:
        return None
    if not account_map_file:
        raise RestoreError("--mapped-only exige --account-map-file")
    rows, _ = parse_account_map_file(account_map_file)
    return [row["account"] for row in rows]


@progress.stage("inspeccion-respaldo")
def inspect_backup(backup_dir, source_backup_id, verify_bundles=True, verify_artifact_integrity=True,
                   selected_accounts=None, recover_ok_accounts=False, before_artifacts=None,
                   metadata_only=False):
    """Inspecciona el respaldo; las fases con plan pueden revalidar solo sus metadatos."""
    expected_id = validate_backup_id(source_backup_id)
    raw_root = Path(backup_dir)
    if raw_root.is_symlink():
        raise RestoreError("El directorio del respaldo no puede ser un enlace simbólico")
    root = raw_root.resolve()
    if not root.is_dir():
        raise RestoreError("El directorio del respaldo no es válido")
    if root.name != expected_id:
        raise RestoreError("source_backup_id no coincide con el RUN_ID del directorio")
    manifest_path = root / "MANIFEST.json"
    manifest = read_json(manifest_path)
    config = parse_key_values(root / "RUN_CONFIG.tsv")
    schema_version = str(manifest.get("schema_version"))
    source_tool_version = manifest.get("tool_version")
    legacy_v2 = schema_version == "2" and source_tool_version == "2.0.0"
    if schema_version not in ("2", "3"):
        raise RestoreError("Versión de MANIFEST.json no soportada")
    found_ids = [manifest_backup_id(manifest), config.get("backup_id")]
    if any(value != expected_id for value in found_ids):
        raise RestoreError("source_backup_id no coincide con MANIFEST.json y RUN_CONFIG.tsv")
    if legacy_v2:
        manifest_config = manifest.get("source_and_scope", {})
        if not isinstance(manifest_config, dict):
            raise RestoreError("MANIFEST.json 2.0.0 no contiene source_and_scope válido")
        for key in ("backup_id", "source_profile", "source_version", "scope", "domain_filter", "protection"):
            if manifest_config.get(key) != config.get(key):
                raise RestoreError("RUN_CONFIG.tsv no coincide con MANIFEST.json en {}".format(key))
        config["tool_version"] = source_tool_version
        config["artifact_format"] = "legacy-rest-tgz-v2.0.0"
        config["components"] = "messages"
    elif config.get("artifact_format") != "account-bundle-v1":
        raise RestoreError("Formato de artefacto no soportado")
    else:
        source_tool_version = config.get("tool_version")
    if source_tool_version in V25_SOURCES:
        if not verify_bundles or not verify_artifact_integrity:
            raise RestoreError("Backup 2.5.x exige validación estricta; no admite bypass de integridad")
        validate_v25_contract(root, manifest, config, recover_ok_accounts)
    if recover_ok_accounts and (source_tool_version not in V25_SOURCES or selected_accounts is not None):
        raise RestoreError("--recover-ok-accounts exige 2.5.x y no admite --mapped-only")
    if selected_accounts is not None:
        if source_tool_version not in V25_SOURCES or not verify_bundles or not verify_artifact_integrity:
            raise RestoreError("La copia parcial exige backup 2.5.x y validación estricta")
        selected_accounts = [validate_account(account) for account in selected_accounts]
        if not selected_accounts or len(set(selected_accounts)) != len(selected_accounts):
            raise RestoreError("La selección parcial está vacía o contiene duplicados")
    source_scope = config.get("scope")
    if (source_tool_version not in (("2.0.0",) if legacy_v2 else ("2.2.0-rc1",) + DAYS_AWARE_SOURCES)
            or source_scope not in ("full", "last365", "days")
            or (legacy_v2 and (source_scope != "full" or config.get("protection") != "plain"))
            or (source_tool_version == "2.2.0-rc1" and source_scope == "days")
            or config.get("protection") not in ("plain", "gpg") or not config.get("source_profile")
            or not config.get("source_version")):
        raise RestoreError("RUN_CONFIG.tsv no pertenece a un formato de backup 2.0.0/2.2/2.3 admitido")
    source_days = config.get("days", "")
    cutoff_ms = config.get("cut_off_epoch_ms", "")
    cutoff_utc = config.get("cut_off_utc", "")
    if source_scope in ("last365", "days"):
        expected_days = "365" if source_scope == "last365" else source_days
        if (source_tool_version == "2.2.0-rc1" and source_scope == "last365"):
            expected_days = "365"
        cutoff_required = source_tool_version in DAYS_AWARE_SOURCES or source_scope == "days"
        if (not re.fullmatch(r"[1-9][0-9]{0,3}", expected_days or "")
                or int(expected_days) > 3650
                or (cutoff_required and not re.fullmatch(r"[0-9]{13}", cutoff_ms))
                or (cutoff_ms and not re.fullmatch(r"[0-9]{13}", cutoff_ms))
                or not cutoff_utc):
            raise RestoreError("RUN_CONFIG.tsv no conserva un alcance temporal válido")
        if source_scope == "last365" and expected_days != "365":
            raise RestoreError("El alcance last365 debe conservar 365 días")
        if source_tool_version in DAYS_AWARE_SOURCES and source_scope == "last365" and source_days != "365":
            raise RestoreError("El backup {} last365 debe declarar days=365".format(source_tool_version))
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", cutoff_utc):
            raise RestoreError("cut_off_utc no tiene formato UTC válido")
        try:
            expected_cutoff = dt.datetime.fromisoformat(cutoff_utc.replace("Z", "+00:00"))
            if cutoff_ms and dt.datetime.fromtimestamp(int(cutoff_ms) // 1000, dt.timezone.utc) != expected_cutoff:
                raise RestoreError("cut_off_utc no coincide con cut_off_epoch_ms")
        except (OverflowError, OSError, ValueError):
            raise RestoreError("Corte temporal fuera de rango")
    elif source_days or cutoff_ms or cutoff_utc:
        raise RestoreError("Un respaldo full no debe declarar corte temporal")
    declared_components = config.get("components", "").split(",")
    if (not declared_components or len(declared_components) != len(set(declared_components))
            or declared_components != [item for item in BACKUP_COMPONENTS if item in declared_components]):
        raise RestoreError("Lista de componentes inválida en RUN_CONFIG.tsv")
    checksum_catalog = root / "SHA256SUMS"
    checksum_catalog_present = checksum_catalog.exists() or checksum_catalog.is_symlink()
    if checksum_catalog_present:
        require_regular_file(checksum_catalog, MAX_TEXT)
    if not checksum_catalog_present and not legacy_v2:
        raise RestoreError("Falta SHA256SUMS; es obligatorio para backups 2.2.x y 2.3.x")
    accounts = parse_inventory(root / "inventario" / "cuentas.tsv")
    if (type(manifest.get("accounts")) is int and manifest["accounts"] != len(accounts)):
        raise RestoreError("El conteo de cuentas del manifest no coincide")
    if manifest.get("capture_status") not in ("complete", "partial"):
        raise RestoreError("Estado de captura del manifest no soportado")
    if before_artifacts is not None:
        before_artifacts(config, manifest, accounts)
    if metadata_only:
        verify_bundles = verify_artifact_integrity = False
    verify_paths = None
    recovery_records = {}
    if recover_ok_accounts:
        import partial_recovery
        recovery_records = partial_recovery.classify(sys.modules[__name__], root, manifest, accounts)
        catalog = parse_checksums(root, verify_files=False, verify_paths=set())
        verify_paths = partial_recovery.verification_paths(catalog, recovery_records, accounts)
    if selected_accounts is not None:
        known = {row["account"] for row in accounts}
        if not set(selected_accounts).issubset(known):
            raise RestoreError("Un origen del mapeo no existe en el inventario original")
        verify_paths = {"MANIFEST.json", "RUN_CONFIG.tsv", "RUN_STATE", "inventario/cuentas.tsv"}
        for row in accounts:
            if row["account"] not in selected_accounts:
                continue
            relative = account_artifact_path(row, config)
            verify_paths.update((relative, relative + ".sha256",
                                 "estado/cuentas/{}.tsv".format(row["id"]),
                                 "estado/cuentas/{}.ok".format(row["id"])))
    checksums = (parse_checksums(root, verify_files=verify_artifact_integrity, verify_paths=verify_paths)
                 if checksum_catalog_present else {})
    if checksum_catalog_present:
        for required in ("MANIFEST.json", "RUN_CONFIG.tsv", "inventario/cuentas.tsv"):
            if required not in checksums:
                raise RestoreError("SHA256SUMS no protege {}".format(required))
    account_status = {}
    for position, row in enumerate(accounts, 1):
        progress.update("cuenta", force=True, activity="estructura-cuentas", current=position, total=len(accounts))
        if recover_ok_accounts and recovery_records[row["id"]]["state"] != "ok":
            account_status[row["id"]] = {"ok": False, "verification_status": "excluded-incomplete",
                                       "reason": recovery_records[row["id"]]["reason"]}
            continue
        if selected_accounts is not None and row["account"] not in selected_accounts:
            account_status[row["id"]] = {"ok": False, "verification_status": "not-verified"}
            continue
        state_path = root / "estado" / "cuentas" / (row["id"] + ".tsv")
        marker_path = root / "estado" / "cuentas" / (row["id"] + ".ok")
        if selected_accounts is not None:
            relative = account_artifact_path(row, config)
            for candidate in (state_path, marker_path, root / relative, root / (relative + ".sha256")):
                try:
                    candidate.resolve().relative_to(root)
                except ValueError:
                    raise RestoreError("Archivo seleccionado fuera de la raíz del respaldo")
                require_regular_file(candidate)
        marker_ok = (marker_path.is_file() and not marker_path.is_symlink())
        if marker_ok and legacy_v2:
            require_regular_file(marker_path, 1024)
            marker_ok = marker_path.read_text(encoding="utf-8").strip() == "verified-structurally"
        ok = state_path.exists() and marker_ok and state_is_ok(state_path)
        artifact_name = "mensajes.tgz" if legacy_v2 else "cuenta.tgz"
        artifact_rel = "dominios/{}/usuarios/{}/{}".format(row["domain"], row["user_path_id"], artifact_name)
        artifact = root.joinpath(*PurePosixPath(artifact_rel).parts)
        if config.get("protection") == "gpg":
            artifact = Path(str(artifact) + ".gpg")
            artifact_rel += ".gpg"
        artifact_ok = artifact.is_file() and not artifact.is_symlink()
        if ok and not artifact_ok:
            raise RestoreError("Cuenta marcada OK sin artefacto: {}".format(row["id"]))
        if artifact_ok and (checksum_catalog_present or ok):
            sidecar = Path(str(artifact) + ".sha256")
            require_regular_file(sidecar, 4096)
            sidecar_match = re.match(r"^([0-9a-fA-F]{64})(?:[ \t]+\*?.*)?$",
                                     sidecar.read_text(encoding="utf-8").strip())
            if not sidecar_match:
                raise RestoreError("Sidecar SHA-256 inválido para cuenta ID {}".format(row["id"]))
            sidecar_sha256 = sidecar_match.group(1).lower()
            if checksum_catalog_present:
                if artifact_rel not in checksums:
                    raise RestoreError("SHA256SUMS no protege el artefacto {}".format(row["id"]))
                if sidecar_sha256 != checksums[artifact_rel]:
                    raise RestoreError("El sidecar no coincide con SHA256SUMS para cuenta ID {}".format(row["id"]))
            else:
                checksums[artifact_rel] = sidecar_sha256
                if verify_artifact_integrity and ok:
                    verify_sidecar(artifact, sidecar_sha256)
            if verify_bundles and config.get("protection") != "gpg" and not legacy_v2:
                metadata = read_bundle_metadata(artifact)
                metadata_days = metadata.get("days", "")
                expected_days = (int(source_days) if source_scope == "days" else 365) \
                    if source_scope in ("days", "last365") and source_tool_version in DAYS_AWARE_SOURCES else None
                if (metadata.get("tool_version") != source_tool_version
                        or metadata.get("scope") != source_scope
                        or metadata.get("components") != declared_components
                        or (expected_days is not None and metadata_days != expected_days)
                        or ((metadata.get("cutoff_epoch_ms", "") or cutoff_ms)
                            and metadata.get("cutoff_epoch_ms", "") != cutoff_ms)):
                    raise RestoreError("El bundle no coincide con el alcance declarado: {}".format(row["id"]))
        account_status[row["id"]] = {"ok": bool(ok and artifact_ok), "artifact": artifact_rel}
    successful = sum(1 for item in account_status.values() if item["ok"])
    if (selected_accounts is None and type(manifest.get("successful")) is int and manifest["successful"] != successful):
        raise RestoreError("El conteo de cuentas recuperables del manifest no coincide")
    expected_successful = len(accounts) if selected_accounts is None else len(selected_accounts)
    if source_tool_version in V25_SOURCES and not recover_ok_accounts and successful != expected_successful:
        raise RestoreError("El conjunto 2.5.x contiene cuentas sin estado completo")
    authenticity = manifest.get("authenticity", manifest.get("verification", {}).get("authenticity", "not-signed"))
    return {
        "root": str(root),
        "recover_ok_accounts": recover_ok_accounts,
        "recovery_records": recovery_records,
        "recovery_snapshot_sha256": sha256_bytes(canonical_bytes({"records": recovery_records,
             "run_state": (root / "RUN_STATE").read_text(encoding="utf-8")})) if recover_ok_accounts else None,
        "backup_id": expected_id,
        "manifest_sha256": sha256_file(manifest_path),
        "manifest": manifest,
        "config": config,
        "accounts": accounts,
        "account_status": account_status,
        "authenticity": authenticity,
        "authenticity_verified": False,
        "checksum_entries": len(checksums),
        "verified_checksum_entries": (0 if not verify_artifact_integrity else
            len(checksums) if verify_paths is None else len(set(checksums).intersection(verify_paths))),
        "validation_coverage": "ok-accounts-only" if recover_ok_accounts else "full" if selected_accounts is None else "mapped-only",
        "inspected_source_accounts": selected_accounts,
        "verified_account_count": successful,
        "unverified_account_count": len(accounts) - successful if recover_ok_accounts else 0 if selected_accounts is None else len(accounts) - len(selected_accounts),
        "artifact_checksums": checksums,
        "legacy_backup": legacy_v2,
        "inventory_sha256": sha256_file(root / "inventario" / "cuentas.tsv"),
        "run_config_sha256": sha256_file(root / "RUN_CONFIG.tsv"),
        "checksum_catalog_present": checksum_catalog_present,
        "sha256sums_sha256": sha256_file(checksum_catalog) if checksum_catalog_present else None,
    }


def inspect_plan_backup(plan):
    """Compara metadatos, cobertura y digests declarados con la evidencia del plan."""
    mode = plan.get("source", {}).get("validation_mode", "strict")
    if mode not in ("strict", "trust-prevalidated"):
        raise RestoreError("Modo de validación del plan no admitido")
    trusted = mode == "trust-prevalidated"
    source = plan["source"]
    coverage = source.get("validation_coverage", "full")
    if coverage not in ("full", "mapped-only", "ok-accounts-only"):
        raise RestoreError("Cobertura de inspección del plan desconocida")
    if (coverage == "ok-accounts-only") != bool(source.get("recover_ok_accounts")):
        raise RestoreError("Política de recuperación no coincide con cobertura del plan")
    selected = source.get("inspected_source_accounts") if coverage == "mapped-only" else None
    if coverage == "mapped-only":
        if not isinstance(selected, list) or not selected or trusted:
            raise RestoreError("Alcance parcial del plan inválido")
        if (plan.get("selector", {}).get("kind") != "account-map-file"
                or set(selected) != {row["account"] for row in plan["accounts"]}):
            raise RestoreError("El plan amplía o cambia las cuentas inspeccionadas")
    backup = inspect_backup(source["backup_root"], source["backup_id"],
                            verify_bundles=not trusted, verify_artifact_integrity=not trusted,
                            selected_accounts=selected, recover_ok_accounts=source.get("recover_ok_accounts", False),
                            metadata_only=True)
    if (backup.get("recovery_snapshot_sha256") != source.get("recovery_snapshot_sha256")
            or backup["manifest_sha256"] != source["manifest_sha256"]
            or backup["inventory_sha256"] != source.get("inventory_sha256")
            or backup["run_config_sha256"] != source.get("run_config_sha256")
            or backup["checksum_catalog_present"] != source.get("checksum_catalog_present")
            or backup["sha256sums_sha256"] != source.get("sha256sums_sha256")):
        raise RestoreError("Los metadatos o checksums del backup cambiaron desde el plan")
    if not trusted:
        for action in plan["actions"]:
            if action["status"] == "pending" and (
                    not action.get("expected_sha256") or
                    backup["artifact_checksums"].get(action["artifact"]) != action["expected_sha256"]):
                raise RestoreError("El SHA-256 declarado de un artefacto no coincide con el plan")
    return backup


def parse_os_release(path=Path("/etc/os-release")):
    # Ubuntu normalmente publica /etc/os-release como enlace a
    # /usr/lib/os-release. Aceptar solo ese destino de sistema conocido.
    path = Path(path)
    if path.is_symlink():
        if path != Path("/etc/os-release"):
            raise RestoreError("Solo se permite el enlace simbólico estándar /etc/os-release")
        try:
            resolved = path.resolve(strict=True)
        except OSError as exc:
            raise RestoreError("No se pudo resolver /etc/os-release: {}".format(exc))
        if resolved != Path("/usr/lib/os-release"):
            raise RestoreError("El enlace /etc/os-release no apunta al archivo de sistema esperado")
        path = resolved
    require_regular_file(path, 1024 * 1024)
    values = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw or raw.startswith("#") or "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        if re.match(r"^[A-Z0-9_]+$", key):
            values[key] = value.strip().strip('"')
    return values


def run_command(arguments, timeout=60, input_text=None):
    try:
        return subprocess.run(arguments, input=input_text, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, timeout=timeout, check=False, shell=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RestoreError("No fue posible ejecutar {}: {}".format(arguments[0], exc))


def zimbra_command(binary, *arguments):
    if os.name != "posix":
        raise RestoreError("Los comandos Zimbra solo pueden ejecutarse en Linux")
    import pwd
    effective_user = pwd.getpwuid(os.geteuid()).pw_name
    if effective_user == "root":
        return ["/usr/sbin/runuser", "-u", "zimbra", "--", binary] + list(arguments)
    if effective_user == "zimbra":
        return [binary] + list(arguments)
    raise RestoreError("Ejecute la detección como root o como el usuario zimbra")


@progress.stage("descubrimiento-destino")
def detect_target_profile():
    if os.name != "posix":
        raise RestoreError("La detección del destino solo puede ejecutarse en el host Linux de Zimbra")
    release = parse_os_release()
    version = run_command(zimbra_command("/opt/zimbra/bin/zmcontrol", "-v"))
    host = run_command(zimbra_command("/opt/zimbra/bin/zmhostname"))
    servers = run_command(zimbra_command("/opt/zimbra/bin/zmprov", "-l", "gas"))
    if version.returncode != 0 or host.returncode != 0 or servers.returncode != 0:
        raise RestoreError("No se pudo detectar la versión o el hostname de Zimbra")
    hostname = host.stdout.strip().lower()
    services = run_command(zimbra_command("/opt/zimbra/bin/zmprov", "-l", "gs", hostname, "zimbraServiceEnabled"))
    if services.returncode != 0:
        raise RestoreError("No se pudieron detectar los roles del nodo Zimbra")
    server_names = {line.strip().lower() for line in servers.stdout.splitlines() if line.strip()}
    enabled = {line.split(":", 1)[1].strip().lower() for line in services.stdout.splitlines()
               if line.lower().startswith("zimbraserviceenabled:")}
    profile = {
        "os_id": release.get("ID", "").lower(),
        "os_version_id": release.get("VERSION_ID", ""),
        "architecture": platform.machine().lower(),
        "zimbra_version": version.stdout.strip(),
        "hostname": hostname,
        "topology": "single-node" if len(server_names) == 1 else "multi-node",
        "role": "mailbox" if "mailbox" in enabled else "non-mailbox",
    }
    profile["profile_sha256"] = sha256_bytes(canonical_bytes(profile))
    return profile


def load_compatibility(path):
    path = Path(path)
    if not path.exists():
        raise RestoreError(
            "No se encontró la matriz de compatibilidad: {}. Instálela junto al programa "
            "como mailbox-compatibility-v1.json o indique --compatibility RUTA".format(path))
    data = read_json(Path(path))
    if data.get("schema_version") != "1" or not isinstance(data.get("records"), list):
        raise RestoreError("Matriz de compatibilidad inválida")
    return data


def match_compatibility(backup, target, matrix, allow_experimental=False):
    source_profile = backup["config"].get("source_profile", "")
    source_version = backup["config"].get("source_version", "")
    for record in matrix["records"]:
        try:
            match = (
                (record.get("status") == "approved-partial"
                 or (allow_experimental and record.get("status") == "experimental-lab-only"))
                and record.get("source_profile_id") == source_profile
                and re.search(record["source_version_regex"], source_version, re.IGNORECASE)
                and re.search(record["target_version_regex"], target["zimbra_version"], re.IGNORECASE)
                and (not record.get("target_os_id") or target["os_id"] == record["target_os_id"])
                and (not record.get("target_os_version_id")
                     or target["os_version_id"] == record["target_os_version_id"])
                and target["architecture"] in record["target_architectures"]
                and target["topology"] == record["topology"]
                and target["role"] == record["role"]
            )
        except (KeyError, re.error):
            raise RestoreError("Registro de compatibilidad mal formado")
        if match:
            return record
    raise RestoreError("No existe una fila de compatibilidad exacta y admisible")


def parse_accounts_file(path):
    path = Path(path)
    require_regular_file(path, 4 * 1024 * 1024)
    rows = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        lines = handle.read().splitlines()
    tsv_mode = bool(lines and lines[0].split("\t") == ["order", "account"])
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#") or (tsv_mode and number == 1):
            continue
        if tsv_mode:
            fields = line.split("\t")
            if len(fields) != 2 or fields[0] != str(len(rows) + 1):
                raise RestoreError("Orden TSV inválido en línea {}".format(number))
            line = fields[1]
        elif "\t" in line:
            raise RestoreError("Use una dirección de correo por línea en el archivo de cuentas")
        rows.append(validate_account(line))
    if not rows or len(rows) != len(set(rows)):
        raise RestoreError("El archivo de cuentas está vacío o contiene duplicados")
    return rows, sha256_file(path)


def destination_account(row):
    """Devuelve destino validado de una fila; sin mapeo conserva la identidad."""
    return validate_account(row.get("target_account", row["account"]))


def validate_account_mapping(rows):
    """Valida identidades y unicidad de orígenes/destinos; falla sin efectos."""
    sources, targets = set(), set()
    for row in rows:
        source = validate_account(row["account"]).lower()
        target = destination_account(row).lower()
        if source in sources or target in targets:
            raise RestoreError("Origen o destino repetido en el mapeo de cuentas")
        sources.add(source)
        targets.add(target)
    if not sources:
        raise RestoreError("El mapeo de cuentas está vacío")


def parse_account_map_file(path):
    """Lee UTF-8 privado (máximo 4 MiB): origen destino por línea.

    Acepta espacios o TAB, cabecera opcional origen destino, blancos y #.
    Devuelve filas account/target_account y SHA-256; rechaza ambigüedades.
    Solo lee el archivo; no consulta ni modifica Zimbra.
    """
    path = Path(path)
    require_regular_file(path, 4 * 1024 * 1024)
    try:
        content = path.read_bytes()
        lines = content.decode("utf-8-sig").splitlines()
    except (OSError, UnicodeError):
        raise RestoreError("No se pudo leer el mapeo como UTF-8")
    rows = []
    header_seen = False
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        fields = raw.split("\t") if "\t" in raw else line.split()
        fields = [field.strip() for field in fields]
        if fields == ["origen", "destino"] and not rows and not header_seen:
            header_seen = True
            continue
        if len(fields) != 2 or not all(fields):
            raise RestoreError("Mapeo inválido en línea {}; use origen destino".format(number))
        rows.append({"account": validate_account(fields[0]), "target_account": validate_account(fields[1])})
    validate_account_mapping(rows)
    return rows, sha256_bytes(content)


def select_inventory_accounts(accounts, account=None, domain=None, accounts_file=None, account_map_file=None):
    """Resuelve un selector en el inventario, sin afirmar que las cuentas son recuperables."""
    if sum(value is not None for value in (account, domain, accounts_file, account_map_file)) != 1:
        raise RestoreError("Se exige exactamente un selector: cuenta, dominio o archivo")
    by_account = {row["account"]: row for row in accounts}
    selection_hash = None
    destinations = {}
    if account is not None:
        names = [validate_account(account)]
        selector = {"kind": "account", "value": names[0]}
    elif domain is not None:
        clean_domain = validate_account("x@" + domain).rsplit("@", 1)[1]
        names = [row["account"] for row in accounts if row["domain"] == clean_domain]
        selector = {"kind": "domain", "value": clean_domain}
        if not names:
            raise RestoreError("El dominio no tiene cuentas en el respaldo")
    elif account_map_file is not None:
        mapping, selection_hash = parse_account_map_file(account_map_file)
        names = [row["account"] for row in mapping]
        destinations = {row["account"]: row["target_account"] for row in mapping}
        selector = {"kind": "account-map-file", "sha256": selection_hash}
    else:
        names, selection_hash = parse_accounts_file(accounts_file)
        selector = {"kind": "accounts-file", "sha256": selection_hash}
    selected = []
    for name in names:
        if name not in by_account:
            raise RestoreError("Una cuenta seleccionada no existe en el respaldo")
        row = dict(by_account[name])
        if destinations:
            row["target_account"] = destinations[name]
        selected.append(row)
    return selected, selector


def select_accounts(backup, account=None, domain=None, accounts_file=None, account_map_file=None):
    """Aplica la selección al respaldo verificado y conserva las reglas de recuperación parcial."""
    candidates, selector = select_inventory_accounts(backup["accounts"], account, domain, accounts_file, account_map_file)
    if backup.get("validation_coverage") == "mapped-only":
        if account_map_file is None or {row["account"] for row in candidates} != set(backup["inspected_source_accounts"]):
            raise RestoreError("La selección no coincide con las cuentas inspeccionadas")
    selected = []
    for row in candidates:
        if not backup["account_status"][row["id"]]["ok"]:
            if backup.get("recover_ok_accounts"):
                continue
            raise RestoreError("Una cuenta seleccionada no tiene estado recuperable: {}".format(row["id"]))
        row["artifact"] = backup["account_status"][row["id"]]["artifact"]
        selected.append(row)
    if not selected:
        raise RestoreError("Ninguna cuenta seleccionada tiene backup OK; consulte el informe inspect")
    return selected, selector


def normalize_components(value):
    if value == "none":
        return []
    if value == "all":
        return list(COMPONENTS)
    result = [item.strip().lower() for item in value.split(",") if item.strip()]
    if not result or len(result) != len(set(result)) or any(item not in COMPONENTS for item in result):
        raise RestoreError("Lista de componentes inválida")
    return result


def completed_at(manifest):
    for key in ("completed_at_utc", "completed_at"):
        if manifest.get(key):
            return manifest[key]
    lifecycle = manifest.get("lifecycle", {})
    if isinstance(lifecycle, dict) and lifecycle.get("completed_at_utc"):
        return lifecycle["completed_at_utc"]
    return None


def validate_plan_policy(compatibility, environment, experimental_migration_lab,
                         authenticity_verified, accept_unsigned_lab):
    """Aplica los requisitos de entorno, perfil experimental y autenticidad del plan."""
    if environment != "lab" or compatibility.get("environment") != "lab":
        raise RestoreError("La RC solo admite ejecución mutante en laboratorio")
    if compatibility.get("migration_mode") == "cross-major-experimental" and not experimental_migration_lab:
        raise RestoreError("El perfil 8.8 a 10.1 requiere --experimental-migration-lab y un ensayo controlado")
    if not authenticity_verified and not accept_unsigned_lab:
        raise RestoreError("El respaldo no tiene autenticidad criptográficamente verificada; use la excepción explícita solo en laboratorio")


def plan_message_scope(config, manifest, messages, days):
    """Comprueba el alcance capturado y devuelve la referencia temporal usada en el plan."""
    if messages not in ("none", "full", "last-n-days"):
        raise RestoreError("Alcance de mensajes inválido")
    temporal = None
    source_scope = config.get("scope")
    if messages == "last-n-days":
        if not days or days <= 0:
            raise RestoreError("--days debe ser un entero positivo")
        source_days = config.get("days", "")
        allowed_days = (365 if source_scope == "last365" else
                        int(source_days) if source_scope == "days" and source_days.isdigit() else None)
        if days != allowed_days:
            raise RestoreError("La RC no puede derivar últimos N días de forma segura; solo admite el alcance temporal completo ya capturado en el backup")
        temporal = {"days": days, "reference_time_utc": completed_at(manifest),
                    "source_cutoff_utc": config.get("cut_off_utc"),
                    "derivation": "source-artifact-entire-scope"}
    elif days is not None:
        raise RestoreError("--days solo es válido con last-n-days")
    if messages == "full" and source_scope != "full":
        raise RestoreError("Un respaldo parcial no puede satisfacer messages=full")
    return temporal


@progress.stage("construccion-plan")
def build_plan(backup, target, compatibility, selected, selector, messages, days, components,
               environment, max_changes, accept_unsigned_lab=False, trust_prevalidated_backup=False,
               skip_account_existence=False, experimental_migration_lab=False):
    validate_plan_policy(compatibility, environment, experimental_migration_lab,
                         backup.get("authenticity_verified"), accept_unsigned_lab)
    source_scope = backup["config"].get("scope")
    temporal = plan_message_scope(backup["config"], backup["manifest"], messages, days)
    validate_account_mapping(selected)
    if backup.get("validation_coverage") == "mapped-only":
        if (selector.get("kind") != "account-map-file"
                or set(backup["inspected_source_accounts"]) != {row["account"] for row in selected}
                or trust_prevalidated_backup):
            raise RestoreError("El plan debe conservar exactamente el alcance mapeado inspeccionado")
    if selector.get("kind") == "account-map-file" and skip_account_existence:
        raise RestoreError("El mapeo exige verificar todas las cuentas destino")
    requested_components = normalize_components(components)
    actions = []
    for index, row in enumerate(selected, 1):
        if messages != "none":
            status = "pending" if "messages" in compatibility.get("allowed_components", []) else "blocked"
            actions.append({"order": index, "account_id": row["id"], "kind": "messages", "status": status,
                            "artifact": row["artifact"],
                            "expected_sha256": backup.get("artifact_checksums", {}).get(row["artifact"], ""),
                            "collision_policy": "skip"})
        for component in requested_components:
            actions.append({"order": index, "account_id": row["id"], "kind": component, "status": "blocked",
                            "reason": "Sin adaptador mutante y restore-test exacto en la RC"})
    if not actions:
        raise RestoreError("El plan no contiene acciones")
    if len([action for action in actions if action["status"] == "pending"]) > max_changes:
        raise RestoreError("El alcance supera el límite de cambios aprobado")
    plan = {
        "schema": PLAN_SCHEMA,
        "tool_version": TOOL_VERSION,
        "created_at_utc": utc_now(),
        "operation_kind": "restore",
        "environment": environment,
        "source": {
            "backup_id": backup["backup_id"], "backup_root": backup["root"],
            "recover_ok_accounts": backup.get("recover_ok_accounts", False),
            "recovery_snapshot_sha256": backup.get("recovery_snapshot_sha256"),
            "manifest_sha256": backup["manifest_sha256"],
            "inventory_sha256": backup["inventory_sha256"],
            "run_config_sha256": backup["run_config_sha256"],
            "checksum_catalog_present": backup["checksum_catalog_present"],
            "sha256sums_sha256": backup["sha256sums_sha256"],
            "tool_version": backup["config"].get("tool_version"),
            "source_profile_id": backup["config"].get("source_profile"),
            "source_version": backup["config"].get("source_version"),
            "artifact_format": backup["config"].get("artifact_format"),
            "capture_status": backup["manifest"].get("capture_status", "unknown"),
            "manifest_accounts": backup["manifest"].get("accounts"),
            "manifest_successful": backup["manifest"].get("successful"),
            "manifest_pending": backup["manifest"].get("pending"),
            "scope": source_scope, "authenticity_claim": backup["authenticity"],
            "days": backup["config"].get("days", ""),
            "cut_off_utc": backup["config"].get("cut_off_utc", ""),
            "cut_off_epoch_ms": backup["config"].get("cut_off_epoch_ms", ""),
            "authenticity_verified": backup.get("authenticity_verified", False),
            "validation_mode": "trust-prevalidated" if trust_prevalidated_backup else "strict",
            "validation_coverage": backup.get("validation_coverage", "full"),
            "inspected_source_accounts": backup.get("inspected_source_accounts"),
            "unverified_account_count": backup.get("unverified_account_count", 0),
            "account_existence_check": "skipped" if skip_account_existence else "verified",
        },
        "target": target,
        "compatibility_record_id": compatibility["id"],
        "compatibility_mode": compatibility.get("migration_mode", "same-version"),
        "selector": selector,
        "accounts": [{"order": index, "id": row["id"], "account": row["account"], "domain": row["domain"],
                      "target_account": destination_account(row), "artifact": row["artifact"]} for index, row in enumerate(selected, 1)],
        "messages": {"mode": messages, "temporal": temporal},
        "components": requested_components,
        "collision_policy": "skip",
        "max_changes": max_changes,
        "actions": actions,
        "limitations": ["RC de laboratorio", "Solo mensajes con resolve=skip son mutantes",
                        "Migración entre versiones mayores experimental y no validada integralmente",
                        "No existe rollback lógico automático; se requiere checkpoint externo"],
    }
    plan["plan_id"] = "RP-" + sha256_bytes(canonical_bytes(plan))[:20]
    pending_count = sum(1 for action in actions if action["status"] == "pending")
    blocked_count = sum(1 for action in actions if action["status"] == "blocked")
    plan["plan_status"] = "blocked" if pending_count == 0 else ("ready-with-blocked" if blocked_count else "ready")
    plan["plan_sha256"] = plan_hash(plan)
    return plan


def plan_hash(plan):
    value = dict(plan)
    value.pop("plan_sha256", None)
    return sha256_bytes(canonical_bytes(value))


def load_and_validate_plan(path, expected_hash=None):
    plan = read_json(Path(path), maximum=None)
    if plan.get("schema") != PLAN_SCHEMA or plan.get("tool_version") not in COMPATIBLE_PLAN_VERSIONS:
        raise RestoreError("Plan incompatible")
    actual = plan_hash(plan)
    if plan.get("plan_sha256") != actual or (expected_hash and expected_hash != actual):
        raise RestoreError("El hash del plan no coincide")
    validate_account_mapping(plan["accounts"])
    return plan


def zimbra_account_precheck(account):
    result = run_command(zimbra_command("/opt/zimbra/bin/zmprov", "-l", "ga", account, "zimbraAccountStatus",
                                        "zimbraIsSystemAccount", "zimbraIsSystemResource"))
    if result.returncode != 0:
        detail = (result.stderr or "").strip().replace("\n", " ")[:300]
        suffix = "; detalle zmprov: {}".format(detail) if detail else ""
        raise RestoreError("La cuenta destino {} no existe o no pudo consultarse (código {}){}".format(
            account, result.returncode, suffix))
    lowered = result.stdout.lower()
    if "zimbraisystemaccount: true" in lowered or "zimbraisystemresource: true" in lowered:
        raise RestoreError("La cuenta destino {} es una cuenta técnica y no puede restaurarse".format(account))


def list_domain_accounts(domain):
    """Listar una vez las cuentas destino del dominio para omitir las ausentes."""
    clean_domain = validate_account("x@" + domain).rsplit("@", 1)[1]
    result = run_command(zimbra_command("/opt/zimbra/bin/zmprov", "-l", "gaa", clean_domain), timeout=120)
    if result.returncode != 0:
        detail = (result.stderr or "").strip().replace("\n", " ")[:300]
        suffix = "; detalle zmprov: {}".format(detail) if detail else ""
        raise RestoreError("No se pudo listar el dominio destino {} (código {}){}".format(
            clean_domain, result.returncode, suffix))
    accounts = set()
    for raw in result.stdout.splitlines():
        value = raw.strip()
        if not value:
            continue
        account = validate_account(value)
        if account.rsplit("@", 1)[1] == clean_domain:
            accounts.add(account.lower())
    return accounts


@progress.stage("precheck")
def precheck_plan(plan, checkpoint_id, approver, window_id, matrix_path, work_root, progress_callback=None,
                  check_external_artifacts=True):
    """Revalida destino y evidencia; el precheck inicial prueba el acceso a artefactos cifrados."""
    if not all(value and ID_RE.match(value) for value in (checkpoint_id, window_id)) or not approver.strip():
        raise RestoreError("Checkpoint, aprobador y ventana son obligatorios")
    backup = inspect_plan_backup(plan)
    if backup["manifest_sha256"] != plan["source"]["manifest_sha256"]:
        raise RestoreError("El manifest cambió desde plan")
    target = detect_target_profile()
    if target["profile_sha256"] != plan["target"]["profile_sha256"]:
        raise RestoreError("El perfil destino cambió desde plan")
    record = match_compatibility(
        backup, target, load_compatibility(matrix_path),
        allow_experimental=plan.get("compatibility_mode") == "cross-major-experimental")
    if record["id"] != plan["compatibility_record_id"]:
        raise RestoreError("Cambió la fila de compatibilidad")
    pending = [action for action in plan["actions"] if action["status"] == "pending"]
    if not pending:
        raise RestoreError("El plan no contiene acciones mutantes admisibles")
    if len(pending) > plan["max_changes"]:
        raise RestoreError("Se excede max_changes")
    raw_work_path = Path(work_root)
    if not raw_work_path.is_absolute() or raw_work_path.is_symlink():
        raise RestoreError("work-root debe ser un directorio absoluto existente")
    work_path = raw_work_path.resolve()
    if not work_path.is_dir():
        raise RestoreError("work-root debe ser un directorio absoluto existente")
    if stat.S_IMODE(work_path.stat().st_mode) & 0o077:
        raise RestoreError("work-root debe tener permisos 0700 o más restrictivos")
    backup_root = Path(backup["root"])
    artifact_sizes = []
    for action in pending:
        artifact = backup_root.joinpath(*safe_relative(action["artifact"]).parts)
        require_regular_file(artifact)
        artifact_sizes.append(artifact.stat().st_size)
    trusted_legacy = (plan["source"].get("artifact_format") == "legacy-rest-tgz-v2.0.0"
                      and plan["source"].get("validation_mode") == "trust-prevalidated")
    required_bytes = (1024 * 1024 * 1024 if trusted_legacy else
                      max(1024 * 1024 * 1024, (max(artifact_sizes) * 3) if artifact_sizes else 0))
    usage = shutil.disk_usage(str(work_path))
    if usage.free < required_bytes:
        raise RestoreError("Espacio insuficiente en work-root para validar y restaurar los artefactos")
    temp_root = mailbox_temp_root()
    required_temp_bytes = max(64 * 1024 * 1024,
                              (max(artifact_sizes) + 64 * 1024 * 1024) if artifact_sizes else 0)
    if shutil.disk_usage(str(temp_root)).free < required_temp_bytes:
        raise RestoreError("Espacio insuficiente en /tmp para preparar el buzón de importación")
    accounts = {item["id"]: destination_account(item) for item in plan["accounts"]}
    checked_artifacts = 0
    trusted = plan["source"].get("validation_mode") == "trust-prevalidated"
    for position, action in enumerate(pending, 1):
        progress.update("cuenta-precheck", force=True, activity="validacion-cuenta", current=position, total=len(pending))
        account_id = action["account_id"]
        account = accounts[account_id]
        base_event = {"position": position, "total": len(pending), "account_id": account_id,
                      "account": account}
        try:
            if progress_callback:
                progress_callback(dict(base_event, phase="cuenta", status="running"))
            if plan["source"].get("account_existence_check") == "skipped":
                if progress_callback:
                    progress_callback(dict(base_event, phase="cuenta", status="skipped"))
            else:
                zimbra_account_precheck(account)
                if progress_callback:
                    progress_callback(dict(base_event, phase="cuenta", status="valid"))
            if check_external_artifacts and trusted_legacy:
                artifact = backup_root.joinpath(*safe_relative(action["artifact"]).parts)
                verify_sidecar(artifact, action.get("expected_sha256"))
                checked_artifacts += 1
                if progress_callback:
                    progress_callback(dict(base_event, phase="bundle", status="valid"))
            elif check_external_artifacts and not trusted and backup["config"].get("protection") == "gpg":
                with tempfile.TemporaryDirectory(prefix="zimbra-precheck-", dir=str(work_path)) as temp_name:
                    os.chmod(temp_name, 0o700)
                    extract_messages_bundle(backup_root, action["artifact"], Path(temp_name), plan["source"],
                                            expected_sha256=action.get("expected_sha256"))
                checked_artifacts += 1
                if progress_callback:
                    progress_callback(dict(base_event, phase="bundle", status="valid"))
            elif progress_callback:
                progress_callback(dict(base_event, phase="bundle", status="skipped",
                                       detail="Validación de metadatos; contenido comprobado al importar"))
            progress.update("cuenta-validada", force=True, activity="validacion-cuenta", completed_accounts=position, current=position, total=len(pending))
        except (RestoreError, OSError) as exc:
            if progress_callback:
                progress_callback(dict(base_event, phase="precheck", status="failed", detail=str(exc)))
            raise
    report = {
        "schema": REPORT_SCHEMA, "kind": "precheck", "status": "ready", "created_at_utc": utc_now(),
        "plan_id": plan["plan_id"], "plan_sha256": plan["plan_sha256"], "source_backup_id": plan["source"]["backup_id"],
        "checkpoint_id": checkpoint_id, "approver": approver, "window_id": window_id,
        "target_profile_sha256": target["profile_sha256"], "pending_actions": len(pending),
        "validation_mode": plan["source"].get("validation_mode", "strict"),
        "account_existence_check": plan["source"].get("account_existence_check", "verified"),
        "validation_coverage": plan["source"].get("validation_coverage", "full"),
        "unverified_account_count": plan["source"].get("unverified_account_count", 0),
        "validated_artifacts": checked_artifacts,
        "artifact_validation": (("metadata-and-legacy-sha256" if trusted_legacy else "metadata-and-decryption")
                                if checked_artifacts else "metadata-only"),
        "required_work_bytes": required_bytes, "required_mailbox_temp_bytes": required_temp_bytes,
        "mailbox_temp_root": str(temp_root), "work_root": str(work_path),
    }
    report["report_sha256"] = sha256_bytes(canonical_bytes(report))
    return report


def load_precheck(path, plan):
    report = read_json(Path(path))
    expected = dict(report)
    provided = expected.pop("report_sha256", None)
    if (report.get("schema") != REPORT_SCHEMA or report.get("kind") != "precheck" or report.get("status") != "ready"
            or report.get("plan_sha256") != plan["plan_sha256"] or provided != sha256_bytes(canonical_bytes(expected))):
        raise RestoreError("Reporte precheck inválido o ajeno al plan")
    return report


def decrypt_bundle(source, destination):
    result = run_command(["gpg", "--batch", "--quiet", "--decrypt", "--output", str(destination), str(source)], timeout=3600)
    if result.returncode != 0:
        raise RestoreError("No se pudo descifrar el bundle mediante el agente GPG")
    os.chmod(str(destination), 0o600)


@progress.stage("preparacion-artefacto")
def extract_messages_bundle(backup_root, artifact_relative, workdir, expected_source=None, trust_prevalidated=False,
                            expected_sha256=None):
    artifact = backup_root.joinpath(*safe_relative(artifact_relative).parts)
    if expected_source and expected_source.get("artifact_format") == "legacy-rest-tgz-v2.0.0":
        require_regular_file(artifact)
        if artifact.suffix != ".tgz" or not expected_sha256:
            raise RestoreError("Artefacto directo 2.0.0 inválido o sin SHA-256 planificado")
        destination = workdir / "messages.tgz"
        digest = hashlib.sha256()
        descriptor = os.open(str(destination), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "wb") as output:
                with artifact.open("rb") as source:
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        digest.update(block)
                        output.write(block)
                    output.flush()
                    os.fsync(output.fileno())
        except OSError as exc:
            raise RestoreError("No se pudo preparar el TGZ antiguo: {}".format(exc))
        if digest.hexdigest() != expected_sha256:
            raise RestoreError("El TGZ seleccionado cambió desde la inspección del backup")
        return destination
    if not trust_prevalidated:
        verify_sidecar(artifact, expected_sha256)
    outer = artifact
    if artifact.suffix == ".gpg":
        outer = workdir / "account-bundle.tgz"
        decrypt_bundle(artifact, outer)
    metadata = read_bundle_metadata(outer, verify_internal_checksums=not trust_prevalidated)
    if expected_source is not None:
        expected_scope = expected_source.get("scope")
        expected_days = ((int(expected_source["days"]) if expected_scope == "days"
                          else 365 if expected_scope == "last365" else None)
                         if expected_source.get("tool_version") in DAYS_AWARE_SOURCES else None)
        if (metadata.get("tool_version") != expected_source.get("tool_version")
                or metadata.get("scope") != expected_scope
                or metadata.get("cutoff_epoch_ms", "") != (expected_source.get("cut_off_epoch_ms", "")
                                                              if expected_scope != "full" else "")
                or (expected_days is not None and metadata.get("days") != expected_days)):
            raise RestoreError("El alcance del bundle no coincide con el plan")
    records = metadata.get("artifacts", [])
    entries = [entry for entry in records if entry.get("path") == "messages/messages.tgz"
               and entry.get("component") == "messages" and entry.get("status") == "captured"
               and entry.get("format") == "tgz"]
    empty_entries = [entry for entry in records if entry.get("path") == "messages/EMPTY.json"
                     and entry.get("component") == "messages" and entry.get("status") == "empty-verified"]
    if not entries and len(empty_entries) == 1:
        try:
            with tarfile.open(str(outer), "r:gz") as archive:
                regular = {safe_relative(item.name).as_posix(): item for item in archive.getmembers() if item.isfile()}
                source = archive.extractfile(regular["messages/EMPTY.json"])
                marker = json.loads(source.read().decode("utf-8"))
        except (KeyError, AttributeError, OSError, UnicodeError, ValueError, tarfile.TarError) as exc:
            raise RestoreError("Marcador de buzón vacío inválido: {}".format(exc))
        if (marker.get("schema_version") != "1" or marker.get("status") != "empty-verified"
                or marker.get("kind") != "messages" or not marker.get("evidence")):
            raise RestoreError("El marcador no demuestra un buzón fuente vacío")
        return None
    if len(entries) != 1 or empty_entries:
        raise RestoreError("El bundle no contiene un estado de mensajes inequívoco")
    entry = entries[0]
    destination = workdir / "messages.tgz"
    try:
        with tarfile.open(str(outer), "r:gz") as archive:
            safe_tar_members(archive)
            regular = {safe_relative(item.name).as_posix(): item for item in archive.getmembers() if item.isfile()}
            member = regular.get("messages/messages.tgz")
            if member is None:
                raise RestoreError("El artefacto interno de mensajes está ausente")
            extracted = archive.extractfile(member)
            if extracted is None:
                raise RestoreError("El artefacto interno de mensajes no es legible")
            descriptor = os.open(str(destination), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "wb") as handle:
                shutil.copyfileobj(extracted, handle, 1024 * 1024)
    except RestoreError:
        raise
    except (KeyError, OSError, tarfile.TarError) as exc:
        raise RestoreError("No se pudo extraer el artefacto interno: {}".format(exc))
    if (not trust_prevalidated and
            (destination.stat().st_size != int(entry.get("size", -1))
             or sha256_file(destination) != entry.get("sha256"))):
        raise RestoreError("El artefacto interno de mensajes no supera la validación")
    return destination


def restore_messages_command(account, messages_tgz):
    return zimbra_command("/opt/zimbra/bin/zmmailbox", "-z", "-m", account, "-t", "0", "postRestURL",
                          "//?fmt=tgz&resolve=skip", str(messages_tgz))


def grant_private_zimbra_access(path, is_directory=False):
    """Dejar que zmmailbox lea un temporal privado; recibe ruta, propietario zimbra y aplica 0700/0600."""
    import pwd
    try:
        account = pwd.getpwnam("zimbra")
    except KeyError:
        raise RestoreError("No existe el usuario local zimbra")
    if os.geteuid() == 0:
        os.chown(str(path), account.pw_uid, account.pw_gid)
    elif os.geteuid() != account.pw_uid:
        raise RestoreError("El temporal debe prepararse como root o zimbra")
    os.chmod(str(path), 0o700 if is_directory else 0o600)


def mailbox_temp_root():
    """Validar el padre compartido de temporales; devuelve /tmp, cuyo hijo será privado de zimbra."""
    path = Path("/tmp")
    if path.is_symlink() or not path.is_dir():
        raise RestoreError("/tmp debe existir como directorio real para preparar la importación")
    return path


def parse_journal_events(path):
    if not path.exists():
        return [], "0" * 64
    require_regular_file(path, MAX_TEXT)
    events = []
    previous = "0" * 64
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            event = json.loads(line)
        except ValueError:
            raise RestoreError("Journal inválido en línea {}".format(number))
        if not isinstance(event, dict):
            raise RestoreError("Journal inválido en línea {}".format(number))
        supplied_hash = event.get("event_sha256")
        hash_input = dict(event)
        hash_input.pop("event_sha256", None)
        if (event.get("previous_sha256") != previous or not isinstance(supplied_hash, str)
                or supplied_hash != sha256_bytes(canonical_bytes(hash_input))):
            raise RestoreError("Cadena de integridad del journal inválida en línea {}".format(number))
        previous = supplied_hash
        events.append(event)
    return events, previous


def read_journal(path):
    states = {}
    events, _ = parse_journal_events(path)
    for event in events:
        unit = event.get("unit_id")
        if unit:
            states[unit] = event
    return states


def action_unit_id(plan, action):
    value = {"plan": plan["plan_sha256"], "backup": plan["source"]["backup_id"], "account": action["account_id"],
             "kind": action["kind"], "policy": plan["collision_policy"]}
    return sha256_bytes(canonical_bytes(value))


def require_restore_confirmation(plan, confirmation):
    """Exige la frase exacta del plan aprobado antes de iniciar controles de ejecución."""
    if confirmation != "RESTAURAR " + plan["plan_sha256"]:
        raise RestoreError("Confirmación inválida; se esperaba el hash exacto del plan")


@progress.stage("restauracion")
def execute_restore(plan, precheck, journal_path, confirmation, stop_after_errors=1, progress_callback=None,
                    source_revalidated=False):
    """Importa tras comprobar confirmación, evidencia vigente y destino."""
    require_restore_confirmation(plan, confirmation)
    if plan["environment"] != "lab" or plan["collision_policy"] != "skip":
        raise RestoreError("La RC solo ejecuta laboratorio con política skip")
    if not source_revalidated and inspect_plan_backup(plan)["manifest_sha256"] != plan["source"]["manifest_sha256"]:
        raise RestoreError("El respaldo cambió después del precheck")
    current = detect_target_profile()
    if current["profile_sha256"] != precheck["target_profile_sha256"]:
        raise RestoreError("El destino cambió después del precheck")
    journal = Path(journal_path).resolve()
    work_root = Path(precheck["work_root"]).resolve()
    try:
        journal.relative_to(work_root)
    except ValueError:
        raise RestoreError("El journal debe permanecer dentro de work-root")
    with exclusive_lock(Path(str(journal) + ".lock")):
        return _execute_restore_actions(plan, journal, stop_after_errors, work_root, progress_callback)


def _execute_restore_actions(plan, journal, stop_after_errors, work_root, progress_callback=None):
    states = read_journal(journal)
    accounts = {item["id"]: destination_account(item) for item in plan["accounts"]}
    backup_root = Path(plan["source"]["backup_root"])
    errors = 0
    pending_actions = [action for action in plan["actions"] if action["status"] == "pending"]
    deferred = []
    for position, action in enumerate(pending_actions, 1):
        import restore_retry
        if restore_retry.defer_action(sys.modules[__name__], plan, action, states):
            deferred.append(action_unit_id(plan, action))
            continue
        progress.update("unidad", force=True, activity="restauracion-unidad", current=position, total=len(pending_actions), status="pendiente")
        unit = action_unit_id(plan, action)
        previous_status = states.get(unit, {}).get("status")
        if previous_status in ("running", "failed"):
            raise RestoreError("Unidad con resultado incierto o fallido; conciliar y recuperar checkpoint antes de otro plan")
        if previous_status in ("restored", "verified"):
            progress.update("omitida", force=True, status="omitida")
            if progress_callback:
                progress_callback({"status": previous_status, "position": position, "total": len(pending_actions),
                                   "account_id": action["account_id"], "kind": action["kind"], "unit_id": unit})
            continue
        capacity_guard(plan, journal)
        event = {"timestamp_utc": utc_now(), "unit_id": unit, "plan_sha256": plan["plan_sha256"],
                 "account_id": action["account_id"], "kind": action["kind"], "status": "running",
                 "source_account": next(row["account"] for row in plan["accounts"] if row["id"] == action["account_id"]),
                 "target_account": accounts[action["account_id"]]}
        append_jsonl(journal, event)
        if progress_callback:
            progress_callback({"status": "running", "position": position, "total": len(pending_actions),
                               "account_id": action["account_id"], "kind": action["kind"], "unit_id": unit})
        try:
            with tempfile.TemporaryDirectory(prefix="zimbra-restore-", dir=str(mailbox_temp_root())) as temp_name:
                grant_private_zimbra_access(temp_name, is_directory=True)
                messages = extract_messages_bundle(
                    backup_root, action["artifact"], Path(temp_name), plan["source"],
                    trust_prevalidated=plan["source"].get("validation_mode") == "trust-prevalidated",
                    expected_sha256=action.get("expected_sha256"))
                if messages is None:
                    event.update({"timestamp_utc": utc_now(), "status": "verified", "result": "source-empty-noop"})
                else:
                    grant_private_zimbra_access(messages)
                    progress.update("importacion", force=True, activity="importacion-zmmailbox", status="running")
                    result = run_command(restore_messages_command(accounts[action["account_id"]], messages), timeout=7200)
                    if result.returncode != 0:
                        detail = (result.stderr or result.stdout or "").strip().replace("\n", " ")[:800]
                        suffix = ": {}".format(detail) if detail else ""
                        raise RestoreError("zmmailbox devolvió código {}{}".format(result.returncode, suffix))
                    event.update({"timestamp_utc": utc_now(), "status": "restored", "exit_code": 0})
        except (RestoreError, OSError, tarfile.TarError) as exc:
            errors += 1
            event.update({"timestamp_utc": utc_now(), "status": "failed", "error": str(exc)[:500]})
        append_jsonl(journal, event)
        states[unit] = event
        progress.update("resultado-unidad", force=True, status=event["status"])
        if progress_callback:
            progress_callback({"status": event["status"], "position": position, "total": len(pending_actions),
                               "account_id": action["account_id"], "kind": action["kind"], "unit_id": unit,
                               "detail": event.get("result", event.get("error", ""))})
        if errors >= stop_after_errors:
            break
    pending = sum(1 for action in pending_actions
                  if states.get(action_unit_id(plan, action), {}).get("status")
                  not in ("restored", "verified"))
    return {"deferred_units": deferred, "restored": sum(1 for value in states.values() if value.get("status") == "restored"),
            "verified": sum(1 for value in states.values() if value.get("status") == "verified"),
            "failed": sum(1 for value in states.values() if value.get("status") == "failed"),
            "pending": pending}


@progress.stage("verificacion")
def verify_plan(plan, journal_path):
    backup = inspect_plan_backup(plan)
    if backup["manifest_sha256"] != plan["source"]["manifest_sha256"]:
        raise RestoreError("El respaldo cambió desde plan")
    target = detect_target_profile()
    if target["profile_sha256"] != plan["target"]["profile_sha256"]:
        raise RestoreError("El perfil destino no coincide con plan")
    journal = Path(journal_path).resolve()
    with exclusive_lock(Path(str(journal) + ".lock")):
        return _verify_plan_locked(plan, journal)


def _verify_plan_locked(plan, journal):
    states = read_journal(journal)
    accounts = {item["id"]: destination_account(item) for item in plan["accounts"]}
    results = []
    for position, action in enumerate(plan["actions"], 1):
        progress.update("unidad", force=True, activity="consulta-destino", current=position, total=len(plan["actions"]))
        unit = action_unit_id(plan, action)
        if states.get(unit, {}).get("status") not in ("restored", "verified"):
            continue
        commands = [
            zimbra_command("/opt/zimbra/bin/zmmailbox", "-z", "-m", accounts[action["account_id"]],
                           "search", "-t", "message", "-l", "1", "is:anywhere"),
            zimbra_command("/opt/zimbra/bin/zmmailbox", "-z", "-m", accounts[action["account_id"]], "getAllFolders"),
        ]
        exit_codes = [run_command(command, timeout=120).returncode for command in commands]
        status = "verified" if all(code == 0 for code in exit_codes) else "failed"
        event = {"timestamp_utc": utc_now(), "unit_id": unit, "plan_sha256": plan["plan_sha256"],
                 "account_id": action["account_id"], "kind": action["kind"], "status": status,
                 "source_account": next(row["account"] for row in plan["accounts"] if row["id"] == action["account_id"]),
                 "target_account": accounts[action["account_id"]], "verification": "message-search-and-folder-query", "exit_codes": exit_codes}
        append_jsonl(journal, event)
        results.append(event)
        progress.update("resultado-verificacion", force=True, status=status)
    return {"schema": REPORT_SCHEMA, "kind": "verify", "created_at_utc": utc_now(), "plan_id": plan["plan_id"],
            "plan_sha256": plan["plan_sha256"], "results": results,
            "validation_coverage": plan["source"].get("validation_coverage", "full"),
            "unverified_account_count": plan["source"].get("unverified_account_count", 0),
            "limitation": "Esta RC verifica acceso/consulta; la conciliación exhaustiva de conteos y contenido sigue siendo manual."}


def reconcile_plan(plan, journal_path):
    states = read_journal(Path(journal_path))
    summary = {"verified": 0, "restored": 0, "failed": 0, "pending": 0, "running": 0, "blocked": 0}
    units = []
    for action in plan["actions"]:
        if action["status"] == "blocked":
            status = "blocked"
        else:
            status = states.get(action_unit_id(plan, action), {}).get("status", "pending")
        if status not in summary:
            status = "pending"
        summary[status] += 1
        row = next(row for row in plan["accounts"] if row["id"] == action["account_id"])
        units.append({"account_id": action["account_id"], "source_account": row["account"],
                      "target_account": destination_account(row), "kind": action["kind"], "status": status})
    return {"schema": REPORT_SCHEMA, "kind": "reconcile", "created_at_utc": utc_now(), "plan_id": plan["plan_id"],
            "plan_sha256": plan["plan_sha256"], "source_backup_id": plan["source"]["backup_id"],
            "summary": dict(summary, excluded=len(plan.get("excluded_accounts", []))), "units": units,
            "excluded_accounts": plan.get("excluded_accounts", []),
            "validation_coverage": plan["source"].get("validation_coverage", "full"),
            "unverified_account_count": plan["source"].get("unverified_account_count", 0)}


def add_restore_arguments(parser):
    """Añade al parser los argumentos comunes de ejecución y reanudación."""
    parser.add_argument("--plan", required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--precheck-report", required=True)
    parser.add_argument("--journal", required=True)
    parser.add_argument("--confirmation", help="Debe ser RESTAURAR <plan_sha256>")
    parser.add_argument("--stop-after-errors", type=int, default=1)


def build_parser():
    parser = argparse.ArgumentParser(
        description="Restauración verificable de buzones Zimbra OSE/FOSS. Operador recomendado: root. "
                    "Las órdenes de Zimbra se ejecutan como zimbra.",
        epilog="Fases auxiliares: init, status, resume y fix. Las fases con descriptor admiten --operation. "
               "Plan admite --capacity-margin de 30 a 1000. Consulte SUBCOMANDO --help y GUIA-DE-USO.md.",
    )
    parser.add_argument("--version", action="version", version=TOOL_VERSION)
    sub = parser.add_subparsers(dest="command")
    inspect_cmd = sub.add_parser("inspect", help="Validar un respaldo sin modificar Zimbra")
    inspect_cmd.add_argument("--recover-ok-accounts", action="store_true", help="Permitir conjunto 2.5.x parcial; excluir cuentas no OK con declaración")
    inspect_cmd.add_argument("--backup-dir", required=True)
    inspect_cmd.add_argument("--source-backup-id", required=True)
    inspect_cmd.add_argument("--output", required=True)
    inspect_cmd.add_argument("--account-map-file", help="Mapa de selección para --mapped-only")
    inspect_cmd.add_argument("--mapped-only", action="store_true", help="Validar solo orígenes del mapa; copia parcial 2.5.x")
    plan_cmd = sub.add_parser("plan", help="Crear un plan inmutable")
    plan_cmd.add_argument("--recover-ok-accounts", action="store_true", help="Planificar solo cuentas OK y declarar excluidas")
    plan_cmd.add_argument("--backup-dir", required=True)
    plan_cmd.add_argument("--source-backup-id", required=True)
    selectors = plan_cmd.add_mutually_exclusive_group(required=True)
    selectors.add_argument("--account")
    selectors.add_argument("--domain")
    selectors.add_argument("--accounts-file")
    selectors.add_argument("--account-map-file", help="Archivo UTF-8: origen destino por línea")
    plan_cmd.add_argument("--mapped-only", action="store_true", help="Validación estricta solo de los orígenes mapeados")
    plan_cmd.add_argument("--messages", choices=("none", "full", "last-n-days"), required=True)
    plan_cmd.add_argument("--days", type=int)
    plan_cmd.add_argument("--components", default="none")
    plan_cmd.add_argument("--environment", choices=("lab", "production"), required=True)
    plan_cmd.add_argument("--max-changes", type=int, default=1)
    plan_cmd.add_argument("--accept-unsigned-backup-lab", action="store_true")
    plan_cmd.add_argument("--experimental-migration-lab", action="store_true",
                          help="Autorizar explícitamente el perfil experimental 8.8 a 10.1 en laboratorio.")
    plan_cmd.add_argument("--compatibility", required=True)
    plan_cmd.add_argument("--output", required=True)
    plan_cmd.add_argument("--work-root", required=True, help="Directorio privado existente ligado al plan")
    pre = sub.add_parser("precheck", help="Revalidar plan, destino y GO")
    pre.add_argument("--plan", required=True)
    pre.add_argument("--plan-sha256", required=True)
    pre.add_argument("--checkpoint-id", required=True)
    pre.add_argument("--approver", required=True)
    pre.add_argument("--window-id", required=True)
    pre.add_argument("--compatibility", required=True)
    pre.add_argument("--work-root", required=True)
    pre.add_argument("--output", required=True)
    restore = sub.add_parser(
        "restore", help="Ejecutar únicamente acciones aprobadas",
        epilog="Admite --operation, --defer-uncertain y --account DESTINO. Consulte GUIA-DE-USO.md.",
    )
    add_restore_arguments(restore)
    verify = sub.add_parser("verify", help="Verificar acciones restauradas")
    verify.add_argument("--plan", required=True)
    verify.add_argument("--plan-sha256", required=True)
    verify.add_argument("--journal", required=True)
    verify.add_argument("--output", required=True)
    reconcile = sub.add_parser("reconcile", help="Conciliar plan y journal")
    reconcile.add_argument("--plan", required=True)
    reconcile.add_argument("--plan-sha256", required=True)
    reconcile.add_argument("--journal", required=True)
    reconcile.add_argument("--output", required=True)
    rollback = sub.add_parser("rollback-plan", help="Documentar la reversión requerida")
    rollback.add_argument("--plan", required=True)
    rollback.add_argument("--plan-sha256", required=True)
    rollback.add_argument("--checkpoint-id", required=True)
    rollback.add_argument("--output", required=True)
    return parser


def legacy_main(argv=None):
    os.umask(0o077)
    parser = build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        parser.error("se requiere un subcomando")
    try:
        if args.command == "inspect":
            selected_sources = mapped_inspection_sources(args.mapped_only, args.account_map_file)
            if args.command == "inspect" and args.account_map_file and not args.mapped_only:
                raise RestoreError("inspect con mapa exige --mapped-only; sin mapa valida todo el conjunto")
            backup = inspect_backup(args.backup_dir, args.source_backup_id, selected_accounts=selected_sources,
                                    recover_ok_accounts=args.recover_ok_accounts)
            report = {"schema": REPORT_SCHEMA, "kind": "inspect", "status": "valid-recoverable-accounts" if args.recover_ok_accounts else "valid-selected-accounts" if selected_sources is not None else "valid", "created_at_utc": utc_now(),
                      "source_backup_id": backup["backup_id"], "manifest_sha256": backup["manifest_sha256"],
                      "accounts": len(backup["accounts"]), "recoverable_accounts": sum(1 for item in backup["account_status"].values() if item["ok"]),
                      "authenticity_claim": backup["authenticity"],
                      "authenticity_verified": backup["authenticity_verified"],
                      "checksum_entries": backup["checksum_entries"],
                      "verified_checksum_entries": backup["verified_checksum_entries"],
                      "validation_coverage": backup["validation_coverage"],
                      "verified_account_count": backup["verified_account_count"],
                      "unverified_account_count": backup["unverified_account_count"],
                      "capacity_estimate": backup.get("capacity_estimate", {"status": "indeterminate"}),
                      "recovery_policy": "ok-accounts-only" if args.recover_ok_accounts else "strict",
                      "account_eligibility": list(backup.get("recovery_records", {}).values()),
                      "whole_set_verified": selected_sources is None and not args.recover_ok_accounts}
            atomic_json(Path(args.output), report)
        elif args.command == "plan":
            if args.max_changes < 1:
                raise RestoreError("--max-changes debe ser positivo")
            if args.environment != "lab":
                raise RestoreError("La RC solo admite ejecución mutante en laboratorio")
            if Path(args.output).is_symlink():
                raise RestoreError("La salida no puede ser un enlace simbólico")
            requested_components = normalize_components(args.components)
            if args.messages == "none" and not requested_components:
                raise RestoreError("El plan no contiene acciones")
            selected_sources = mapped_inspection_sources(args.mapped_only, args.account_map_file)
            matrix = load_compatibility(args.compatibility)
            preliminary = None

            def check_before_artifacts(config, manifest, accounts):
                """Rechaza configuración incompatible usando solo metadatos provisionales y consultas de lectura."""
                nonlocal preliminary
                plan_message_scope(config, manifest, args.messages, args.days)
                candidates, _ = select_inventory_accounts(accounts, args.account, args.domain,
                                                          args.accounts_file, args.account_map_file)
                target = detect_target_profile()
                record = match_compatibility({"config": config}, target, matrix,
                                             allow_experimental=args.experimental_migration_lab)
                # El lector de esta versión solo registra la declaración de autenticidad.
                validate_plan_policy(record, args.environment, args.experimental_migration_lab,
                                     False, args.accept_unsigned_backup_lab)
                if (not args.recover_ok_accounts and args.messages != "none"
                        and "messages" in record.get("allowed_components", [])
                        and len(candidates) > args.max_changes):
                    raise RestoreError("El alcance supera el límite de cambios aprobado")
                preliminary = (target, record)

            backup = inspect_backup(args.backup_dir, args.source_backup_id, selected_accounts=selected_sources,
                                    recover_ok_accounts=args.recover_ok_accounts,
                                    before_artifacts=check_before_artifacts)
            target = detect_target_profile()
            record = match_compatibility(backup, target, load_compatibility(args.compatibility),
                                         allow_experimental=args.experimental_migration_lab)
            if (target, record) != preliminary:
                raise RestoreError("El perfil destino o la fila de compatibilidad cambió durante la planificación")
            selected, selector = select_accounts(backup, args.account, args.domain, args.accounts_file, args.account_map_file)
            plan = build_plan(backup, target, record, selected, selector, args.messages, args.days, args.components,
                              args.environment, args.max_changes, args.accept_unsigned_backup_lab,
                              experimental_migration_lab=args.experimental_migration_lab)
            atomic_json(Path(args.output), plan)
            print(plan["plan_sha256"])
            if plan["plan_status"] == "blocked":
                import restore_capacity
                restore_capacity.assert_sufficient(sys.modules[__name__], plan["capacity"]["assessment"])
                raise RestoreError("Plan bloqueado: no contiene acciones mutantes admisibles")
        elif args.command == "precheck":
            plan = load_and_validate_plan(args.plan, args.plan_sha256)
            report = precheck_plan(plan, args.checkpoint_id, args.approver, args.window_id, args.compatibility, args.work_root)
            atomic_json(Path(args.output), report)
        elif args.command == "restore":
            if args.stop_after_errors < 1:
                raise RestoreError("--stop-after-errors debe ser positivo")
            plan = load_and_validate_plan(args.plan, args.plan_sha256)
            precheck = load_precheck(args.precheck_report, plan)
            confirmation = args.confirmation
            if confirmation is None:
                progress.update("confirmacion", activity="confirmacion-restauracion", force=True)
                try:
                    confirmation = input()
                except EOFError as exc:
                    raise RestoreError("No se recibió la confirmación de restauración") from exc
            require_restore_confirmation(plan, confirmation)
            result = execute_restore(plan, precheck, args.journal, confirmation, args.stop_after_errors)
            result["excluded"] = len(plan.get("excluded_accounts", []))
            print(json.dumps(result, sort_keys=True))
            if result["failed"] or result["pending"]:
                return 2
        elif args.command == "verify":
            plan = load_and_validate_plan(args.plan, args.plan_sha256)
            report = verify_plan(plan, args.journal)
            atomic_json(Path(args.output), report)
            if any(item["status"] == "failed" for item in report["results"]):
                return 2
        elif args.command == "reconcile":
            plan = load_and_validate_plan(args.plan, args.plan_sha256)
            atomic_json(Path(args.output), reconcile_plan(plan, args.journal))
        elif args.command == "rollback-plan":
            plan = load_and_validate_plan(args.plan, args.plan_sha256)
            report = {"schema": REPORT_SCHEMA, "kind": "rollback-plan", "created_at_utc": utc_now(),
                      "plan_id": plan["plan_id"], "plan_sha256": plan["plan_sha256"], "checkpoint_id": args.checkpoint_id,
                      "status": "external-checkpoint-required",
                      "instruction": "Detener el restore y ejecutar el runbook aprobado del checkpoint; la RC no elimina objetos importados."}
            atomic_json(Path(args.output), report)
        return 0
    except RestoreError as exc:
        print("BLOQUEADO: {}".format(exc), file=sys.stderr)
        return 2


def main(argv=None):
    """Ejecutar CLI con operación persistente; devuelve código 0/2."""
    import restore_operation
    import restore_retry
    if (sys.argv[1:] if argv is None else argv)[:1] == ["fix"]:
        return restore_retry.main(sys.modules[__name__], (sys.argv[1:] if argv is None else argv)[1:])
    return progress.main(sys.modules[__name__], restore_operation.main, argv)


if __name__ == "__main__":
    sys.exit(main())
