# Configuración global

RELEASE=/opt/backup_tools/versiones/1.2.0-rc1 y CLI=$RELEASE/bin/szt-COMPONENTE.
Las entradas públicas fijan versiones; las config reales permanecen fuera del ZIP.
No modificar datos ni código del release para cambiar una cuenta o ruta.

| Ubicación | Propietario/acceso | Uso |
|---|---|---|
| versiones/1.2.0-rc1 | root:zimbra,0750/0640 | Código/plantillas, bin0750 |
| datos/configuracion, datos/buzones | zimbra,0700 | Publicación de backups |
| trabajo/backup,locks/backup,logs/backup | zimbra,0700 | Captura y bloqueo |
| configuracion/respaldo-cuentas y configuracion/respaldo-mensajes | root:zimbra, privado | Parámetros sin claves |
| configuracion/restauracion-cuentas y configuracion/restauracion-buzones | root,0700/0600 | Job y variables de restore |
| operaciones/restore/ID | root,0700/0600 | operation.json, informes y journal |
| scripts o scripts-nuevos-1.2.0-rc1 | código de root | Ejemplos operativos según el tipo de instalación |

Las hojas de datos sensibles son privadas aunque un padre root:zimbra sea0750.
No usar chmod/chown recursivo indiscriminado. SCRIPTS/CONFIG se preparan por operador;
no copiar los archivos reales de otro servidor. Los ejemplos traen CONFIRM_EXECUTION=NO.

Mensajes restore: init crea OP una sola vez; inspect/plan/precheck/restore/verify/
reconcile/status/resume usan el mismo --operation. No recrear reportes con mktemp.
Cuentas restore: JOB común para inspect/plan/restore; RUN_ID persistente para continuar.
Configuración: plan aprobado por SHA exacto, checkpoint y journal propios; NO PROBADA.

GPG predeterminado en ejemplos de backup; clave pública autorizada en keyring de
zimbra, privada bajo custodia separada. Texto claro/hashes opt-in documentado en
job avanzado de cuentas; no activa esa política globalmente ni revela hashes.
No se requiere cambiar la contraseña original para importar su hash compatible.
