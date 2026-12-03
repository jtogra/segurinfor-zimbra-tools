# Variables de backup-buzones

Candidata de laboratorio; no certifica restauración en un servidor real.

Copiar config/variables.example.sh a la ruta fuera del release que aparece en
common.sh. CONFIG_FILE permite una ruta absoluta propia bajo /opt/backup_tools/config.
Se valida propietario root/operador, ruta canónica y ausencia de escritura ajena.
El archivo se ejecuta con source: solo contenido propio revisado, nunca del backup.
RELEASE/CLI los fija common.sh al bundle y ejecutable público, no al motor libexec.
CONFIRM_EXECUTION=NO predeterminado; SI habilita scripts mutantes tras revisión.
No sustituye el GO/checkpoint del motor. No incluir claves, passwords ni tokens.
Los valores REEMPLAZAR son obligatorios; dominios example.invalid son ficticios.
No copiar el archivo de variables de otra corrida ni usar mktemp al cargarlo.

## Campos del ejemplo
```bash
# Copiar fuera del release, editar y proteger. Nunca incluir claves/contraseñas.
CONFIRM_EXECUTION=NO
GPG_RECIPIENT=REEMPLAZAR_HUELLA_PUBLICA
BACKUP_ROOT=/opt/backup_tools/datos/buzones
SCOPE=days
DAYS=30
RUN_ID=REEMPLAZAR_ID_EXISTENTE
RUN_DIR=/opt/backup_tools/datos/buzones/.runs/REEMPLAZAR_ID_EXISTENTE
export ZIMBRA_BACKUP_ADMIN_URL=https://mail.example.invalid:7071
export ZIMBRA_BACKUP_REST_URL=https://mail.example.invalid
export ZIMBRA_BACKUP_CA_FILE=/opt/backup_tools/config/backup-buzones/REEMPLAZAR_CA_PUBLICA.crt
```

BACKUP_DIR/BACKUP_ID identifican el conjunto original; BACKUP_ROOT es raíz de
publicación, no un archivo. ARTIFACT es archivo final con sidecar SHA; RUN_DIR es
conjunto de mensajes, RUN_ID es el ID nativo mostrado por el motor. OP identifica
la operación persistente de mensajes. JOB identifica JSON privado de cuentas.
REPORT_DIR/WORK_ROOT/LOG_DIR conservan evidencia; no borrar ni recrear por fase.
CHECKPOINT_ID/APPROVER/WINDOW_ID deben identificar evidencia y aprobación reales.
GPG_RECIPIENT es huella pública del keyring de zimbra, no clave ni passphrase.
SCOPE/DAYS o MESSAGES/DAYS deben corresponder al corte de captura, no filtrar full.
RECOVER_OK_ACCOUNTS=SI habilita explícitamente la recuperación de cuentas OK de
conjunto parcial, conservando exclusiones. No habilitarlo para ignorar corrupción.
Los campos que no existen en el ejemplo de este componente no se usan por sus scripts.

Para cuentas, el JSON incluye tipos/defaults y la guía detalla sus campos. Ejemplo
básico: locked, sin hashes/miembros externos; ejemplo avanzado separado habilita
hashes sin cifrado externo, miembros externos y estado source por decisión explícita.
Mantener el mismo JOB en inspect/plan/restore. Tras iniciar, resume/verify/report
recuperan parámetros de la corrida con RUN_ID, no un job modificado.
