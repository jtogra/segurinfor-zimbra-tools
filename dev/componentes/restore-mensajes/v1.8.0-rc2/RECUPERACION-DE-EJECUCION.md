# Recuperación de ejecución — 1.8.0-rc2

## Alcance
Los lectores admiten archivos históricos con los esquemas y hashes válidos descritos
en [compatibilidad](COMPATIBILIDAD.md). Conserva el motor de origen para una
operación iniciada hasta que la reanudación cruzada se verifique para ese caso.
No mezclar journals de los planes original y continuación. No ejecutar dos planes
que alcancen los mismos buzones, ni cambiar el motor de un proceso en ejecución.
Se conserva la matriz, perfiles Ubuntu/Zimbra y restricción lab del motor existente.
Esta entrega no certifica uso productivo ni verifica un checkpoint externo.
No crea snapshots ni acredita que el checkpoint declarado existe.
No incluye daemon systemd ni reanudación automática tras reinicio.

Instalar el directorio completo en una ruta nueva. Ejecutar Python 3 como root
en Ubuntu para locks y /proc. Bibliotecas estándar; comandos Zimbra se delegan a
zimbra como antes. Mantener espacio/inodos y margen 30% del plan. No reset/replace.
Ver GUIA-DE-USO.md, COMPATIBILIDAD.md, CAPACIDAD.md, PROGRESO.md y VALIDACION-1.8.0-RC2.md.

## Instalación independiente
Verificar SHA256SUMS externo del ZIP tras trasladarlo por SSH/SFTP. No sobrescribir
el launcher del bundle instalado ni sustituir su composición. El ZIP contiene v1.8.0-rc2/.

```bash
set -Eeuo pipefail
umask 077
# Desde el directorio donde copió ZIP y SHA256SUMS:
sha256sum -c restore-mensajes-v1.8.0-rc2.zip.sha256
BASE=/opt/backup_tools/componentes/restore-mensajes
install -d -m 0700 "$BASE"
test ! -e "$BASE/v1.8.0-rc2"
unzip -n restore-mensajes-v1.8.0-rc2.zip -d "$BASE"
chmod 0700 "$BASE/v1.8.0-rc2"
CLI_RECUP="$BASE/v1.8.0-rc2/zimbra_mailbox_restore.py"
python3 "$CLI_RECUP" --version
(cd "$BASE/v1.8.0-rc2" && sha256sum -c SHA256SUMS)
```

Conservar las variables PLAN, PLAN_HASH, JOURNAL y REPORT_DIR de la operación
original y la ruta de su precheck. No usar CONT_REPORT/CONT_WORK con el plan viejo.
Si tiene el plan nuevo de continuación, escoger una sola operación para ejecutar.

## 1. Consultar y continuar pendientes
Estado no mutante (salvo logs/locks):

```bash
python3 "$CLI_RECUP" status \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" --journal "$JOURNAL"
```

Continuar sin reimportar running/failed; plan y precheck originales:

```bash
python3 "$CLI_RECUP" resume \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$REPORT_DIR/precheck.json" --journal "$JOURNAL" \
  --defer-uncertain \
  --progress-log "$REPORT_DIR/avance-pendientes-$(date -u +%Y%m%dT%H%M%S)-$$.jsonl"
```

Confirmar RESTAURAR seguido del hash exacto. El precheck anterior se valida y el
motor vuelve a comprobar destino/servicios/artefactos/capacidad como en 1.7.2.
No elimina running/failed ni los presenta como completados. El resultado enumera
deferred_units y devuelve 2 si quedan unidades no terminadas en el plan completo,
incluso si todas las pendientes ejecutables terminaron. status.resume_allowed
sigue false mientras existan running/failed; el flag es una decisión explícita.

## 2. Preparar reintento de UNA cuenta
Solo importaciones messages running/failed. No admite fallos de verify, unidades
terminadas, journals corruptos/truncados ni artefactos trust-prevalidated.
Se valida estrictamente el respaldo y TGZ (puede tardar y requerir espacio).
Dry-run por defecto no anexa eventos ni importa a Zimbra:

