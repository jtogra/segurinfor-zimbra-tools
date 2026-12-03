# Validación 1.7.2-rc1 — 2026-11-10

Entorno: Windows, Python 3.14. Pruebas ficticias, sin servidor Zimbra.

- Suite del componente: 69 casos, resultado OK; 25 omitidos por condiciones
  POSIX/plataforma. No equivalen a 69 casos ejecutados íntegramente.
- Incluye 8 pruebas nuevas de progreso: hashes/bytes/redacción, exclusividad,
  heartbeat/contexto/resultados, fases/stdout, intervalos, Ctrl+C, fallo de
  escritura y ayuda sin creación de log.
- Regresión existente de capacidad, operaciones y recuperación parcial incluida.
- WSL no disponible para estas pruebas: Wsl/E_ACCESSDENIED. No se solicita
  escalación; validación Ubuntu/Python 3.10/3.12, locks, permisos y restore real
  quedan pendientes de laboratorio autorizado.
- Empaquetado verifica UTF-8 sin BOM/LF, inventario y SHA256SUMS internos y externos.

Los documentos VALIDACION.md y DISENO-BASE-1.7.0.md conservan evidencia y diseño
heredados; no atribuir sus ensayos a esta versión. No certificada para producción.
La incidencia de permisos del instalador rc5 sigue pendiente, fuera del motor.

Comando de suite:

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
```

Aceptación operativa pendiente: cuatro fases con aviso periódico durante SHA-256,
TGZ/GPG y zmmailbox; reanudación con checkpoint; fallos sin doble importación;
lectura/escritura del registro con el usuario real y consulta desde otra sesión.
