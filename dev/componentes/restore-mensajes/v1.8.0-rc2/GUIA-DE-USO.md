# Guía de uso por fases — restore-mensajes 1.8.0-rc2

## 1. Objetivo, límites y preparación

Operar directamente la CLI existente con scripts Bash pequeños y un archivo de
variables por operación. Los ejemplos incluidos son ficticios, de laboratorio,
y no importan contactos, calendarios o configuración: solo mensajes a cuentas existentes.
No se necesita instalar un wrapper Python adicional. La biblioteca comun.bash solo
carga configuración confiable y comprueba rutas/versión; no implementa un restaurador.
También puede ejecutar directamente los comandos de cada fase desde una sesión
con las mismas variables, respetando todos los controles.

Ubuntu y Python >=3.10; operador root, órdenes Zimbra como zimbra por el motor.
Instalar el componente completo, verificando SHA256SUMS interno y checksum externo
del paquete obtenido por canal confiable. No ejecutar entradas fuente de dev/ como
si fueran instalación ni sustituir un motor activo. La ruta CLI debe apuntar al
.py instalado de 1.8.0-rc2. Si se usa launcher de bundle, comprobar qué versión fija;
el bundle conserva su composición. Consulta la instalación independiente en [Recuperación de ejecución](RECUPERACION-DE-EJECUCION.md#instalación-independiente).

Matriz incluida: Ubuntu 24.04 x86_64/amd64, nodo único mailbox destino FOSS
10.1.20 GA4876 Ubuntu24; orígenes FOSS 8.8.15 GA4179 Ubuntu20 P45/P46/P47 o
GA3869 Ubuntu18 P45. Una matriz externa no amplía por sí misma la certificación.
Zimbra 8.8 es heredado: aislar y controlar su exposición según el sitio.
Producción está bloqueada por código, incluso si se edita environment en la matriz;
no identificar un servidor productivo como lab para continuar. Esta revisión es
documental, no una habilitación de producción.

Antes de crear el plan, registrar fuera de Git: hostname -f, /etc/os-release,
uname/kernel/arquitectura, zmcontrol -v y status como zimbra, servicios habilitados,
topología/roles, puertos en escucha, espacio e inodos por FS, hora y sincronización,
firewall y backend/log source de Fail2ban. Detectar el estado real, no usar valores
históricos. Validar cuentas destino existentes y permisos, cuota y espacio físico.

Definir checkpoint externo recuperable y su procedimiento de restauración, RPO/RTO,
ventana y responsable. El identificador no crea ni prueba un snapshot. Para añadir
N días después del full, tomar un checkpoint posterior al full y anterior al delta,
considerando el correo nuevo y la posible indisponibilidad de una reversión.

## 2. Variables por operación

Sí conviene mantener el archivo de variables. Una sola asignación de CLI, un solo
nombre de plan y un único journal por operación evitan ambigüedades. No reutilizar
rutas del full para un backup de N días; RESTORE_ID ahora forma parte de RUN_DIR.
No cambiar selección, respaldo, matriz ni rutas una vez generado/iniciado el plan.
CHECKPOINT_ID/APPROVER/WINDOW_ID deben describir la ejecución actual; si cambia la
ventana generar precheck nuevo, conservar el anterior y apuntar PRECHECK al nuevo.

El archivo es código Bash, no un manifest recibido del backup. Solo usar uno local,
revisado por el operador, root:root 0600 y directorio 0700, sin padres escribibles por
otros ni enlaces. No incluir claves, contraseñas ni tokens. No usar source sobre
archivos no confiables; los permisos no sustituyen revisión del contenido. Todos
los scripts y comun.bash también deben ser locales revisados y protegidos root:root,
0700, en una ruta administrada por root, sin enlaces ni padres escribibles por otros.

Copiar examples/fases/ a una ruta nueva del operador, por ejemplo
/opt/backup_tools/scripts/restore/DEMO-8DIAS-001/. Copiar la plantilla como
variables_restauracion.txt, editar y aplicar los permisos indicados. Los padres de
/opt/backup_tools/operaciones/restore deben existir y estar protegidos. No sobrescribir
scripts/configuración de otra operación. No ejecutar directamente la plantilla.

```bash
# Plantilla ficticia: copiar, revisar y proteger root:root 0600.
# No contiene secretos. Este archivo es código Bash: nunca cargar uno no confiable.
CLI="/opt/backup_tools/componentes/restore-mensajes/v1.8.0-rc2/zimbra_mailbox_restore.py"
MATRIX="/opt/backup_tools/componentes/restore-mensajes/v1.8.0-rc2/config/restore/mailbox-compatibility-v1.json"
BACKUP_DIR="/mnt/respaldos/BK-EJEMPLO-001"
BACKUP_ID="${BACKUP_DIR##*/}"
RESTORE_ID="DEMO-8DIAS-001"
RUN_DIR="/opt/backup_tools/operaciones/restore/$RESTORE_ID"
REPORT_DIR="$RUN_DIR/informes"
WORK_ROOT="$RUN_DIR/trabajo"
PLAN="$REPORT_DIR/plan.json"
PRECHECK="$REPORT_DIR/precheck.json"
JOURNAL="$WORK_ROOT/mensajes.jsonl"
# Elegir solo uno: domain, account, accounts-file, account-map-file.
SELECTOR="domain"
SELECTION="example.test"
MESSAGE_SCOPE="last-n-days"
DAYS=8
MAX_CHANGES=295
ENVIRONMENT="lab"
# 1 solo tras aceptar estas excepciones en un laboratorio autorizado.
ACCEPT_UNSIGNED_LAB=0
EXPERIMENTAL_MIGRATION_LAB=0
# Completar antes de precheck con referencias reales, sin secretos ni PII.
CHECKPOINT_ID=""
APPROVER=""
WINDOW_ID=""
```

El ejemplo tiene N=8 y máximo 295 cambios, pero dominio/ID/rutas son ficticios.
Para el perfil experimental y backup sin firma, solo tras aceptación explícita en
laboratorio, poner EXPERIMENTAL_MIGRATION_LAB=1 y ACCEPT_UNSIGNED_LAB=1. Con cero,
el programa debe bloquear esos casos. No añadir excepciones si no corresponden.

| Caso | Variables antes de generar plan |
| --- | --- |
| Full | MESSAGE_SCOPE="full"; DAYS=0 (el script no pasa --days); RESTORE_ID nuevo. |
| Ocho días | MESSAGE_SCOPE="last-n-days"; DAYS=8; el backup debe haber capturado exactamente ocho días. |
| Una cuenta | SELECTOR="account"; SELECTION="ana@example.test"; MAX_CHANGES=1. |
| Dominio | SELECTOR="domain"; SELECTION="example.test"; límite revisado antes del GO. |
| Lista | SELECTOR="accounts-file"; SELECTION ruta absoluta privada UTF-8/LF, una dirección por línea; blancos y # admitidos. |
| Mapa | SELECTOR="account-map-file"; SELECTION ruta privada, dos columnas origen destino, cabecera opcional; sin origen/destino repetido. |

last-n-days no recorta un full ni calcula desde la fecha actual: exige el N que ya
capturó el backup. El plan registra referencia temporal de metadatos; revisar también
cut_off_utc y los criterios de captura. El respaldo puede haberse capturado en momentos
distintos por buzón y no contiene correo posterior a su captura. Solapamiento con
full puede duplicar mensajes; skip no es deduplicación global por Message-ID.

## 3. Cómo ejecutar los scripts

Todos aceptan como primer argumento la ruta absoluta del archivo de variables:

```bash
bash /opt/backup_tools/scripts/restore/DEMO-8DIAS-001/10-inspect.sh \
  /opt/backup_tools/scripts/restore/DEMO-8DIAS-001/variables_restauracion.txt
```

Cambiar el nombre del script para cada fase. Ejecutar uno a uno, revisar salida,
código de retorno e informe antes del siguiente. No lanzar la secuencia desatendida,
no usar set -x, no encadenar restore tras un precheck fallido. Los scripts usan
set -Eeuo pipefail, umask 077 y llamadas sin eval. El motor toma locks, valida
entradas, controla capacidad/temporales y aplica timeouts; no añadir bucles de
reintento de importación. Inspección y planificación pueden recorrer todo el conjunto.

La biblioteca compartida de los ejemplos contiene las comprobaciones comunes:

```bash
#!/usr/bin/env bash
# Biblioteca de ejemplos; cargar únicamente desde scripts locales revisados.
set -Eeuo pipefail
IFS=$'\n\t'
umask 077

fail() { printf '%s\n' "$1" >&2; exit 2; }
[[ "$EUID" -eq 0 ]] || fail 'Ejecutar como root en Ubuntu.'
for dependency in python3 stat dirname date; do
  command -v "$dependency" >/dev/null || fail 'Falta una dependencia requerida.'
done
CONFIG="${1:?Indique la ruta absoluta del archivo de variables revisado}"
[[ "$CONFIG" == /* && -f "$CONFIG" && ! -L "$CONFIG" ]] || fail 'Configuración absoluta regular requerida.'
[[ "$(stat -c '%u:%a' -- "$CONFIG")" == '0:600' ]] || fail 'Configuración requiere root y modo 0600.'
# Revisar todos los padres: sin enlaces, root y sin escritura de grupo/otros.
parent="$(dirname -- "$CONFIG")"
[[ "$(stat -c '%a' -- "$parent")" == '700' ]] || fail 'Directorio de configuración requiere 0700.'
while :; do
  [[ -d "$parent" && ! -L "$parent" ]] || fail 'Padre inválido o enlace en configuración.'
  [[ "$(stat -c '%u' -- "$parent")" == 0 ]] || fail 'Padres deben pertenecer a root.'
  mode="$(stat -c '%a' -- "$parent")"
  (( (8#$mode & 8#022) == 0 )) || fail 'Padre escribible por grupo/otros.'
  [[ "$parent" == / ]] && break
  parent="$(dirname -- "$parent")"
done
# Solo un archivo LOCAL revisado; los permisos no prueban que su contenido sea seguro.
# shellcheck disable=SC1090
source "$CONFIG"
for name in CLI MATRIX BACKUP_DIR BACKUP_ID RUN_DIR REPORT_DIR WORK_ROOT PLAN PRECHECK JOURNAL; do
  [[ -n "${!name:-}" ]] || fail "Falta variable $name."
done
for name in CLI MATRIX BACKUP_DIR RUN_DIR REPORT_DIR WORK_ROOT PLAN PRECHECK JOURNAL; do
  [[ "${!name}" == /* ]] || fail "Ruta absoluta requerida en $name."
done
[[ "$REPORT_DIR" == "$RUN_DIR/informes" && "$WORK_ROOT" == "$RUN_DIR/trabajo" ]] || fail 'Rutas ajenas a RUN_DIR.'
[[ "$PLAN" == "$REPORT_DIR/plan.json" && "$JOURNAL" == "$WORK_ROOT/mensajes.jsonl" ]] || fail 'Plan/journal ajenos a operación.'
[[ "$(dirname -- "$PRECHECK")" == "$REPORT_DIR" ]] || fail 'Precheck ajeno a informes.'
[[ -f "$CLI" && -f "$MATRIX" ]] || fail 'Motor o matriz ausentes.'
[[ "$(python3 "$CLI" --version)" == '1.8.0-rc2' ]] || fail 'Versión del motor distinta de 1.8.0-rc2.'
STAMP="$(date -u +%Y%m%dT%H%M%S)-$$"
load_plan_hash() {
  PLAN_HASH="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["plan_sha256"])' "$PLAN")"
  [[ "$PLAN_HASH" =~ ^[0-9a-f]{64}$ ]] || fail 'Hash de plan inválido.'
}
```

Cada script completo distribuido en examples/fases/ comienza con este encabezado:

```bash
#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'
umask 077
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
# Biblioteca local revisada y protegida, instalada junto a este script.
# shellcheck source=./comun.bash
source "$SCRIPT_DIR/comun.bash" "${1:?Indique archivo de variables absoluto}"

```

Las secciones siguientes muestran el cuerpo que ya está incluido en cada archivo;
no es necesario copiarlo a otro programa. Los nombres con STAMP evitan sobrescribir
reportes; plan y referencia PRECHECK se mantienen estables para fases posteriores.

## Preparación única

Crea RUN_DIR/informes/trabajo privados, sin tocar Zimbra. No es una de las seis fases. Si ya existen, conservar e investigar; no borrar ni reiniciar la operación.

Archivo: `examples/fases/00-preparar.sh`.

```bash
# Los padres de RUN_DIR deben existir y estar protegidos; no usar mkdir -p.
# Falla si la operación ya existe. No repetir sobre una operación iniciada.
mkdir -m 0700 -- "$RUN_DIR" "$REPORT_DIR" "$WORK_ROOT"
```

## Fase 1 — Inspección

Valida estructura, catálogo, estados e integridad; informa cobertura y tamaños fuente. No modifica buzones. No demuestra por sí sola recuperabilidad integral.

Archivo: `examples/fases/10-inspect.sh`.

```bash
python3 "$CLI" inspect \
  --backup-dir "$BACKUP_DIR" --source-backup-id "$BACKUP_ID" \
  --output "$REPORT_DIR/inspect-$STAMP.json" \
  --progress-log "$REPORT_DIR/avance-inspect-$STAMP.jsonl"
```

## Fase 2 — Planificación

Lee los metadatos del respaldo y valida selector, alcance, política de laboratorio, matriz y perfil del destino antes de recorrer los artefactos. En modo estricto también comprueba el límite de cambios con el inventario. La recuperación parcial determina las cuentas elegibles durante la validación del respaldo.

Luego verifica los artefactos, vuelve a consultar destino y matriz, calcula capacidad por sistema de archivos con margen mínimo de 30% y guarda un plan inmutable. Si falla la comprobación inicial, conserva el log y corrige la configuración. Repite `20-plan.sh` para crear un plan nuevo. Revisa `plan_status`, acciones, exclusiones y capacidad antes de `precheck`.

Los planes nuevos guardan un resumen de capacidad por cuenta y bloque del destino. Puedes seleccionar el dominio completo si el límite de cambios aprobado cubre su alcance. `precheck` y `resume` recalculan con el espacio libre actual. Si el almacenamiento requiere un tamaño de bloque ausente en el plan, concilia primero cualquier importación previa y usa una operación nueva. Consulta los [detalles de capacidad](CAPACIDAD.md).

Para repetir en laboratorio el perfil P45 a 10.1.21 del bundle `1.1.0-rc2`, usa el componente independiente y sus propios scripts de `examples/fases/`. Prepara un `RUN_DIR` nuevo. En el archivo privado de variables de esa operación, fija las rutas y la aceptación del perfil experimental como sigue. La matriz alternativa es una copia del ZIP del bundle. La coincidencia sigue exigiendo Ubuntu `24.04`, arquitectura `x86_64` o `amd64`, nodo único y rol `mailbox`.

```bash
CLI="/opt/backup_tools/componentes/restore-mensajes/v1.8.0-rc2/zimbra_mailbox_restore.py"
MATRIX="/opt/backup_tools/componentes/restore-mensajes/v1.8.0-rc2/config/restore/matriz-mensajes-1.1.0-rc2.json"
ENVIRONMENT=lab
EXPERIMENTAL_MIGRATION_LAB=1
```

El respaldo cuya autenticidad no pueda verificarse requiere `ACCEPT_UNSIGNED_LAB=1` solo si se comprobó su procedencia por un canal confiable y el operador autorizó la excepción. Mantén los valores del respaldo y del alcance propios de la nueva operación. Los scripts de este release comprueban `1.8.0-rc2`, mientras que los del bundle instalado comprueban la versión fijada por su composición.

Archivo: `examples/fases/20-plan.sh`.

```bash
[[ "${ENVIRONMENT:-}" == lab ]] || fail 'Esta versión solo admite lab; no reclasificar producción.'
case "${SELECTOR:-}" in
  domain|account|accounts-file|account-map-file) selector=("--$SELECTOR" "$SELECTION") ;;
  *) fail 'Selector inválido.' ;;
esac
case "${MESSAGE_SCOPE:-}" in
  full) scope=(--messages full) ;;
  last-n-days)
    [[ "${DAYS:-}" =~ ^[1-9][0-9]*$ ]] || fail 'DAYS debe ser positivo.'
    scope=(--messages last-n-days --days "$DAYS") ;;
  *) fail 'MESSAGE_SCOPE debe ser full o last-n-days.' ;;
esac
[[ "${MAX_CHANGES:-}" =~ ^[1-9][0-9]*$ ]] || fail 'MAX_CHANGES debe ser positivo.'
exceptions=()
case "${ACCEPT_UNSIGNED_LAB:-0}" in
  0) ;; 1) exceptions+=(--accept-unsigned-backup-lab) ;; *) fail 'Excepción unsigned debe ser 0 o 1.' ;;
esac
case "${EXPERIMENTAL_MIGRATION_LAB:-0}" in
  0) ;; 1) exceptions+=(--experimental-migration-lab) ;; *) fail 'Excepción experimental debe ser 0 o 1.' ;;
esac
python3 "$CLI" plan \
  --backup-dir "$BACKUP_DIR" --source-backup-id "$BACKUP_ID" \
  "${selector[@]}" "${scope[@]}" --components none \
  --environment "$ENVIRONMENT" --max-changes "$MAX_CHANGES" \
  "${exceptions[@]}" --compatibility "$MATRIX" --work-root "$WORK_ROOT" \
  --output "$PLAN" --progress-log "$REPORT_DIR/avance-plan-$STAMP.jsonl"
```

## Fase 3 — Comprobación previa

Comprueba el hash del plan, los metadatos, el catálogo declarado, el destino, las cuentas y la capacidad, y registra checkpoint, aprobador y ventana. Los checksums completos se verifican en `plan`. El precheck inicial prueba la preparación de artefactos cifrados. Para repetir, elige otro `PRECHECK` dentro de `REPORT_DIR` y conserva el anterior.

`restore` y `resume` reutilizan la evidencia del precheck y vuelven a consultar las condiciones del destino. Antes de importar una cuenta, el motor compara su artefacto con el SHA-256 fijado en el plan. Si cambió el archivo, detiene esa importación. Conserva el directorio del respaldo y los archivos de la operación hasta completar la verificación.

Archivo: `examples/fases/30-precheck.sh`.

```bash
load_plan_hash
: "${CHECKPOINT_ID:?Indique checkpoint real}" "${APPROVER:?Indique aprobador}" "${WINDOW_ID:?Indique ventana actual}"
python3 "$CLI" precheck \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --checkpoint-id "$CHECKPOINT_ID" --approver "$APPROVER" --window-id "$WINDOW_ID" \
  --compatibility "$MATRIX" --work-root "$WORK_ROOT" --output "$PRECHECK" \
  --progress-log "$REPORT_DIR/avance-precheck-$STAMP.jsonl"
```

## Fase 4 — Importación

Revalida controles y muestra resumen con la frase RESTAURAR seguida del hash real. Confirmar manualmente después de revisarlo. Registra running antes de importar y restored al retorno correcto; origen vacío puede finalizar verified/source-empty-noop. Detiene nuevas unidades al alcanzar el límite de errores (por defecto 1).

Archivo: `examples/fases/40-restore.sh`.

```bash
load_plan_hash
# No automatizar la frase de confirmación: revisar el resumen del motor.
python3 "$CLI" restore \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$PRECHECK" --journal "$JOURNAL" \
  --progress-log "$REPORT_DIR/avance-restore-$STAMP.jsonl"
```

## Fase 5 — Verificación funcional

Consulta búsqueda de mensajes (hasta un resultado) y carpetas para unidades restored/verified, registra verified o failed en el journal. No compara todos los mensajes ni certifica conteos/adjuntos. Puede terminar 0 sin verificar pendientes: siempre conciliar después.

Archivo: `examples/fases/50-verify.sh`.

```bash
load_plan_hash
python3 "$CLI" verify \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" --journal "$JOURNAL" \
  --output "$REPORT_DIR/verify-$STAMP.json" \
  --progress-log "$REPORT_DIR/avance-verify-$STAMP.jsonl"
```

## Fase 6 — Conciliación

Genera resumen y unidades por estado del plan/journal, con cobertura y exclusiones. Revisar pending/running/failed/blocked y exclusiones; 0 solo significa informe generado. No cuenta íntegramente mensajes destino.

Archivo: `examples/fases/60-reconcile.sh`.

```bash
load_plan_hash
python3 "$CLI" reconcile \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" --journal "$JOURNAL" \
  --output "$REPORT_DIR/reconcile-$STAMP.json"
```

## Consulta auxiliar — Estado

Solo consulta estado lógico, además de locks/logs que pueda escribir el motor; no importa. Consultar ante interrupción antes de decidir una reanudación.

Archivo: `examples/fases/70-status.sh`.

```bash
load_plan_hash
python3 "$CLI" status \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" --journal "$JOURNAL"
```

## Recuperación auxiliar — Continuar

No ejecutar automáticamente. Mantiene plan/precheck/journal originales, omite restored/verified y continúa pendientes. No reanuda dentro del buzón; running/failed requieren investigación.

Archivo: `examples/fases/80-resume.sh`.

```bash
load_plan_hash
# Ejecutar solo tras investigar estado; no es el siguiente paso automático.
python3 "$CLI" resume \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$PRECHECK" --journal "$JOURNAL" \
  --progress-log "$REPORT_DIR/avance-resume-$STAMP.jsonl"
```

## Recuperación auxiliar — Documentar rollback

Solo escribe un plan que remite al checkpoint externo y runbook aprobado. No restaura snapshots ni elimina mensajes. No revertir a ciegas un snapshot global con correo nuevo.

Archivo: `examples/fases/90-rollback-plan.sh`.

```bash
load_plan_hash
: "${CHECKPOINT_ID:?Indique checkpoint real}"
python3 "$CLI" rollback-plan \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" --checkpoint-id "$CHECKPOINT_ID" \
  --output "$REPORT_DIR/rollback-$STAMP.json"
```

## Progreso, tiempos y códigos de retorno

stderr contiene progreso; stdout entrega datos/resultados. Los logs de progreso
son privados y usan schema restore-progress-v2; journal/reportes pueden contener
identidades. current/total indica posición en el recorrido, no importaciones
completadas; validadas corresponde a comprobaciones de esa etapa. Un 100% de
SHA-256 corresponde a un archivo. Importadas y verificadas no se suman como cuentas
únicas. Heartbeat solo prueba que la CLI vive, no avance interno de mailboxd.

Los logs de ejemplo tienen timestamp UTC/PID. Se puede observar uno con tail -f
sobre su ruta real. No hay ETA global fiable ni rotación automática. El parámetro
--progress-stall-seconds 300 (60..86400) ajusta aviso sin reiniciar/cancelar/reintentar.
La llamada de importación tiene timeout 7200 s; otras operaciones tienen sus propios
límites. No es un plazo para la operación completa. Una espera larga exige revisar
CPU, disco, espacio/inodos, procesos, servicios, cola y logs antes de intervenir.

| Código | Interpretación |
| --- | --- |
| 0 | Fase completada; leer informe. status/reconcile no certifican ausencia de pendientes; verify solo comprueba las unidades elegibles. |
| 2 | Argumentos inválidos, bloqueo, error o fallos/incompletitud. resume individual o con diferidas puede terminar 2 aunque haya terminado su trabajo ejecutable. |
| 130 | Ctrl+C durante restore/resume; resultado posiblemente incierto. Investigar antes de repetir. |

Los códigos anteriores corresponden al motor. Un error previo del shell (archivo
ausente, variable requerida vacía o mkdir fallido) puede devolver otro código no cero;
no continuar tras ese fallo.

## Errores y resolución

| Situación | Comprobación y respuesta |
| --- | --- |
| No existe una fila exacta y admisible | Comparar perfil/versión fuente, versión destino exacta, Ubuntu, arquitectura, rol y topología. Sin --experimental-migration-lab todas las filas experimental-lab-only se descartan. No falta una fila para N días. |
| Matriz externa con compatible_restore_versions | Ese campo informativo no participa en match_compatibility del motor actual; no explica por sí solo el rechazo. release es etiqueta, no prueba de admisibilidad. |
| production rechazado | Existe un control explícito lab en build_plan, además de la matriz. No reclasificar el entorno ni prometer habilitación productiva con una edición de JSON. |
| Respaldo sin firma | Verificar procedencia; la aceptación explícita solo existe para laboratorio. Integridad SHA-256 no demuestra autoría. |
| --days no coincide | Usar N exacto capturado; no filtrar un full ni aumentar N para recuperar correo ausente. |
| Cuenta/selección/límite incorrectos | Revisar existencia en destino, archivos de selección y max-changes. Cambiar alcance exige operación/plan nuevos, sin repetir importaciones previas inciertas. |
| Checksums, TGZ o metadatos inválidos | Preservar evidencia, volver a copiar/verificar desde origen confiable; no editar catálogo, manifest o .ok para eludir validación. |
| GPG no descifra | Revisar agente, clave autorizada y permisos sin pasar passphrase en argumentos; capacidad indeterminada bloquea. |
| Espacio/inodos insuficientes o layout desconocido | Revisar cada FS incluido /tmp, trabajo, volúmenes e índices/DB. No reducir margen mínimo de 30%. Si solo libera espacio, precheck puede reevaluar el plan medido conservado; si cambia método, selección o topología, operación nueva. |
| Permisos/ruta/versión | Ruta CLI absoluta al componente instalado completo; directorios privados del operador. root llama a zimbra mediante el motor. No ejecutar todo como zimbra para eludir permisos. |
| Salida ya existe | No se sobrescribe evidencia. Crear nombre de informe nuevo; no borrar plan/journal para volver a empezar. PRECHECK debe apuntar al reporte nuevo correcto. |
| Plan/hash/precheck/journal ajenos o modificados | Revisar referencias originales y motor exacto. No editar hash/cadena ni regenerar plan sobre operación iniciada. La excepción de 1.7.2 clásico es acotada, no general. |
| Servicios caídos o perfil cambió | Revisar descubrimiento y logs; después de corregir condiciones, renovar precheck si corresponde. Cambios reales de perfil/topología requieren plan nuevo y conciliación previa. |
| Lock activo | Identificar proceso/operación; no borrar el lock ni iniciar otra importación concurrente sobre las mismas cuentas. |
| running/failed/timeout/desconexión | Investigar journal, cliente y ejecución interna de mailboxd; un cliente ausente no prueba que Zimbra terminó. No repetir importación por faltar un evento final. |
| verify failed | Revisar exit_codes, consultas y servicio; no es prueba de que la importación no ocurrió. fix no admite fallos originados en verify. |
| Resultado 2 con diferidas o resume --account | Revisar estado GLOBAL y reporte de diferidas; no implica necesariamente fallo de la cuenta recién ejecutada. |

## Recuperación de una ejecución interrumpida

No editar/borrar eventos del journal. Consultar status y reconcile con el motor y
referencias originales, preservar evidencia privada. Un estado restored/verified
se omite al continuar. Para diferir importaciones running/failed y avanzar solo las
pendientes no iniciadas, decisión explícita tras investigar:

```bash
python3 "$CLI" resume \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$PRECHECK" --journal "$JOURNAL" --defer-uncertain
```

No marca las diferidas como éxito; devuelve 2 mientras quede trabajo global sin
resolver. Reintento de una importación incierta de mensajes requiere fix; no aplica
a unidades terminadas, journal corrupto, fallo de verify ni trust-prevalidated.
Primero dry-run (variables cargadas en sesión confiable y PLAN_HASH leído del plan):

```bash
python3 "$CLI" fix \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$PRECHECK" --journal "$JOURNAL" \
  --account ana@example.test --retry-policy skip --dry-run
```

Antes de apply: respaldo recuperable del estado actual del buzón, ensayo de skip
con build/TGZ representativos y comprobación externa de ausencia de importación
activa, incluida mailboxd. El motor ve locks y clientes locales /proc, no garantiza
esa ausencia interna. Operador/motivo sin secretos ni PII. Ejemplo ficticio explícito,
no parte de la secuencia normal ni de los scripts automáticos:

```bash
ACCOUNT_ID=ID-REAL-DEL-PLAN
python3 "$CLI" fix \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$PRECHECK" --journal "$JOURNAL" \
  --account-id "$ACCOUNT_ID" --retry-policy skip \
  --operator operador-autorizado --reason interrupcion-controlada \
  --confirm-no-active-import \
  --confirmation "FIX $PLAN_HASH $ACCOUNT_ID" --apply
```

fix no importa ni borra mensajes: preserva copia privada del journal y anexa una
transición pending encadenada. No suprime evidencia de la importación anterior.
Después continuar solo con este motor, conservando el mismo plan/precheck/journal:

```bash
python3 "$CLI" resume \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$PRECHECK" --journal "$JOURNAL" --account ana@example.test
```

Reanuda el lote después de autorizar las unidades correspondientes y conciliar el
estado del journal con el destino. Consulta la matriz en
[compatibilidad](COMPATIBILIDAD.md) para interpretar planes y prechecks anteriores.
Conserva el motor de origen para recuperar una operación iniciada. Si aplicaste
`fix`, conserva el motor que escribió los eventos de reintento. La reanudación
opera por buzón y requiere intervención del operador tras reiniciar.

## Backups parciales y modos avanzados

El modo estricto exige conjunto coherente y completo. --recover-ok-accounts en
inspect Y plan permite rescatar cuentas OK de un conjunto 2.5.x parcial coherente;
las otras quedan excluidas explícitamente, no exitosas. No combinar con mapped-only.
La política queda fijada en plan; no repetir flags de selección en restore.

Una copia física parcial estricta requiere metadatos globales originales, inventario,
catálogo, manifest, RUN_CONFIG.tsv, RUN_STATE y estados/markers; conservar bundle y
sidecar de cada origen seleccionado. Añadir --account-map-file RUTA --mapped-only
a inspect; plan usa el mismo mapa y --mapped-only. Sin ese flag inspect no admite
mapa. No exige artefactos de cuentas ajenas, pero quedan no verificadas; no declarar
whole-set verified. El mapa no crea cuentas ni transforma encabezados de mensajes.

El modo opcional --operation usa init para crear descriptor en raíz nueva y padre
privado; no mezclarlo con el flujo explícito de esta guía a mitad de operación:

```bash
OP=/opt/backup_tools/operaciones/restore/DEMO-DESCRIPTOR-001/operation.json
python3 "$CLI" init --operation "$OP" \
  --backup-dir "$BACKUP_DIR" --source-backup-id "$BACKUP_ID" --compatibility "$MATRIX"
python3 "$CLI" inspect --operation "$OP"
python3 "$CLI" plan --operation "$OP" --domain example.test \
  --messages last-n-days --days 8 --components none --environment lab --max-changes 295 \
  --experimental-migration-lab --accept-unsigned-backup-lab
python3 "$CLI" precheck --operation "$OP" \
  --checkpoint-id "$CHECKPOINT_ID" --approver "$APPROVER" --window-id "$WINDOW_ID"
# Solo después de revisar los informes y el resumen de confirmación:
python3 "$CLI" restore --operation "$OP"
python3 "$CLI" status --operation "$OP"
python3 "$CLI" verify --operation "$OP"
python3 "$CLI" reconcile --operation "$OP"
python3 "$CLI" rollback-plan --operation "$OP" --checkpoint-id "$CHECKPOINT_ID"
```

El descriptor fija backup/matriz/trabajo/informes; reportes posteriores son únicos y
restore toma el precheck más reciente. init no valida profundamente todo el backup
ni acredita autorización/checkpoint. Fases se ejecutan por separado con revisión;
no ejecutar este ejemplo alternativo sobre buzones ya importados como ensayo.

## Cierre, retención y rollback

Criterios de cierre: reportes conservados, sin unidades no resueltas, exclusiones y
cobertura explícitas, muestras de carpetas/fechas/mensajes/adjuntos, servicios y cola
saludables y envío/recepción interno/externo según rol. verify y reconcile no prueban
igualdad exhaustiva ni ausencia de duplicados. No sumar contadores de estados como
conteos de mensajes ni interpretar un contador del manifiesto aislado como completitud.

Guardar operación, configuración, reportes y journal 0700/0600, fuera de Git,
con respaldo cifrado, acceso mínimo y retención aprobada. Logs sin rotación automática:
prever espacio. Temporales del motor se limpian normalmente; SIGKILL puede dejar restos.
Inspeccionar rutas reales antes de limpieza manual; no usar rm -rf con variables.

Rollback utilizable depende del checkpoint externo y runbook previamente probado,
con alcance por buzón o sistema, responsables, ventana y tratamiento del correo nuevo.
Detener nuevas importaciones, preservar evidencia, ejecutar recuperación autorizada
y validar servicios/correo. rollback-plan solo escribe esa referencia; no la ejecuta.
Cambiar/volver de versión del programa tampoco revierte mensajes. No restaurar un
snapshot global sin evaluar los datos nuevos ni borrar eventos para fingir reversión.

## Validación de los ejemplos

Usa `python3 "$CLI" status --help` y `python3 "$CLI" resume --help` para ver los
argumentos de una operación con rutas explícitas o descriptor `--operation`.
En el directorio `examples/fases`, estos ejemplos usan un archivo local de variables revisado:

```bash
bash 05-init-descriptor.sh "$CFG" /ruta/privada/nueva/operation.json
bash 75-fix-diagnostico.sh "$CFG" ana@example.test
```

El primero inicializa una raíz nueva para el flujo con descriptor. El segundo usa
`fix --dry-run` con las rutas explícitas de un plan y precheck existentes. Para
correo completo usa la [plantilla full](examples/fases/variables-completo.example.txt).
Para N días usa la [plantilla por días](examples/fases/variables_restauracion.example.txt).

Ejemplos para Ubuntu, no para ejecución con PowerShell. Guardar LF y UTF-8 sin BOM.
Comprobar bash -n y ShellCheck antes de trasladarlos, y validar el flujo con fixtures
simulados antes del servidor. No probar importaciones mutantes como validación
estática. Consulta el [informe de validación](VALIDACION-1.8.0-RC2.md).
Esta guía y los scripts no amplían compatibilidad ni soporte de producción.
