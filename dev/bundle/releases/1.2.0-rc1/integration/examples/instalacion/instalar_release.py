#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
"""Instalar solo código rc4 en paralelo, tras checksum confiable; no prepara datos.

Uso como root: python3 instalar_release.py PAQUETE.zip --sha256 HUELLA_CONFIABLE
Requiere padre /opt/backup_tools/versiones existente, root y sin escritura ajena.
Sin red, cron, current, borrados ni ejecución de motores. Fallo conserva staging.
"""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import zipfile

VERSION = "1.2.0-rc1"
PARENT = Path("/opt/backup_tools/versiones")
PREFIX = "opt/backup_tools/versiones/" + VERSION + "/"


def validate_parent(parent):
    """Exigir cadena canónica root sin enlaces/escritura ajena; nunca corregirla."""
    parent = Path(parent)
    if not parent.is_absolute() or parent.resolve(strict=True) != parent:
        raise ValueError("Padre no canónico")
    for path in (parent, *parent.parents):
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError("Padre debe ser root, sin enlaces ni escritura ajena")


def read_archive(handle, expected):
    """Verificar bytes autenticados por huella externa y catálogo interno exhaustivo."""
    if not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
        raise ValueError("SHA-256 confiable obligatorio")
    data = handle.read(128 * 1024 * 1024 + 1)
    if len(data) > 128 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != expected.lower():
        raise ValueError("Checksum o tamaño externo inválido")
    payload = {}
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if (len(archive.infolist()) > 10000 or
                sum(item.file_size for item in archive.infolist()) > 128 * 1024 * 1024 or
                any(item.file_size > 32 * 1024 * 1024 for item in archive.infolist()) or
                archive.testzip() is not None):
            raise ValueError("ZIP inválido")
        total = 0
        for item in archive.infolist():
            path = PurePosixPath(item.filename)
            if (not item.filename.startswith(PREFIX) or path.is_absolute() or ".." in path.parts
                    or "\\" in item.filename or stat.S_ISLNK(item.external_attr >> 16)
                    or item.is_dir() or item.file_size > 32 * 1024 * 1024):
                raise ValueError("Ruta/tipo de ZIP no permitido")
            name = item.filename[len(PREFIX):]
            if not name or name in payload:
                raise ValueError("Nombre vacío/duplicado")
            total += item.file_size
            if total > 128 * 1024 * 1024:
                raise ValueError("ZIP expandido demasiado grande")
            payload[name] = archive.read(item)
    if json.loads(payload["RELEASE.json"])["bundle"] != VERSION:
        raise ValueError("Release inesperado")
    catalog = {}
    for line in payload["SHA256SUMS"].decode("utf-8").splitlines():
        checksum, name = line.split("  ", 1)
        if name in catalog or name not in payload or hashlib.sha256(payload[name]).hexdigest() != checksum:
            raise ValueError("Catálogo interno incorrecto")
        catalog[name] = checksum
    if set(catalog) != set(payload) - {"SHA256SUMS"}:
        raise ValueError("Catálogo incompleto")
    return payload


def install_payload(payload, parent, group_id):
    """Publicar código verificado bajo padre root; fallo conserva staging privado."""
    validate_parent(parent)
    flags = os.O_WRONLY | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(str(parent / ("." + VERSION + ".install.lock")), flags, 0o600)
    with os.fdopen(descriptor, "w") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        destination = parent / VERSION
        if os.path.lexists(str(destination)):
            raise FileExistsError("Release existente: no se sobrescribe")
        stage = Path(tempfile.mkdtemp(prefix="." + VERSION + ".partial-", dir=str(parent)))
        for name, data in payload.items():
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data)
            os.chown(str(target), 0, group_id)
            target.chmod(0o750 if name.startswith("bin/") else 0o640)
        for path in [stage] + [p for p in stage.rglob("*") if p.is_dir()]:
            os.chown(str(path), 0, group_id)
            path.chmod(0o750)
        if os.path.lexists(str(destination)):
            raise FileExistsError("Release apareció durante instalación")
        os.rename(str(stage), str(destination))
        return destination


def main():
    raise SystemExit("Use instalar_bundle.py: instalación con confirmación y scripts-nuevos.")


if __name__ == "__main__":
    main()
