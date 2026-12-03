# Cambios de backup-cuentas en rc5

3.2.0 — 2026-11-05
- Reanuda por ID con bloqueo, inventario nombre/UUID y contrato inmutable.
- Valida puntos de control por SHA-256 y vuelve a capturar hashes de contraseña.
- Reconcilia la publicación interrumpida y conserva el formato de salida V3.
- Pruebas con Zimbra simulado. Laboratorio real y restauración pendientes.

# Historial acumulado - backup-cuentas 3.1.2

2026-10-28 (Ecuador): normaliza metadatos del TAR a UID/GID numericos 0:0 y modos
privados, sin chown ni elevacion de privilegios en el productor zimbra. GNU tar
requerido en preflight; publica directorios0700, archivos ordinarios0600 (hashes),
sin acceso de grupo/otros ni bits especiales. Archivos previamente ejecutables
pueden quedar0700. Staging y archivo externo siguen siendo del productor; no se
modifican bytes ni checksums internos, backups previos ni la corrida restore actual.
Manifest schema1.1 con campo aditivo protection.archive_file_attributes y politica
root-root-private-v1. La misma politica aplica al TAR anterior al cifrado GPG.
Helper TAR acota ID/staging/destino canonicos y rechaza .part existente. Mantiene
publicacion/checksum externo/opt-in de hashes. Guias completas duplicadas por
release y extraccion root --same-owner --numeric-owner --same-permissions.
Limpieza de variable sin lecturas y asignaciones readonly separadas para lint.
ShellCheck0.9.0 sin diagnosticos; dos exclusiones puntuales justificadas para
formato literal dpkg y SHA256SUMS excluido de su propia entrada.
12 pruebas correctas en Ubuntu WSL como root; otras3 correctas como usuario sin
privilegios. Incluye extraccion POSIX real y lector restore2.0.3 sobre fixture;
GPG solo simulado. Zimbra/Ubuntu servidor y GPG real pendientes. LF/sinBOM.
Composicion/launcher del bundle actual sin cambios. Versiones previas conservadas.

Historial acumulado reconstruido desde las versiones rastreables disponibles.
3.0.1 (base conservada): captura lógica V3 de configuración e identidades, entradas 8.8/10.1, controles de cifrado, hashes y estados. No se atribuyen cambios anteriores sin evidencia.
3.1.0: separación de datos, staging, lock y log operativo en /opt/backup_tools; conserva esquema interno 1.1 y parámetros de alcance. Validación histórica local; rutas nuevas sin recuperación operativa demostrada.
3.1.1 (2026-10-22): identificación Javier Togra/Segurinfor CA/Ecuador, SPDX MPL-2.0 y ayuda explícita de usuario/ramas. Formato y lógica del motor sin cambios respecto de 3.1.0, salvo versión/ayuda. Se incorpora al candidato 1.0.0-rc2; pruebas locales y límites en docs/VALIDACION-RC2.md. Laboratorio real pendiente.

Referencia previa documentada: 3.0.0 podía detenerse con acumuladores cero bajo set -e; 3.0.1 lo corrige según BackupCuentasZimbra-v3.md. No se incorpora una fuente 3.0.0 no auditada ni se atribuyen pruebas inexistentes.