```bash
python3 "$CLI_RECUP" fix \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$REPORT_DIR/precheck.json" --journal "$JOURNAL" \
  --account-id ID-REAL-DE-LA-CUENTA --retry-policy skip --dry-run
```

También admite --account usuario@example.test EN LUGAR de --account-id. Es el
destino exacto del plan, no una cuenta fuera de su alcance. kind solo messages.

Antes de apply, preservar el contenido actual del buzón con un respaldo recuperable
y revisar que la importación anterior ya no sigue activa en mailboxd. El programa
comprueba locks y rechaza clientes locales con postRestURL en /proc; eso NO prueba
ausencia de ejecución interna en el servidor tras desconectarse un cliente.
--confirm-no-active-import expresa la comprobación externa del operador, no una
detección automática. Si no puede asegurarlo, no aplique fix: continúe diferiendo.
Skip omite solo duplicados reconocidos por Zimbra. Probar duplicación/repetición
en build exacto y TGZ representativo antes de autorizar un reintento real.

```bash
python3 "$CLI_RECUP" fix \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$REPORT_DIR/precheck.json" --journal "$JOURNAL" \
  --account-id ID-REAL-DE-LA-CUENTA --retry-policy skip \
  --operator operador-autorizado --reason interrupcion-ctrl-c \
  --confirm-no-active-import \
  --confirmation "FIX $PLAN_HASH ID-REAL-DE-LA-CUENTA" --apply
```

Operador y motivo: identificadores sin espacios, secretos ni PII. Fix toma locks
de ejecución/cuentas/journal, copia el journal anterior a nombre exclusivo 0600,
anexa pending con enlace al evento anterior y verifica la cadena. No restaura ni
borra mensajes. Reaplicar sobre pending ya autorizado no duplica el evento.
Tras apply usar exclusivamente este motor para ese journal: la versión anterior
rechaza el nuevo estado pending explícito. Preservar copia privada según retención,
cifrado y protección externa de la operación; no incorporarla a Git.

## 3. Reintentar individualmente o en lote
Individual, manteniendo plan/precheck/journal originales:

```bash
python3 "$CLI_RECUP" resume \
  --plan "$PLAN" --plan-sha256 "$PLAN_HASH" \
  --precheck-report "$REPORT_DIR/precheck.json" --journal "$JOURNAL" \
  --account usuario@example.test \
  --progress-log "$REPORT_DIR/avance-individual-$(date -u +%Y%m%dT%H%M%S)-$$.jsonl"
```

El destino debe estar en el plan. No cambia hash ni acciones. No reintenta una
unidad incierta sin fix; no toca otras cuentas. Si quedan otras pendientes o
inciertas devuelve 2 por incompletitud GLOBAL, aun terminando esa cuenta.
Para lote después de fix, ejecutar resume sin --account. --defer-uncertain
puede mantenerse para dejar aparte otras inciertas no autorizadas.

## Verificación y rollback
Consultar status y reconcile con este motor. Reconcile ahora conserva running;
verify sigue siendo comprobación funcional básica, no inventario completo.
Comprobar histórico por carpetas/mensajes y correo nuevo sin basarse únicamente
en conteos totales. Confirmar servicios/cola/web y envío/recepción según nodo.
No declarar éxito integral si hay diferidas o falta comparación de contenido.

Antes de fix puede volver al launcher anterior sin tocar archivos. Tras fix,
conservar la nueva herramienta y detener ejecución para investigar si hay dudas.
No restaurar una copia vieja del journal tras nuevas importaciones ni borrar sus
eventos: perdería registro de cambios reales. No revertir un snapshot global con
correo nuevo. Fix erróneo requiere revisión y transición compensatoria, no editar.

Salidas: 0 para fix/status exitoso; 2 para bloqueo/incompleto; restore/resume
interrumpido por Ctrl+C devuelve 130 con resultado posiblemente incierto.
El timeout de importación heredado sigue en 7200s; no se cambió en este alcance.
