"""Archivos privados, bloqueo, estado de corrida y reportes sin secretos."""
from __future__ import annotations
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile

import lectura_v3 as core


class Error(core.RestoreError):
    """Código fijo apto para logs; no contiene valores del respaldo o del comando."""
    def __init__(self, code: str, systemic: bool = False):
        self.code = code
        self.systemic = systemic
        super().__init__(code)


def secure_path(path: Path) -> Path:
    """Exige ruta absoluta específica sin enlaces ni segmentos padre."""
    if not path.is_absolute() or path == Path(path.anchor) or '..' in path.parts:
        raise Error('RUTA_NO_SEGURA', True)
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise Error('ENLACE_NO_PERMITIDO', True)
    return path


def secure_dir(path: Path) -> None:
    """Crea directorios 0700; no cambia permisos de existentes y valida ancestros POSIX."""
    secure_path(path)
    for parent in reversed((path, *path.parents)):
        if not parent.exists():
            parent.mkdir(mode=0o700)
        info = parent.stat()
        if not stat.S_ISDIR(info.st_mode):
            raise Error('RUTA_NO_DIRECTORIO', True)
        if os.name == 'posix':
            if info.st_uid not in (0, os.geteuid()):
                raise Error('PROPIETARIO_NO_PERMITIDO', True)
            if info.st_mode & 0o022 and not (info.st_uid == 0 and info.st_mode & stat.S_ISVTX):
                raise Error('ANCESTRO_MODIFICABLE', True)
    info = path.stat()
    if os.name == 'posix' and (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077):
        raise Error('DIRECTORIO_REQUIERE_0700', True)


def private_file(path: Path) -> None:
    """Comprueba archivo regular privado y propietario; no sigue enlaces."""
    secure_path(path)
    info = path.stat()
    if not stat.S_ISREG(info.st_mode):
        raise Error('ARCHIVO_NO_REGULAR', True)
    if os.name == 'posix' and (info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077):
        raise Error('ARCHIVO_REQUIERE_0600', True)


def space_check(path: Path) -> None:
    """Impide iniciar otra escritura/mutación con menos de 64 MiB libres."""
    if shutil.disk_usage(path).free < 64 * 1024 * 1024:
        raise Error('ESPACIO_INSUFICIENTE', True)


def atomic_text(path: Path, text: str) -> None:
    """Publica UTF-8/LF 0600 atómicamente y sincroniza; temporales solo en raíz privada."""
    secure_dir(path.parent)
    if path.exists():
        private_file(path)
    space_check(path.parent)
    fd, temporary = tempfile.mkstemp(prefix='.publicar-', dir=str(path.parent))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        candidate = Path(temporary)
        if candidate.exists() and candidate.parent.resolve() == path.parent.resolve():
            candidate.unlink()


def write_json(path: Path, value) -> None:
    """Guarda únicamente estructuras de metadatos autorizadas, nunca atributos sensibles."""
    atomic_text(path, json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n')


def read_json(path: Path):
    """Lee JSON privado de hasta 32 MiB sin publicar errores con contenido."""
    private_file(path)
    if path.stat().st_size > 32 * 1024 * 1024:
        raise Error('JSON_DEMASIADO_GRANDE', True)
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, UnicodeError):
        raise Error('JSON_INVALIDO', True) from None


def digest(value) -> str:
    """Huella estable de metadatos; no recibe secretos."""
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


class Lock:
    """Bloqueo no bloqueante compartido por las ejecuciones V2 del servidor."""
    def __init__(self, directory=Path('/opt/backup_tools/trabajo/restore/cuentas')):
        secure_dir(directory)
        self.fd = os.open(str(directory / '.restore-v2.lock'), os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        info = os.fstat(self.fd)
        if not stat.S_ISREG(info.st_mode) or (os.name == 'posix' and (info.st_uid != os.geteuid() or info.st_mode & 0o077)):
            os.close(self.fd)
            raise Error('LOCK_NO_SEGURO', True)

    def __enter__(self):
        """Requiere POSIX; falla antes de mutar en otra plataforma o si hay una corrida activa."""
        try:
            import fcntl
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except (ImportError, OSError):
            os.close(self.fd)
            self.fd = None
            raise Error('DESTINO_OCUPADO_O_LOCK_NO_DISPONIBLE', True) from None
        return self

    def __exit__(self, *_):
        """Libera descriptor sin borrar archivo compartido de lock."""
        if self.fd is not None:
            os.close(self.fd)


class State:
    """Journal autoritativo por objeto; no almacena dirección, hash ni contenido de atributos."""
    def __init__(self, directory: Path, create: bool = False):
        self.directory = directory
        self.path = directory / 'journal.jsonl'
        self.objects = {}
        secure_dir(directory)
        if create:
            fd = os.open(str(self.path), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            os.close(fd)
        elif not self.path.exists():
            raise Error('JOURNAL_AUSENTE_NO_REANUDAR', True)
        if self.path.exists():
            private_file(self.path)
            if self.path.stat().st_size > 64 * 1024 * 1024:
                raise Error('JOURNAL_LIMITE', True)
            try:
                for line in self.path.read_text(encoding='utf-8').splitlines():
                    row = json.loads(line)
                    if not re.fullmatch(r'(?:account|list):[0-9]{8}', row['key']) or not isinstance(row['record'], dict):
                        raise ValueError()
                    record = row['record']
                    if (not isinstance(record.get('done'), list) or
                            any(not isinstance(stage, str) for stage in record['done']) or
                            not isinstance(record.get('maps'), dict) or
                            not isinstance(record.get('status'), str)):
                        raise ValueError()
                    self.objects[row['key']] = record
            except (ValueError, UnicodeError, KeyError, TypeError):
                raise Error('JOURNAL_CORRUPTO_NO_EDITAR', True) from None

    def get(self, key: str) -> dict:
        """Copia profunda para que un cambio solo sea efectivo tras guardar y fsync."""
        return json.loads(json.dumps(self.objects.get(key, {'done': [], 'status': 'pending', 'maps': {}})))

    def save(self, key: str, record: dict) -> None:
        """Anexa estado con fsync antes de publicar el resultado en memoria."""
        space_check(self.directory)
        if self.path.stat().st_size > 64 * 1024 * 1024:
            raise Error('JOURNAL_LIMITE', True)
        row = {'time_utc': core.utc_now(), 'key': key, 'record': record}
        with self.path.open('a', encoding='utf-8', newline='\n') as handle:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(',', ':')) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        self.objects[key] = json.loads(json.dumps(record))


def csv_report(path: Path, fields, rows) -> None:
    """CSV privado sin fórmulas ejecutables al abrirlo en una hoja de cálculo."""
    import io
    output = io.StringIO(newline='')
    writer = csv.writer(output, lineterminator='\n')
    writer.writerow(fields)
    for row in rows:
        values = [str(row.get(key, '')) for key in fields]
        writer.writerow(["'" + value if value.lstrip().startswith(('=', '+', '-', '@')) else value for value in values])
    atomic_text(path, output.getvalue())


# El publicador heredado se usa solo para metadatos del lector; exigir la misma política.
core.ensure_private_directory = secure_dir
