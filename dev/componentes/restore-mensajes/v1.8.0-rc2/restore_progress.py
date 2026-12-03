#!/usr/bin/env python3
"""Avisos sanitizados por corrida; nunca sustituyen el journal de acciones."""
import argparse
import contextlib
import datetime
import functools
import json
import math
import os
from pathlib import Path
import stat
import sys
import tempfile
import threading
import time
import uuid

ACTIVE = None


LABELS = {
    "preparacion": "Preparando comando y controles",
    "confirmacion-restauracion": "Esperando confirmación exacta en la terminal",
    "inspeccion-respaldo": "Inspeccionando estructura e integridad del respaldo",
    "integridad-catalogo": "Comprobando catálogo de integridad",
    "estructura-cuentas": "Revisando estructura de cuentas del respaldo",
    "descubrimiento-destino": "Detectando versión, servicios y perfil destino",
    "construccion-plan": "Construyendo plan de restauración",
    "capacidad": "Evaluando espacio requerido por cuenta",
    "medicion-capacidad": "Leyendo archivo para medir mensajes y espacio temporal",
    "precheck": "Revalidando respaldo, destino, cuentas y espacio antes de importar",
    "validacion-cuenta": "Validando cuenta destino y archivo de respaldo; aún sin importar esta unidad",
    "preparacion-artefacto": "Preparando y validando archivo de mensajes",
    "sha256": "Calculando SHA-256 del archivo actual",
    "restauracion": "Procesando unidades de restauración",
    "restauracion-unidad": "Revisando estado previo y capacidad de la unidad",
    "importacion-zmmailbox": "Importación enviada a Zimbra; esperando respuesta de zmmailbox",
    "verificacion": "Verificando acceso a mensajes y carpetas del destino",
    "consulta-destino": "Consultando mensajes y carpetas; no compara todo el contenido",
}


