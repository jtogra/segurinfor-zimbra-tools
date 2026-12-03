# Cambios — restore-configuracion

Integración rc4 (2026-10-31): launcher público fijado a 1.0.13, ejemplos
por fase con configuración persistente y guías autocontenidas. Motores sin cambios.
NO PROBADA: no se ha ensayado la restauración de configuración.

El historial canónico acumulado se conserva a continuación, sin editar versiones previas:

# Historial acumulado — 1.0.13

2026-10-28: contraseña temporal según política COS destino, CSPRNG y mínimos de
categorías garantizados; objetivo32 acotado a límites. MinAlpha/MinDigitsOrPuncs
incluidos. Rechazo de regex personalizados e imposibles sin ejecutar ca.
COS destino explícita desde creación, sin modificar dominios/COS/global.
Nuevo test-password-policy sin creación ni exposición del secreto. Conserva relay,
3 confirmaciones, journal y pruebas de transporte. Piloto1.0.2 incluido exige1.0.13.
72 pruebas del motor:71 correctas,1 omitida POSIX. Zimbra real pendiente. LF/sin BOM.

# Historial acumulado — 1.0.12

2026-10-28: corrige Permission denied al reabrir /dev/stdin de pipe root: relay
Python aislado como zimbra crea el pipe final. Sin shell, temporales ni secretos
en argv. Límite 16 KiB y timeout interior; códigos seguros relay.*.
Nuevo test-batch-input (solo gc default zimbraId). Piloto individual 1.0.1 incluido
con guía: requiere motor1.0.12. Mantiene 3 confirmaciones, postcondición locked+ID,
interpretación de errores y gates. 60 pruebas: 59 correctas, 1 omitida POSIX.
Ubuntu/Zimbra 1.0.12 pendientes. Guías completas LF/sin BOM.

# Historial acumulado — 1.0.11

2026-10-28: creación/hash por batch -f /dev/stdin + exit, sin edición/historial.
Detecta errores internos con retorno 0, códigos catalogados y fallos de sintaxis.
Exige lectura locked+UUID antes de COS/atributos; no crea dependencias globales.
Etapa/código seguros en eventos, consola y journal sin registrar respuestas crudas.
Consultas solo consideran NO_SUCH_* esperado como ausencia. Conserva confirmación
con tres intentos y guías completas. Sin reparar/eliminar cuentas automáticamente.
55 pruebas: 54 correctas y 1 omitida POSIX. Ubuntu/Zimbra real pendiente. LF/sin BOM.

# Historial acumulado — 1.0.10

2026-10-28: conserva tres intentos de 1.0.9. Comparación semántica acotada:
RESTAURAR + separadores horizontales permitidos + hash ASCII completo; retira solo
envolturas de pegado pareadas. Diagnóstico categórico sin registrar entrada.
Consultas/preflight usan DEVNULL, órdenes con input explícito conservan PIPE.
Nuevo test-confirmation sin backup ni Zimbra. No se afirma causa exacta del caso
reportado; pruebas terminal real pendientes. Guías autocontenidas actualizadas.
Validación local: 45 pruebas, 44 correctas y 1 omitida POSIX. LF/sin BOM.

# Historial acumulado — 1.0.9

2026-10-28: hasta tres intentos de confirmación exacta dentro del mismo restore.
Una aceptación basta; no se repiten las consultas entre intentos. Tercer fallo o
EOF cancelan sin mutaciones Zimbra; Ctrl+C conserva tratamiento existente.
Eventos de aceptación/rechazo/cancelación sin registrar entrada. Guía completa
actualizada y duplicada. Sin modo desatendido ni --resume. LF/sin BOM.

# Historial acumulado — 1.0.8

2026-10-27: eventos JSONL por ejecución en /opt/backup_tools/logs/restore,
--log-dir privado configurable, IDs y progreso N/total del plan de cuentas.
Fases, consultas, duración/retorno/timeouts, errores por tipo/línea, fin e
interrupción; eventos de journal sin razones ni nombres. No se registran secretos,
atributos ni outputs de comandos. Archivo 0600/directorio 0700; creación exclusiva,
límite 16 MiB y parada ante fallo de escritura. Sin purga automática.
Mantiene firmas/filtros 1.0.7 y journal original. Candidato independiente con LF.
Sin pruebas operativas en Zimbra; ver VALIDACION.md y DISENO.md.

# Historial acumulado — 1.0.7

2026-10-27: soporte de zimbraMailSieveScript multilínea junto con firmas de
texto/HTML. Conserva comentarios, líneas vacías, comillas y espacios; reconoce
el siguiente atributo sin incorporarlo al filtro. Límite 1 MiB por valor,
NUL rechazado y errores fuera de campos permitidos conservados. Diagnóstico
de tamaño generalizado a atributo multilínea. Opciones globales --version/--help/-h corregidas para no entrar al menú.
Sin cambios de políticas ni argumentos de restauración.
Candidato independiente: no sustituye rc3 ni cambia sus motores instalados.
No incorpora filtros de selección por dominio/cuentas. No valida sintaxis ni
compatibilidad de capacidades Sieve. Ver pruebas y límites en VALIDACION.md.

# Historial acumulado — 1.0.6

2026-10-26: lector de firmas de texto/HTML multilínea; conserva saltos,
espacios y Telef:. Límite 1 MiB, rechazo de NUL y fronteras explícitas.
Errores desconocidos fuera de firma siguen deteniendo el proceso.
Candidato independiente; rc3 no cambia. Validación operativa pendiente.

# Historial — 1.0.5

Base: 1.0.4, conservada sin modificaciones.

2026-10-26: compatibilidad de ejecución con Python 3.8. Las anotaciones se
posponen mediante `from __future__ import annotations`, disponible desde 3.7;
las llamadas operativas utilizan API de biblioteca estándar presente en 3.8.
Se añade verificación explícita de versión mínima al motor. No cambian el
formato V3, planes, política de colisiones ni flujo de restauración. El launcher
del nuevo bundle permite 3.8 únicamente para restore-cuentas; los otros motores
conservan su requisito previo. Validación real en Python 3.8/Zimbra pendiente.

Validación 1.0.6: 8 pruebas nuevas y 5 de contrato previo correctas en Python 3.14/Windows; gramática 3.8 verificada. Zimbra/Ubuntu y 14 archivos reales pendientes.

Validación 1.0.7: 19 pruebas nuevas/versionadas + 13 previas correctas; compilación y gramática 3.8 correctas. Windows/Python 3.14.3. Zimbra/Ubuntu/archivos reales pendientes.

2026-10-27: corrección de empaquetado: archivos de texto normalizados a LF, sin BOM; sin cambios funcionales. Paquete -lf con checksums nuevos; sustituye la descarga previa con CRLF.

Validacion local: 63 pruebas, 62 correctas y 1 omitida POSIX. Sintaxis/gramatica 3.8 y LF verificados; Ubuntu/Zimbra pendientes.

2026-10-27: revisión documental completa: GUIA-DE-USO.md y README autocontenidos, plan/configuración/cuentas, decisión de hashes, checkpoint, restore, conciliación, límites de selección/reanudación y referencia de opciones. Sin cambios en el motor. Paquete documental nuevo, original conservado.

Validacion: 37 pruebas ejecutadas, 36 correctas y 1 omitida POSIX. Gramatica Python 3.8 y LF verificados; Ubuntu/Zimbra/tmux pendientes.
