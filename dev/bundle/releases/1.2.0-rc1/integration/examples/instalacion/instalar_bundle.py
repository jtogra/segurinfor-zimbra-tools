#!/usr/bin/env python3
"""Instalar candidato de laboratorio sin activar motores ni sobrescribir destinos.

Como root: python3 instalar_bundle.py PAQUETE --sha256 HUELLA_CONFIABLE
Si existe la raíz, requiere escribir INSTALAR y agrega código y scripts versionados.
No instala paquetes del sistema. Fallos conservan staging para diagnóstico.
"""
import argparse
import importlib.util
import os
from pathlib import Path, PurePosixPath
import stat
import tempfile
import shutil

ROOT = Path('/opt/backup_tools')
VERSION = '1.2.0-rc1'
LOCK_DIR = Path('/run/lock')


def trusted_parent(path):
    for parent in (path, *path.parents):
        info = parent.lstat()
        if not stat.S_ISDIR(info.st_mode) or parent.is_symlink() or info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError('Padre inseguro: ' + str(parent))


def installer_lock_directory(path):
    """Admitir /run/lock con sticky bit sin relajar la validación del resto de rutas."""
    trusted_parent(path.parent)
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or
            (info.st_mode & 0o022 and not info.st_mode & stat.S_ISVTX)):
        raise ValueError('Directorio de lock de instalación inseguro')


def check_names(payload):
    for name in payload:
        path = PurePosixPath(name)
        if not name or path.is_absolute() or '..' in path.parts or '\\' in name or str(path) != name:
            raise ValueError('Ruta no canónica en payload')


def publish(payload, destination, group_id, scripts=False):
    """Escribir staging privado y publicar bajo bloqueo global del instalador."""
    check_names(payload)
    trusted_parent(destination.parent)
    if os.path.lexists(destination):
        raise FileExistsError('Destino existente: ' + str(destination))
    stage = Path(tempfile.mkdtemp(prefix='.instalacion-', dir=destination.parent))
    for name, data in payload.items():
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)
        private = scripts and name.startswith('restauracion-')
        executable = name.startswith('bin/') or (scripts and path.suffix in ('.sh', '.bash'))
        mode = (0o700 if executable else 0o600) if private else (0o750 if executable else 0o640)
        os.chown(path, 0, 0 if private else group_id)
        path.chmod(mode)
    for directory in [stage, *[p for p in stage.rglob('*') if p.is_dir()]]:
        relative = directory.relative_to(stage).as_posix()
        private = scripts and relative.startswith('restauracion-')
        os.chown(directory, 0, 0 if private else group_id)
        directory.chmod(0o700 if private else 0o750)
    if os.path.lexists(destination):
        raise FileExistsError('Destino apareció durante instalación; staging conservado')
    stage.rename(destination)


def check_capacity(payload, scripts, path):
    """Comprobar bytes y agotamiento de inodos antes de modificar la instalación."""
    required = sum(map(len, payload.values())) + sum(map(len, scripts.values())) + 32 * 1024 * 1024
    if shutil.disk_usage(path).free < required:
        raise ValueError('Espacio insuficiente para instalación y margen de 32 MiB')
    filesystem = os.statvfs(path)
    if filesystem.f_files and filesystem.f_favail < (len(payload) + len(scripts)) * 2 + 100:
        raise ValueError('Inodos insuficientes para instalación')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package')
    parser.add_argument('--sha256', required=True)
    args = parser.parse_args()
    if os.name != 'posix' or os.geteuid() != 0:
        raise ValueError('Ejecutar como root en Ubuntu')
    os.umask(0o077)
    import fcntl
    import grp
    import pwd
    gid = grp.getgrnam('zimbra').gr_gid
    zimbra_uid = pwd.getpwnam('zimbra').pw_uid
    # El lector heredado verifica SHA externo, rutas, tamaños y catálogo exhaustivo.
    spec = importlib.util.spec_from_file_location('lector', Path(__file__).with_name('instalar_release.py'))
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    fd = os.open(args.package, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError('Paquete regular requerido')
        payload = reader.read_archive(handle, args.sha256)
    check_names(payload)
    scripts = {name[len('scripts/'):]: data for name, data in payload.items() if name.startswith('scripts/')}
    if not scripts:
        raise ValueError('Paquete sin scripts operativos')
    installer_lock_directory(LOCK_DIR)
    fd = os.open(LOCK_DIR / 'segurinfor-zimbra-instalar.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+b') as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o077:
            raise ValueError('Lock de instalación inseguro')
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        existing = os.path.lexists(ROOT)
        trusted_parent(ROOT if existing else ROOT.parent)
        capacity_path = ROOT if existing else ROOT.parent
        check_capacity(payload, scripts, capacity_path)
        destination = ROOT / 'versiones' / VERSION
        scripts_destination = ROOT / ('scripts-nuevos-' + VERSION if existing else 'scripts')
        for path in (destination, scripts_destination):
            if os.path.lexists(path):
                raise FileExistsError('Conflicto sin sobrescritura: ' + str(path))
        if existing:
            print('Existe /opt/backup_tools. Se conservarán datos, permisos y configuración.')
            print('Se agregarán únicamente ' + str(destination) + ' y ' + str(scripts_destination))
            if input('Escriba INSTALAR para confirmar: ').strip() != 'INSTALAR':
                print('Cancelado; sin cambios en /opt/backup_tools.')
                return 0
        else:
            ROOT.mkdir(mode=0o750)
            os.chown(ROOT, 0, gid)
            spec = importlib.util.spec_from_file_location('politica', Path(__file__).parents[2] / 'lib/common/directory_policy.py')
            policy = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(policy)
            for relative, user, group, mode in policy.directories():
                if relative == 'scripts' or relative.startswith('scripts/'):
                    continue
                path = ROOT / relative
                path.mkdir(mode=mode, parents=False, exist_ok=True)
                os.chown(path, zimbra_uid if user == 'zimbra' else 0, gid if group == 'zimbra' else 0)
                path.chmod(mode)
        versions = ROOT / 'versiones'
        if not versions.exists():
            versions.mkdir(mode=0o750)
            os.chown(versions, 0, gid)
        trusted_parent(versions)
        # La política crea scripts en instalación nueva; se publica su contenido
        # sin sobrescribir una carpeta preexistente: excluirla de la política.
        publish(payload, destination, gid)
        try:
            publish(scripts, scripts_destination, gid, scripts=True)
        except Exception:
            print('Instalación parcial: versión conservada en ' + str(destination) + '; no activada.')
            raise
        print('Instalado sin activación: ' + str(destination))
        print('Scripts: ' + str(scripts_destination))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
