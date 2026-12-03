# Validación 1.7.3-rc1 — 2026-11-11

- Windows/Python local: unittest discover, 72 pruebas, 47 aprobadas y 25 omitidas
  por prerrequisitos/plataforma de las pruebas heredadas. Sin fallos.
- Casos nuevos: contexto anidado con posición de cuenta, bytes limitados al archivo,
  resultados importados/verificados separados, heartbeat sin reiniciar evidencia,
  aviso tras umbral e intervalos inválidos sin ejecutar el motor.
- Sintaxis AST de todos los Python correcta. Los tres selectores de ejemplo
  se contrastaron con argparse; --operation resuelve rutas mediante el adaptador.
- Logs sanitizados, salida JSON stdout, interrupción y error de escritura cubiertos
  por la suite heredada. No se cambiaron comandos de importación ni timeouts.
- Empaquetador comprueba UTF-8 sin BOM/LF, guías autocontenidas, SHA256SUMS y
  contenido releído del ZIP; sidecar SHA-256 generado después de validar bytes.
- No ejecutado contra Zimbra/Ubuntu real: servicios, permisos POSIX, progresión de
  buzones grandes y soporte exacto de la matriz requieren laboratorio. No listo
  para producción ni activado en el bundle rc6. No cambia operaciones en curso.
