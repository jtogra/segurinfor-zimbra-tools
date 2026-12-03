# shellcheck shell=bash
# Variables consumidas al cargar este archivo desde common.sh.
# shellcheck disable=SC2034
# Copiar fuera del release, editar y proteger. Nunca incluir claves/contraseñas.
CONFIRM_EXECUTION=NO
EXPECTED_SERIES=8.8
GPG_RECIPIENT=REEMPLAZAR_HUELLA_PUBLICA
BACKUP_ROOT=/opt/backup_tools/datos/configuracion
INCLUDE_PASSWORD_HASHES=0
RUN_ID=REEMPLAZAR_ID_EXISTENTE
ARTIFACT=/opt/backup_tools/datos/configuracion/REEMPLAZAR.tar.gz.gpg
