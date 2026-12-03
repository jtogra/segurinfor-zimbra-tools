# Variables de restore-configuracion

NO PROBADA: no se ha ensayado la restauración de configuración.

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
BACKUP_DIR=/opt/backup_tools/datos/configuracion/REEMPLAZAR_BACKUP_ID
REPORT_DIR=/opt/backup_tools/informes/restore/configuracion
WORK_ROOT=/opt/backup_tools/trabajo/restore/configuracion
LOG_DIR=/opt/backup_tools/logs/restore/configuracion
PLAN_FILE=/opt/backup_tools/informes/restore/configuracion/REEMPLAZAR_PLAN.json
PLAN_HASH=REEMPLAZAR_HASH_APROBADO
CHECKPOINT_ID=REEMPLAZAR_CHECKPOINT_REAL
APPROVER=REEMPLAZAR_APROBADOR
WINDOW_ID=REEMPLAZAR_VENTANA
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

MAX_CHANGES=10 en el ejemplo limita el alcance mutante; aumentar solo tras revisar
el plan completo y checkpoint. No proporciona filtro de dominio al motor1.x.
