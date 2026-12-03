# Permisos y política2.1.0

szt-permisos audita por defecto, root Linux; --apply exige journal nuevo y flags
explícitos. Añade config, scripts, operaciones/restore y locks/restore-buzones.
No corrige archivos de datos ni recorre buzones. Código root:zimbra legible por
operador backup, secretos/evidencia root o zimbra privados según rol. No chmod777.

Auditar montajes y diferencias antes de --create-missing; --fix-existing separado.
No ignorar ACL ajenas, symlinks, falta de espacio/inodos ni propietario inesperado.
Rollback usa journal del mismo release/política y conserva evidencia adicional.
La reserva administrativa16MiB no dimensiona backups/restores. Restore mensajes
calcula por FS con margen >=30%; cuotas/thin provisioning requieren revisión real.
