# Diseño de la documentación por fases — 2026-11-12

Problema: el operador necesita un procedimiento repetible con la CLI existente,
sin wrappers de restauración adicionales, rutas ambiguas ni mezcla de journals.
Alcance autorizado: README, guía, ejemplos Bash, historial y reglas de documentación;
no cambiar motor, matriz, versión, composición instalada ni ejecutar en servidores.

Entradas: código 1.7.4-rc1, matriz incluida, guías de capacidad/recuperación y flujo
inspect → plan → precheck → restore → verify → reconcile. Datos ficticios solamente.
Salidas: documentos autocontenidos y ejemplos que llaman directamente a la CLI.
El archivo de variables es código Bash local confiable, revisado por el operador,
root:root 0600 en directorio 0700; nunca cargar un archivo recibido sin revisarlo.

Descomposición: contrastar CLI/errores; describir objetivos y fases; fijar nombres y
rutas por operación; publicar scripts; validar sintaxis y opciones; registrar límites.
Los ejemplos separan temporales internos del motor y evidencia persistente; no borran,
no almacenan secretos ni aplican GO automático. El motor conserva locks, timeouts,
comprobaciones de capacidad y journal. No hay reintento automático de una cuenta.

Aceptación: ejemplos consistentes entre sí y con argparse, variables sin PII,
UTF-8 sin BOM/LF, sintaxis Bash y ShellCheck cuando esté disponible, enlaces locales
válidos, revisión de errores y funciones de recuperación. Registrar lo no ejecutado.
Rollback documental: conservar el contenido previo en la historia del repositorio;
restaurar solo los archivos de esta revisión si se decide revertir, sin tocar evidencia
operativa. No ejecutar rollback de mensajes ni regenerar entregas publicadas.
