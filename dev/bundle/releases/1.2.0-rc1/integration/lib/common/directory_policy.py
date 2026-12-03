# Creador y responsable técnico: Javier Togra
# Contacto: jtogra@segurinfor.net
# Empresa: Segurinfor CA; país: Ecuador
# SPDX-License-Identifier: MPL-2.0
"""Política única de directorios; no consulta el sistema ni escribe datos."""
from pathlib import PurePosixPath

POLICY_VERSION = "2.1.0"
ROOT = "/opt/backup_tools"
RELEASE_VERSION = "1.2.0-rc1"


def directories():
    """Devuelve rutas relativas, usuario, grupo y modo en orden padre-hijo."""
    shared = (".", "versiones", "datos", "trabajo", "logs", "informes", "locks", "cuentas")
    backup = ("datos/buzones", "datos/configuracion", "trabajo/backup", "locks/backup", "logs/backup", "informes/backup")
    restore = ("trabajo/restore", "trabajo/restore/buzones", "trabajo/restore/cuentas", "logs/restore",
               "informes/restore", "informes/restore/buzones", "informes/restore/cuentas", "cuentas/restore", "locks/admin")
    result = [(name, "root", "zimbra", 0o750) for name in shared]
    result += [(name, "zimbra", "zimbra", 0o700) for name in backup]
    result += [(name, "root", "root", 0o700) for name in restore]
    result += [("cuentas/backup", "root", "zimbra", 0o750)]
    result += [(name, "root", "root", 0o700) for name in
               ("operaciones", "operaciones/restore", "locks/restore-buzones",
                "configuracion/restauracion-cuentas", "configuracion/restauracion-buzones", "configuracion/restauracion-configuracion")]
    result += [(name, "root", "zimbra", 0o750) for name in
               ("configuracion", "scripts", "scripts/respaldar", "scripts/restaurar",
                "configuracion/respaldo-cuentas", "configuracion/respaldo-mensajes")]
    result += [(name, "root", "zimbra", 0o750) for name in
               ("configuracion/respaldo-mensajes/completo", "configuracion/respaldo-mensajes/por-dias")]
    return sorted(result, key=lambda row: (len(PurePosixPath(row[0]).parts), row[0]))
