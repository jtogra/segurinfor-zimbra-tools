# Diseño y validación de progreso 1.7.3-rc1 — 2026-11-11

Problema: señales técnicas ambiguas durante restauraciones largas. Objetivo: explicar
fases y evidencia de avance sin alterar importación ni exponer cuentas. Autorización:
código/documentación local; sin acceso, despliegue o restauración en servidor.
Entradas: eventos del motor, reloj monotónico, intervalo y umbral de aviso. Perfil
Ubuntu/Zimbra y topología continúan sujetos a la matriz heredada, sin ampliación.
Salidas: consola stderr, JSONL v2 privado, guías completas; stdout/códigos conservados.
Fases de trabajo: inspección del código, copia de release, instrumentación, pruebas,
compilación, empaquetado con hashes. No usa secretos ni evidencia real.
Descomposición: presentación española; contexto anidado; contadores separados;
aviso por tiempo sin evidencia; ejemplos verificables; paquete independiente.
Datos: contexto de cuenta ordinal heredado por subetapas, bytes locales al archivo;
se restaura contexto al salir. Logs temporales o explícitos con permisos heredados,
retención a cargo del operador, cifrado de evidencia según política del sitio.
Riesgos: falso diagnóstico de bloqueo y exposición de identidades; se informa solo
falta de observación, nunca se reinicia/importa automáticamente; sin cuentas ni rutas
en eventos. Sin consultas adicionales por buzón ni cambios a timeouts/importación.
Aceptación: pruebas del motor heredadas y específicas de progreso; sin reinicio del
reloj de evidencia por heartbeat, contexto correcto y separación de resultados;
UTF-8/LF/BOM y hashes de paquete verificados. Operación real Zimbra pendiente.
Rollback: conservar 1.7.2-rc1/bundle rc6 y sus operaciones intactas. Nueva versión
solo para operaciones nuevas; no abrir planes anteriores. Retirar el nuevo motor
no revierte mensajes. Recuperación de datos requiere checkpoint externo.
