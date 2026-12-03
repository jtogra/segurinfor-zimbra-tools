# Progreso por corrida — 1.8.0-rc2

Todas las fases, incluido resume, emiten avisos humanos por stderr y eventos JSONL
privados. stdout conserva su contrato. El avance no sustituye journal, plan,
verificación del destino ni confirmación de importación.

## Uso y consulta

```bash
umask 077
install -d -m 0700 /opt/backup_tools/informes/avance-mensajes
python3 "$CLI" inspect --operation "$OP" \
  --progress-interval 5 \
  --progress-log /opt/backup_tools/informes/avance-mensajes/inspect-001.jsonl
# En otra sesión autorizada, mientras corre:
tail -f /opt/backup_tools/informes/avance-mensajes/inspect-001.jsonl
```

El archivo debe ser nuevo; su padre existente, privado y propiedad del operador.
En Linux se exige ausencia de permisos para grupo/otros. Se crea con 0600.
Sin --progress-log se crea un directorio temporal privado único y se anuncia la
ruta por stderr. No se elimina automáticamente: copiarlo a evidencia cifrada si
se necesita conservar; la política del sistema puede limpiar temporales.
Preferir una ruta persistente explícita para investigaciones largas.

--progress-interval admite 1..300 segundos (predeterminado 5). El límite aplica a
avisos periódicos y lecturas SHA-256; los cambios de etapa/unidad se notifican
inmediatamente. Por ello muchos archivos pequeños generan más eventos.
No se limita el tamaño acumulado: prever espacio y retención de los registros.
No hay rotación automática durante una corrida ni limpieza de evidencia.

## Interpretación

- phase: comando invocado; activity: suboperación actual.
- current/total: posición de cuenta o unidad, no mensajes importados.
- bytes/total_bytes/percent: avance del archivo SHA-256 actual, no del respaldo entero.
- elapsed_seconds: tiempo desde inicio de corrida.
- activo: proceso CLI vivo; no garantiza que Zimbra avance ni que haya importado.
- resultado-unidad / resultado-verificacion: resultado confirmado por el motor.
- results: contadores de resultados de importación/verificación y omisiones
  emitidos en esta corrida; no es resumen global de cuentas ni de corridas previas.
- fin: retorno 0; fallo: retorno no cero; interrumpido: Ctrl+C, código 130.

La medición TGZ/GPG y la llamada zmmailbox tienen avisos de actividad mientras
bloquean; no inventan un porcentaje de mensajes. SIGTERM/SIGKILL, apagado o disco
lleno pueden impedir el evento final. No interpretar ausencia de fin como permiso
para repetir importación; consultar journal y destino.

Los eventos no incluyen rutas de artefactos, cuentas ni salidas de comandos.
Los diagnósticos y la confirmación existentes pueden contener identidades y deben
permanecer privados. El registro crece por anexión en un archivo exclusivo y no
se utiliza para decidir resume. Ante fallo de registro, investigar journal antes
de reintentar; una escritura de evidencia puede fallar después de una importación.


## Progreso descriptivo 1.7.4-rc1

Consola stderr y JSONL contienen la misma explicación en español (campo message).
Se identifican fase global, actividad, posición de cuenta/unidad, validadas cuando
se confirma su comprobación, bytes del archivo actual, tiempo total y de actividad,
y resultados confirmados en esta corrida (importadas, verificadas, omitidas, fallidas).
Sin porcentaje global ni ETA inventada. No se muestran identidades de cuentas.
Los contadores de importación y verificación son distintos; no sumarlos como buzones únicos.

--progress-stall-seconds 300 (60..86400) define el umbral de aviso de ausencia de
nuevos eventos/bytes observados. No reinicia, cancela ni repite importaciones.
Un heartbeat conserva seconds_without_evidence; no lo reinicia. El aviso no confirma
un bloqueo: una operación TGZ/GPG o zmmailbox puede trabajar sin exponer progreso.
Revisar CPU, disco, procesos, servicios y logs antes de intervenir. El timeout de
zmmailbox permanece en 7200 segundos por llamada; no es la duración de toda la corrida.
El tiempo de actividad incluye subactividades; los tiempos no se deben sumar.
JSONL usa schema restore-progress-v2; consumidores deben aceptar este esquema.
La escritura se vacía en cada evento. Mantiene log exclusivo 0600, sin rotación ni
límite automático: prever espacio y retención. stdout de datos queda intacto.
No instalar sobre una operación en curso: los planes tienen versión de motor.
Esta versión se entrega como componente independiente.
