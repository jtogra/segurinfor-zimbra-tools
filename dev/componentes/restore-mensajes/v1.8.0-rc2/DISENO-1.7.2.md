# Diseño y runbook — 1.7.2-rc1

## Problema, autorización y entradas

Mejorar visibilidad en todas las fases y documentar ambos modos de ejecución.
Alcance: fuentes locales, pruebas simuladas y paquete candidato; sin conectar,
instalar o importar en servidores. Base 1.7.1-rc1 preservada.
Python >=3.10, Ubuntu y perfiles exactos de COMPATIBILIDAD.md sin ampliación.
No inferir versiones reales del servidor: adquirir inventario antes del laboratorio.

## Flujo y salidas

CLI -> analizar flags de progreso -> abrir archivo exclusivo -> iniciar heartbeat
-> ejecutar controles de operación existentes -> etapas instrumentadas -> resultado
-> cerrar heartbeat/registro. Se mantiene stdout, reportes, journal y schemas.
Un hilo solo informa actividad; no llama Zimbra ni modifica journal. La fase se
mantiene durante subetapas; SHA-256 informa bytes de un archivo y restaura contexto.
Los avisos se insertan directamente en motor y capacidad, no mediante sustitución
de controles. El progreso es opcional como destino explícito, siempre activo en CLI.
Ayuda y versión no crean registros. Contadores de resultados se actualizan tras
la escritura de journal existente. El registro no es un commit transaccional.

## Seguridad y almacenamiento

umask 077, archivo O_EXCL/0600, padre privado del usuario efectivo en POSIX,
rechazo de padres con enlaces o rutas ambiguas. No se registran entradas del
usuario en eventos. El log usa nombres constantes y números. Frecuencia 1..300s.
No se cambia la reserva de capacidad, locks, firmas del plan ni la política resume.
Registro explícito recomendado fuera del backup; retención y cifrado responsabilidad
del operador. Fallo de evidencia devuelve 2; Ctrl+C devuelve 130. SIGKILL no permite
limpieza ni evento final. Importación interrumpida requiere conciliación.

## Validación y rollback

Pruebas: hash conocido, redacción, contexto anidado, heartbeat, archivo existente,
intervalos inválidos, interrupción, errores de escritura, fases/stdout y regresión.
Laboratorio Ubuntu/Zimbra pendiente; no certificar producción por pruebas Windows.
Instalar en ruta nueva. No migrar operaciones ya iniciadas: completar con el motor
original. Rollback de software: volver a invocar ruta anterior para operaciones
anteriores. No deshace contenido; usar checkpoint externo probado para datos.
No instalar ni cambiar composición automáticamente por crear esta versión.
