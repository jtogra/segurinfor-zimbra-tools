# shellcheck shell=bash
# Variables consumidas al cargar este archivo desde common.sh.
# shellcheck disable=SC2034
# Copiar fuera del release, editar y proteger. Nunca incluir claves/contraseñas.
CONFIRM_EXECUTION=NO
BACKUP_DIR=/opt/backup_tools/datos/configuracion/REEMPLAZAR_BACKUP_ID
REPORT_DIR=/opt/backup_tools/informes/restore/configuracion
WORK_ROOT=/opt/backup_tools/trabajo/restore/configuracion
LOG_DIR=/opt/backup_tools/logs/restore/configuracion
PLAN_FILE=/opt/backup_tools/informes/restore/configuracion/REEMPLAZAR_PLAN.json
PLAN_HASH=REEMPLAZAR_HASH_APROBADO
CHECKPOINT_ID=REEMPLAZAR_CHECKPOINT_REAL
APPROVER=REEMPLAZAR_APROBADOR
WINDOW_ID=REEMPLAZAR_VENTANA
MAX_CHANGES=10
