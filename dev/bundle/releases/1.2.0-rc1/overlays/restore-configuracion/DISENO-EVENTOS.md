> Referencia del motor original para desarrollo y diagnóstico. Conserva notas
> de instalación independiente y ejemplos históricos. Para deploy de rc4 usar
> GUIA-DE-USO.md y examples/fases, con CLI=$RELEASE/bin/szt-restore-configuracion. La política
> de permisos e instalación vigente del bundle prevalece sobre esas notas.

# Eventos y progreso — restore-cuentas 1.0.8

## Problema, objetivo y alcance (2026-10-27)
El plan de cuentas ejecuta consultas secuenciales por cuenta sin mostrar avance.
Objetivo: ver actividad, consulta en espera, duración, cuenta por ID y causa técnica
sin exponer datos. Solo código local y paquete; no intervenir en la corrida activa.
Conservar las versiones anteriores. Candidato independiente, no sustituir rc3.

## Entradas y salidas
Entradas: árbol V3, CLI y respuestas de procesos no confiables. Compatibilidad
heredada: Python 3.8+, origen OSE 8.8.x, destino objetivo FOSS/OSE 10.x/Ubuntu.
No se amplía compatibilidad; versión exacta destino y restauración real pendientes.
Salida: un JSONL UTF-8/LF por ejecución bajo /opt/backup_tools/logs/restore,
archivo 0600 y directorio 0700; --log-dir permite otra raíz absoluta privada.
Eventos UTC, run_id, versión, PID, fase, estado, cuenta por ID numérico, avance,
operación permitida, duración y retorno. Sin nombres de cuentas/dominios, rutas del
respaldo, argv, stdin/stdout/stderr, atributos, firmas, filtros, hashes ni excepciones
completas. El log de eventos es distinto del journal transaccional de reanudación.

## Fases y flujo
Parsear opciones → abrir log privado exclusivo → validar respaldo → preflight y
mapa → construir plan por objeto → escribir plan → registrar fin y cerrar.
Restauración: registrar fase, consultas y estados de journal sin duplicar razones
sensibles. Consultas: inicio antes del proceso, retorno/timeout tras completarse.
Consola: ruta de log al inicio y progreso N/total por cuenta en stderr con flush.
No hay heartbeat durante una consulta; inicio sin fin indica espera, timeout o
interrupción, no demuestra por sí solo bloqueo. Timeouts existentes no cambian.
Errores: registrar tipo y, para ParseError, número de línea sin contenido.

## Controles y límites
Rechazar ruta relativa, enlaces simbólicos y directorio final con permisos abiertos;
no cambiar permisos/propietario de directorios existentes. Validar ancestros seguros
en POSIX. Creación exclusiva con nombre aleatorio y O_NOFOLLOW cuando existe.
Un log por proceso: no requiere flock compartido. Máximo 16 MiB por archivo;
error de apertura/escritura/límite detiene el flujo, no continúa sin trazabilidad.
Flush por evento; fsync al cerrar. No garantiza durabilidad ante corte eléctrico
antes del cierre. Sin borrados/retención automática; operador dimensiona espacio
y archiva logs cerrados según política del proyecto. La retención sigue pendiente
de definición del responsable. No editar ni eliminar journal como rollback.
El usuario necesita escritura en la raíz privada: root para plan/restore; inspect
puede usar --log-dir privado del usuario. --help/--version no crean logs.

## Aceptación, pruebas y rollback
Probar eventos de éxito/error, timeout, progreso por ID y orden de fases, ausencia
de datos sensibles, rutas inseguras, límite/fallo de escritura, nombres únicos,
CLI informativa y conservación de firmas/filtros. Validación POSIX de permisos
requiere Linux; declarar checks no ejecutados en Windows.
Repetir plan en laboratorio y comprobar tail del log y conteo, sin restaurar.
Rollback: invocar 1.0.7 conservada. No afecta datos del servidor por plan;
si restore ya modificó objetos, recuperar mediante checkpoint operativo aprobado.
