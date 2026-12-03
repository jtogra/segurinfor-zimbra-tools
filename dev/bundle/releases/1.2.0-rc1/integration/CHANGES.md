# Cambios del bundle 1.2.0-rc1

- Integra restore-cuentas 2.0.10 y restore-buzones 1.8.0-rc2. Conserva los dos motores de respaldo y la entrada de configuración 1.0.13 en estado NO PROBADA.
- Añade reanudación de backup-cuentas, auditoría de COS, consulta de reintentos y ejecución por descriptor para mensajes.
- Verifica el catálogo independiente de restore-cuentas con los bytes entregados. Separa scripts de actualización por versión.

## Historial anterior

# Cambios 1.1.0-rc2

# 1.1.0-rc2

Selecciona backup-cuentas 3.2.0 con reanudación por ID. Conserva las demás versiones de rc4. Validación operativa pendiente.

## Historial

2026-10-26 — Reorganizacion de fuentes: dev/componentes, dev/comun, dev/bundle y dev/docs/producto. Constructor/verificador y pruebas adaptados; motores sin cambios ni cambio de formato/version. Deploy candidato separado; no promocion a final ni operacion en servidor. Ver admin/reorganizacion para evidencia.
1.0.0-rc2 — 2026-10-22: cuarto programa, respaldo de cuentas 3.1.1; herramientas comunes/permisos 2.0.0, política única de árbol, preparación y corrección explícitas, journals JSONL v2 y reversión conservadora; documentación y ZIP con checksum externo. Motores 2.5.4/1.6.1/1.0.4 sin cambios. Pruebas locales: 100 Python y escenario Linux aislado; pruebas operativas Zimbra/GPG y ShellCheck pendientes. No es promoción a release final.
1.0.0-rc1 — 2026-10-21: primer candidato limpio con motores 2.5.4, 1.6.1 y 1.0.4; contratos y documentación, posteriormente auditor de permisos 1.0.0. Checkpoint inicial bundle1.0-rc1 antes de cambios; archivos originales conservados. Ver historial Git y docs/VALIDACION.md para alcance y límites.
1.0.0-rc3 — 2026-10-26: backup-cuentas 3.1.1 y restore-cuentas 1.0.5 admiten Python 3.8 mediante gate del launcher por programa. Los motores de buzones conservan 3.10. Los motores Bash y los schemas no cambian. Pruebas locales y límites en docs/VALIDACION-RC3.md; validación Zimbra real pendiente. rc2 se conserva sin modificación.


# Cambios del bundle 1.0.0-rc4 — 2026-10-31

- Selección explícita de backup-cuentas3.1.2, backup-buzones2.5.4,
  restore-cuentas2.0.9, restore-buzones1.7.1-rc1 y configuración1.0.13 NO PROBADA.
- Motores originales sin cambios; nuevo runtime por composición y gate Python3.8
  para ambos backups, 3.10+ para restores. No se cambia Python del sistema.
- Entrada de configuración restringida al scope configuration, con aviso persistente.
- Política de directorios2.1.0 incorpora config/scripts/operaciones y lock de mensajes.
- Guías completas, ejemplos de fases seguros y configuración persistente; plantillas
  GPG, advanced job separado para hashes/miembros/estado source; sin secretos.
- Constructor y verificador nuevos por definición, no sobrescriben entregas previas.
- SHA/procedencia de fuentes y normalización LF; instalación paralela con validación.

Historial de motores en cada change.log/CHANGES. No migración automática de datos,
activación de cuentas, cron, enlace current ni promoción a producción.

## 1.1.0-rc2 - 2026-11-10

- Fija restore-buzones 1.7.2-rc1 con progreso por fase y resume conservado.
- Genera docs/guias con índice y procedencia desde el payload final.
- Corrige guía integrada de mensajes; otros motores conservan versiones rc5.
- No corrige aún incidencia rc5 de permisos; validación operativa pendiente.

1.1.0-rc2 | 2026-11-12
Candidato laboratorio: versiones/, instalador con confirmación y scripts-nuevos, scripts en español por alcance, motor mensajes 1.7.4-rc1, matriz destino sin patch fijo. Preserva motores, evidencia y bloqueos técnicos. Producción pendiente.
