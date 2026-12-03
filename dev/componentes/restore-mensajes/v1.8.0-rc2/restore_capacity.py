# SPDX-License-Identifier: MPL-2.0
# Responsable técnico: Javier Togra, Segurinfor CA, Ecuador
"""Estimación conservadora de bytes/inodos; no escribe ni extrae el respaldo."""
import os
import restore_progress as progress
import re
import tarfile
import contextlib
import subprocess
import threading
import time
from pathlib import Path, PurePosixPath


class CapacityMeasurementError(ValueError):
    """Una medición no puede aplicarse al almacenamiento actual."""


def rounded_size(size, block):
    """Devuelve los bytes asignados al redondear un archivo al bloque indicado."""
    return ((size + block - 1) // block) * block


def empty_measurement(block_sizes):
    """Inicializa contadores por cuenta; los bloques se guardan como claves JSON."""
    return {"expanded_bytes": 0, "files": 0, "temporary_bytes": 0,
            "rounded_bytes": {str(block): 0 for block in block_sizes}}


def stream_members(archive):
    """Entrega cada cabecera TAR sin retener el índice de miembros en memoria."""
    while (member := archive.next()) is not None:
        archive.members.clear()
        yield member


def scan_messages(engine, stream, block_sizes):
    """Acumula bytes e inodos de un TGZ REST con memoria constante por archivo."""
    measurement = empty_measurement(block_sizes)
    rounded = measurement["rounded_bytes"]
    blocks = [(str(block), block) for block in block_sizes]
    with tarfile.open(fileobj=CountingReader(stream), mode="r|gz") as archive:
        for member in stream_members(archive):
            # Nombres REST pueden contener backslash literal; nunca se extraen.
            name = PurePosixPath(member.name)
            if name.is_absolute() or ".." in name.parts or "\x00" in member.name:
                raise engine.RestoreError("Ruta insegura dentro del TGZ de mensajes")
            if not (member.isfile() or member.isdir()) or member.size < 0:
                raise engine.RestoreError("TGZ con tipo no permitido para estimar capacidad")
            if member.isfile():
                measurement["expanded_bytes"] += member.size
                measurement["files"] += 1
                for key, block in blocks:
                    rounded[key] += rounded_size(member.size, block)
    return measurement


@contextlib.contextmanager
def artifact_stream(engine, path):
    """Leer plano o descifrar GPG por pipe, sin secretos ni copia en disco; timeout 1h."""
    if path.suffix != ".gpg":
        with path.open("rb") as handle:
            yield handle
        return
    # El agente GPG resuelve claves. No hay passphrase en argumentos ni diagnósticos.
    try:
        process = subprocess.Popen(["/usr/bin/gpg", "--batch", "--no-tty", "--quiet",
                                    "--decrypt", "--output", "-", str(path)],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.DEVNULL, shell=False)
    except OSError:
        raise engine.RestoreError("Capacidad indeterminada: GPG no disponible")
    timer = threading.Timer(3600, process.kill)
    timer.daemon = True
    timer.start()
    try:
        yield process.stdout
        # Consumir hasta EOF para comprobar código de GPG e integridad del stream.
        while process.stdout.read(1024 * 1024):
            pass
        try:
            if process.wait(timeout=10):
                raise engine.RestoreError("Capacidad indeterminada: fallo de descifrado GPG")
        except subprocess.TimeoutExpired:
            raise engine.RestoreError("Capacidad indeterminada: timeout de GPG")
    finally:
        timer.cancel()
        process.stdout.close()
        if process.poll() is None:
            process.kill()
        process.wait()


class CountingReader:
    """Contar bytes comprimidos descifrados consumidos por tarfile, sin almacenarlos."""
    def __init__(self, stream):
        """Inicializar contador para un stream binario legible."""
        self.stream = stream
        self.count = 0
        self.started = time.monotonic()

    def read(self, size=-1):
        """Leer y contar bytes; devuelve bytes como el stream original."""
        if time.monotonic() - self.started > 3600:
            raise OSError("Tiempo máximo de medición excedido (1h)")
        data = self.stream.read(size)
        self.count += len(data)
        return data


@progress.stage("medicion-capacidad")
def measure_artifact(engine, path, legacy=False, block_sizes=()):
    """Devuelve el resumen de mensajes y temporales sin extraerlos a disco."""
    engine.require_regular_file(path)
    try:
        if legacy:
            with path.open("rb") as handle:
                measurement = scan_messages(engine, handle, block_sizes)
            measurement["temporary_bytes"] = path.stat().st_size
            return measurement
        with artifact_stream(engine, path) as source:
            counter = CountingReader(source)
            with tarfile.open(fileobj=counter, mode="r|gz") as outer:
                found = None
                empty = False
                for member in stream_members(outer):
                    name = engine.safe_relative(member.name.rstrip("/")).as_posix()
                    if not (member.isfile() or member.isdir()):
                        raise engine.RestoreError("Bundle con enlaces o tipos no permitidos")
                    if name == "messages/messages.tgz":
                        if found is not None or not member.isfile():
                            raise engine.RestoreError("Artefacto de mensajes ambiguo")
                        with outer.extractfile(member) as handle:
                            found = scan_messages(engine, handle, block_sizes)
                        found["temporary_bytes"] = member.size
                    if name == "messages/EMPTY.json":
                        empty = True
                while counter.read(1024 * 1024):
                    pass
                if found and not empty:
                    if path.suffix == ".gpg":
                        found["temporary_bytes"] += counter.count
                    return found
                if empty and found is None:
                    measurement = empty_measurement(block_sizes)
                    measurement["temporary_bytes"] = counter.count if path.suffix == ".gpg" else 0
                    return measurement
                raise engine.RestoreError("No se pudo medir el contenido de mensajes")
    except (OSError, EOFError, tarfile.TarError) as exc:
        raise engine.RestoreError("Capacidad indeterminada: TGZ ilegible: {}".format(exc))


def inventory(engine, backup, rows, block_sizes=()):
    """Devolver medidas por ID exclusivamente para las cuentas seleccionadas y verificadas."""
    result = {}
    legacy = backup.get("legacy_backup", False)
    for position, row in enumerate(rows, 1):
        progress.update("cuenta-capacidad", force=True, activity="capacidad", current=position, total=len(rows))
        record = backup["account_status"][row["id"]]
        if not record["ok"]:
            continue
        path = Path(backup["root"]).joinpath(*engine.safe_relative(record["artifact"]).parts)
        result[row["id"]] = measure_artifact(engine, path, legacy, block_sizes)
    return result


def discover_volumes(engine):
    """Consultar zmvolume -l como zimbra; exigir primario/index y rutas existentes."""
    result = engine.run_command(engine.zimbra_command("/opt/zimbra/bin/zmvolume", "-l"))
    if result.returncode:
        raise engine.RestoreError("No se pudieron descubrir los volúmenes Zimbra")
    records = []
    current = None
    for line in result.stdout.splitlines():
        if re.match(r"\s*Volume id:\s*\d+\s*$", line):
            current = {}
            records.append(current)
        elif current is not None and ":" in line:
            key, value = line.strip().split(":", 1)
            current[key.strip()] = value.strip()
    paths = {"messages": [], "index": [], "database": ["/opt/zimbra/db/data"]}
    for record in records:
        kind = record.get("type")
        if kind in ("primaryMessage", "index"):
            path = record.get("path", "")
            if not Path(path).is_absolute() or not Path(path).is_dir():
                raise engine.RestoreError("Ruta de volumen no válida o inaccesible")
            paths["messages" if kind == "primaryMessage" else "index"].append(str(Path(path).resolve()))
    if not paths["messages"] or not paths["index"] or not Path(paths["database"][0]).is_dir():
        raise engine.RestoreError("Capacidad indeterminada: faltan volúmenes primarios, índices o base de datos")
    return paths


def filesystem(path):
    """Consultar espacio disponible al usuario e inodos con statvfs, agrupable por st_dev."""
    path = Path(path).resolve(strict=True)
    info = os.statvfs(str(path))
    mount = path
    while mount.parent != mount and mount.parent.stat().st_dev == path.stat().st_dev:
        mount = mount.parent
    return {"device": str(path.stat().st_dev), "mount": str(mount),
            "block": max(4096, info.f_frsize), "free_bytes": info.f_bavail * info.f_frsize,
            "free_inodes": info.f_favail if info.f_files else None}


def volume_block_sizes(volumes):
    """Obtiene los tamaños de bloque distintos que requiere el destino."""
    return sorted({filesystem(path)["block"] for paths in volumes.values() for path in paths})


def normalize_measurement(item, blocks):
    """Adapta planes anteriores en memoria y comprueba los bloques de planes compactos."""
    if "sizes" in item:
        sizes = item["sizes"]
        return {"expanded_bytes": sum(sizes), "files": len(sizes),
                "temporary_bytes": item["temporary_bytes"],
                "rounded_bytes": {str(block): sum(rounded_size(size, block) for size in sizes)
                                  for block in blocks}}
    try:
        logical = item["expanded_bytes"]
        files = item["files"]
        temporary = item["temporary_bytes"]
        rounded = [item["rounded_bytes"][str(block)] for block in blocks]
    except (KeyError, TypeError) as exc:
        raise CapacityMeasurementError("Medición incompleta o tamaño de bloque nuevo; genere un plan nuevo") from exc
    if (any(type(value) is not int or value < 0 for value in (logical, files, temporary, *rounded))
            or (files == 0 and logical != 0)
            or any(not logical <= value <= logical + files * (block - 1) or value % block
                   for block, value in zip(blocks, rounded))):
        raise CapacityMeasurementError("Medición de capacidad incoherente; genere un plan nuevo")
    return item


def evaluate(measures, volumes, work_root, temp_root, report_root, margin=30, probe=None):
    """Agrupar picos por FS; margen mínimo 30%, sin contar otra vez el backup existente.

    Por rol/FS se carga una sola reserva; mensajes 100%, índices 100%, DB 10%
    del tamaño expandido redondeado a bloques. Temporales: pico TGZ secuencial.
    Zimbra recibe además otro pico expandido para preparación interna.
    """
    if type(margin) is not int or margin < 30 or margin > 1000:
        raise ValueError("El margen debe ser entero entre 30 y 1000")
    probe = probe or filesystem
    groups = {}
    volume_fs = {path: probe(path) for paths in volumes.values() for path in paths}
    blocks = sorted({fs["block"] for fs in volume_fs.values()})
    summaries = [normalize_measurement(item, blocks) for item in measures.values()]
    totals = {str(block): sum(item["rounded_bytes"][str(block)] for item in summaries) for block in blocks}
    peak = max(summaries, key=lambda item: item["expanded_bytes"], default=empty_measurement(blocks))
    files = sum(item["files"] for item in summaries)
    peak_tgz = max((item["temporary_bytes"] for item in summaries), default=0)

    def add(path, role, byte_count, inodes):
        """Acumular cada rol una vez por dispositivo; no duplica volúmenes hermanos."""
        fs = volume_fs[path] if path in volume_fs else probe(path)
        key = fs["device"]
        group = groups.setdefault(key, dict(fs, paths=[], roles={}, estimated_inodes=0, estimated_bytes=0))
        if str(path) not in group["paths"]:
            group["paths"].append(str(path))
        if role not in group["roles"]:
            group["roles"][role] = byte_count
            group["estimated_bytes"] += byte_count
            group["estimated_inodes"] += inodes

    for role, paths in volumes.items():
        for path in paths:
            expanded = totals[str(volume_fs[path]["block"])]
            reserve = (expanded + 9) // 10 if role == "database" else expanded
            add(path, role, reserve, files + 128)
    # Reserva para preparación interna de mailboxd además del almacenamiento final.
    for path in volumes["messages"]:
        add(path, "zimbra-staging", peak["rounded_bytes"][str(volume_fs[path]["block"])], peak["files"] + 128)
    add(temp_root, "import-temporary", peak_tgz, 16)
    add(work_root, "validation-temporary", peak_tgz, 16)
    add(work_root, "work-evidence", 64 * 1024 * 1024, 128)
    add(report_root, "reports", 16 * 1024 * 1024, 128)
    for group in groups.values():
        # Precheck y restore no se ejecutan simultáneamente en esta operación.
        validation = group["roles"].get("validation-temporary", 0)
        importing = group["roles"].get("import-temporary", 0) + group["roles"].get("zimbra-staging", 0)
        group["estimated_bytes"] -= validation + importing - max(validation, importing)
        group["required_bytes"] = (group["estimated_bytes"] * (100 + margin) + 99) // 100
        group["required_inodes"] = (group["estimated_inodes"] * (100 + margin) + 99) // 100
        group["deficit_bytes"] = max(0, group["required_bytes"] - group["free_bytes"])
        group["status"] = ("indeterminate" if group["free_inodes"] is None else
                           "insufficient" if group["deficit_bytes"] or
                           group["required_inodes"] > group["free_inodes"] else "sufficient")
    status = "sufficient" if all(g["status"] == "sufficient" for g in groups.values()) else "blocked"
    return {"status": status, "margin_percent": margin, "filesystems": list(groups.values()),
            "expanded_bytes": sum(item["expanded_bytes"] for item in summaries), "files": files,
            "method": "stream-tgz-block-rounded-index100-db10-staging100-v1",
            "limitations": ["Estimación conservadora, no garantía de crecimiento de índices",
                            "Cuotas y capacidad física thin provisioning requieren revisión externa",
                            "Sin protección frente a crecimiento concurrente durante un buzón"]}


def assert_sufficient(engine, report):
    """Bloquear con diagnóstico de bytes/inodos y déficit si no cumple el margen."""
    if report.get("status") != "sufficient":
        details = []
        for fs in report.get("filesystems", []):
            if fs["status"] != "sufficient":
                details.append("{}: libre={} requerido={} déficit={} bytes; inodos libres={} requeridos={}".format(
                    fs["mount"], fs["free_bytes"], fs["required_bytes"], fs["deficit_bytes"],
                    fs["free_inodes"], fs["required_inodes"]))
        raise engine.RestoreError("ESPACIO INSUFICIENTE O INDETERMINADO (margen {}%): {}".format(
            report.get("margin_percent", 30), "; ".join(details) or report.get("reason", "sin estimación")))