def duration(seconds):
    seconds = int(seconds)
    return "{:02d}:{:02d}:{:02d}".format(seconds // 3600, seconds // 60 % 60, seconds % 60)


def describe(row):
    activity = row["activity"]
    phase = row["phase"]
    group = {"init": "Preparación", "inspect": "1/6 Inspección", "plan": "2/6 Planificación",
             "precheck": "3/6 Comprobación previa", "restore": "4/6 Restauración",
             "resume": "4/6 Reanudación", "verify": "5/6 Verificación",
             "reconcile": "6/6 Conciliación", "status": "Consulta de estado",
             "rollback-plan": "Plan de recuperación"}.get(phase, phase)
    label = LABELS.get(activity, activity)
    if row["event"] == "resultado-unidad":
        label = "Unidad finalizada: resultado registrado en journal"
    elif row["event"] == "resultado-verificacion":
        label = "Consulta de verificación finalizada"
    elif row["event"] == "cuenta-validada":
        label = "Validación previa de cuenta y artefacto completada"
    parts = ["[" + group + "]", label]
    if "current" in row and row.get("total"):
        parts.append("cuenta/unidad {}/{} (posición en esta etapa)".format(row["current"], row["total"]))
    if "completed_accounts" in row and row.get("total"):
        parts.append("validadas {}/{} ({:.1f}% de validación)".format(
            row["completed_accounts"], row["total"], 100 * row["completed_accounts"] / row["total"]))
    if "bytes" in row:
        parts.append("archivo actual: {}/{} bytes{}".format(row["bytes"], row.get("total_bytes", "?"),
                     " ({:.1f}%)".format(row["percent"]) if "percent" in row else ""))
    parts.append("tiempo total {}; actividad {}".format(duration(row["elapsed_seconds"]), duration(row["activity_elapsed_seconds"])))
    parts.append("resultados de esta corrida: importadas {}, verificadas {}, omitidas {}, fallidas {}".format(
        row["restored_units"], row["verified_units"], row["results"]["skipped"], row["results"]["failed"]))
    if "status" in row:
        parts.append("estado=" + row["status"])
    if row["event"] == "activo":
        parts.append("proceso CLI vivo; sin nuevo avance observable desde hace " + duration(row["seconds_without_evidence"]))
        if activity == "importacion-zmmailbox":
            parts.append("Zimbra no ofrece porcentaje de mensajes en esta llamada")
    if row["observation"] == "sin-avance-observable":
        parts.append("ATENCIÓN: revisar proceso, recursos y logs de Zimbra; espera prolongada no demuestra bloqueo; no repetir importación")
    if row["event"] in ("fin", "fallo", "interrumpido", "etapa-incompleta"):
        parts.append("evento=" + row["event"])
    return " | ".join(parts)


class Reporter:
    def __init__(self, path, phase, interval=5, stream=None, stall_seconds=300):
        self.path = Path(path)
        parent = self.path.parent
        if parent.resolve() != parent.absolute() or parent.is_symlink() or not parent.is_dir():
            raise ValueError("El padre del registro debe existir y ser privado")
        if os.name == "posix":
            info = parent.stat()
            if stat.S_IMODE(info.st_mode) & 0o077 or info.st_uid != os.geteuid():
                raise ValueError("El padre del registro requiere propietario efectivo y modo 0700")
        fd = os.open(str(self.path), os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                     getattr(os, "O_NOFOLLOW", 0), 0o600)
        self.file = os.fdopen(fd, "w", encoding="utf-8", newline="\n")
        self.stream = sys.stderr if stream is None else stream
        self.phase = phase
        self.interval = interval
        self.started = time.monotonic()
        self.last = 0.0
        self.last_evidence = self.started
        self.activity_started = self.started
        self.stall_seconds = stall_seconds
        self.restored = 0
        self.verified = 0
        self.state = {"activity": "preparacion"}
        self.failure = None
        self.counts = {"completed": 0, "skipped": 0, "failed": 0}
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._heartbeat, daemon=True)
        self.thread.start()

    def emit(self, event, force=True, **fields):
        # Solo nombres de actividad constantes y números; no rutas/cuentas/errores.
        with self.lock:
            if self.failure is not None:
                raise OSError("Fallo de escritura del registro de avance")
            if event in ("resultado-unidad", "resultado-verificacion"):
                key = "failed" if fields.get("status") == "failed" else "completed"
                self.counts[key] += 1
            elif event == "omitida":
                self.counts["skipped"] += 1
            now = time.monotonic()
            if fields.get("activity", self.state["activity"]) != self.state["activity"]:
                self.activity_started = now
                for key in ("bytes", "total_bytes", "percent"):
                    self.state.pop(key, None)
            if event in ("cuenta", "cuenta-precheck", "cuenta-capacidad", "unidad"):
                for key in ("bytes", "total_bytes", "percent", "status", "completed_accounts"):
                    self.state.pop(key, None)
                self.activity_started = now
            if event != "activo" and (event != "avance" or fields.get("bytes") != self.state.get("bytes")):
                self.last_evidence = now
            if event == "resultado-unidad" and fields.get("status") == "restored":
                self.restored += 1
            if event == "resultado-verificacion" and fields.get("status") == "verified":
                self.verified += 1
            self.state.update(fields)
            if not force and now - self.last < self.interval:
                return
            row = {"schema": "restore-progress-v2", "timestamp_utc":
                   datetime.datetime.now(datetime.timezone.utc).isoformat(),
                   "phase": self.phase, "event": event,
                   "elapsed_seconds": round(now - self.started, 2), **self.state,
                   "results": dict(self.counts)}
            row["activity_elapsed_seconds"] = round(now - self.activity_started, 2)
            row["seconds_without_evidence"] = round(now - self.last_evidence, 2)
            row["observation"] = ("sin-avance-observable" if event == "activo" and
                                  now - self.last_evidence >= self.stall_seconds else "actividad")
            row["restored_units"] = self.restored
            row["verified_units"] = self.verified
            row["message"] = describe(row)
            self.file.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
            self.file.flush()
            self.stream.write(row["timestamp_utc"] + " " + row["message"] + "\n")
            self.stream.flush()
            self.last = now

    def _heartbeat(self):
        while not self.stop.wait(self.interval):
            try:
                self.emit("activo", force=False)
            except OSError as exc:
                self.failure = exc
                return

    def close(self, event):
        self.stop.set()
        self.thread.join()
        try:
            self.emit(event)
        finally:
            self.file.close()


