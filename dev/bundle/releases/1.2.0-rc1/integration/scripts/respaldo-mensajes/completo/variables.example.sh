# shellcheck shell=bash
# Variables consumidas al cargar este archivo desde common.sh.
# shellcheck disable=SC2034
# Copiar fuera del release, editar y proteger. Nunca incluir claves/contraseñas.
CONFIRM_EXECUTION=NO
GPG_RECIPIENT=REEMPLAZAR_HUELLA_PUBLICA
BACKUP_ROOT=/opt/backup_tools/datos/buzones
SCOPE=full
# Use all para todos los componentes o messages para capturar solo correo.
COMPONENTS=all
DAYS=30
RUN_ID=REEMPLAZAR_ID_EXISTENTE
RUN_DIR=/opt/backup_tools/datos/buzones/.runs/REEMPLAZAR_ID_EXISTENTE
export ZIMBRA_BACKUP_ADMIN_URL=https://mail.example.invalid:7071
export ZIMBRA_BACKUP_REST_URL=https://mail.example.invalid
export ZIMBRA_BACKUP_CA_FILE=/opt/backup_tools/configuracion/respaldo-mensajes/REEMPLAZAR_CA_PUBLICA.crt
