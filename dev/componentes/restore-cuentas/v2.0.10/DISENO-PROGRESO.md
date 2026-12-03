# Diseño 2.0.9: visibilidad del progreso

Problema: tras la última cuenta, listas y finalización no muestran progreso; consultas
correctas parecen un bloqueo. Autorización: modificar herramientas locales, no servidor.
Entradas: eventos internos controlados, fase, ID numérico, contador, reloj monotónico.
Salidas: consola inmediata y JSONL privado con contexto y duración; nunca argv,
direcciones, nombres, respuestas Zimbra, contraseñas, hashes, firmas ni filtros.

Flujo: validar respaldo/preflight/plan → cuentas → listas contenedores → listas miembros
→ finalización de cuentas → reportes → resultado. Cada fase tiene inicio/fin y cada
objeto progreso. Las etapas actualizan el contexto de los procesos. Un observador
local emite espera cada15s durante communicate, sin consultar Zimbra ni cambiar timeout.
Los mensajes de espera solo indican que el cliente espera, no salud del servidor.

Contexto serializado bajo bloqueo; hilo de espera termina antes de salir de cada
operación. Errores de log no se ignoran. Los errores de operación conservan su salida
y límites. Sin nuevos parámetros ni cambios de plan/job, hashes, permisos o estados.
Mantiene resume eficiente; verify exhaustivo. Nuevos campos JSONL aditivos.

Aceptación: demostrar contador después de última cuenta, contexto objeto/fase en
procesos, heartbeat con destino lento simulado, parada del observador, timeout y
redacción. Ejecutar suite previa más regresiones; no afirmar pruebas de Zimbra real.
Rollback: conservar corrida y usar release anterior compatible; no borrar evidencia
ni revertir cuentas automáticamente. No actualizar un proceso que ya está ejecutándose.