def update(event="avance", force=False, **fields):
    if ACTIVE is not None:
        ACTIVE.emit(event, force=force, **fields)


@contextlib.contextmanager
def activity(name):
    reporter = ACTIVE
    previous = None
    if reporter is not None:
        with reporter.lock:
            previous = (reporter.state.copy(), reporter.activity_started)
            reporter.state = {k: v for k, v in reporter.state.items()
                              if k in ("current", "total", "completed_accounts")}
            reporter.state["activity"] = name
            reporter.activity_started = time.monotonic()
        reporter.emit("inicio-etapa")
    try:
        yield
    except BaseException:
        if reporter is not None:
            reporter.emit("etapa-incompleta")
        raise
    else:
        if reporter is not None:
            reporter.emit("fin-etapa")
    finally:
        if reporter is not None:
            with reporter.lock:
                reporter.state, reporter.activity_started = previous


def stage(name):
    def decorate(function):
        @functools.wraps(function)
        def wrapped(*args, **kwargs):
            with activity(name):
                return function(*args, **kwargs)
        return wrapped
    return decorate


def main(engine, operation_main, argv=None):
    global ACTIVE
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--progress-log")
    parser.add_argument("--progress-stall-seconds", type=float, default=300)
    parser.add_argument("--progress-interval", type=float, default=5)
    options, remaining = parser.parse_known_args(args)
    if not remaining or any(x in remaining for x in ("--help", "-h", "--version")):
        print("Progreso: --progress-log ARCHIVO_NUEVO --progress-interval SEGUNDOS (1..300); --progress-stall-seconds SEGUNDOS (60..86400).", file=sys.stderr)
        return operation_main(engine, remaining)
    reporter = None
    previous = ACTIVE
    outcome = "fallo"
    result = 2
    try:
        if not math.isfinite(options.progress_interval) or not 1 <= options.progress_interval <= 300:
            raise ValueError("Intervalo de progreso permitido: 1..300 segundos")
        if not math.isfinite(options.progress_stall_seconds) or not 60 <= options.progress_stall_seconds <= 86400:
            raise ValueError("Umbral sin avance permitido: 60..86400 segundos")
        phase = remaining[0]
        if phase not in ("init", "inspect", "plan", "precheck", "restore", "resume", "verify", "reconcile", "status", "rollback-plan"):
            return operation_main(engine, remaining)
        if options.progress_log:
            path = Path(options.progress_log)
        else:
            # Un directorio privado único por corrida evita colisiones y no toca el backup.
            directory = Path(tempfile.mkdtemp(prefix="restore-progress-"))
            path = directory / (phase + "-" + uuid.uuid4().hex + ".jsonl")
        reporter = Reporter(path, phase, options.progress_interval, stall_seconds=options.progress_stall_seconds)
        ACTIVE = reporter
        print("Registro de avance: " + str(path.resolve()), file=sys.stderr, flush=True)
        reporter.emit("inicio")
        code = operation_main(engine, remaining)
        outcome = "fin" if code == 0 else "fallo"
        result = code
    except KeyboardInterrupt:
        outcome = "interrumpido"
        result = 130
    except (OSError, ValueError):
        print("BLOQUEADO: no se pudo preparar/escribir progreso o sus parámetros no son válidos.", file=sys.stderr)
        result = 2
    finally:
        ACTIVE = previous
        if reporter is not None:
            try:
                reporter.close(outcome)
            except OSError:
                print("BLOQUEADO: fallo al escribir el registro de avance; revisar el journal antes de reintentar.", file=sys.stderr)
                result = 2
    return result
