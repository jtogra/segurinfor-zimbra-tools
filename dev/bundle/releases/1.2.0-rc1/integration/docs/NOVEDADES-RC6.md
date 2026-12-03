# Bundle 1.1.0-rc2 — candidato de laboratorio

Incluye restore-buzones 1.7.2-rc1, conservando las otras versiones de rc5.
No instala ni activa automáticamente. No migrar planes/journals a mitad de operación.

Guías generales: docs/guias/README.md desde la raíz del release. Se generan desde
el payload final de cada componente, con enlaces reubicados y PROVENANCE.json.
Incluyen guías de instalación y permisos. Referencias históricas ausentes se
identifican como tales; no se presentan como procedimientos vigentes.

La guía de mensajes recupera ejemplos completos con y sin --operation, explica
resume, reconcile, rollback-plan y consulta del registro de avance. Las guías de
los demás componentes se reúnen sin certificar nuevamente todos sus ejemplos.
Su revisión funcional exhaustiva sigue siendo un pendiente separado.

Pruebas componente: 69 casos Windows, 25 omitidos. Pruebas de centralización:
5 contratos sobre versiones, guías, enlaces, hashes de procedencia y UTF-8/LF.
Validación Linux de la nueva versión y restauración real pendientes.

La incidencia reportada en rc5 de creación de carpetas/modos 0700 no está resuelta;
requiere plan, journal y rutas afectadas del servidor. Se conserva su política
2.1.0, cambiando únicamente la referencia al release rc6 para esta composición.
No instalar este candidato como solución a ese incidente.

Rollback: conservar rc5 y operaciones previas. Volver a su launcher solo revierte
selección de software; no elimina mensajes importados. Recuperar datos requiere
checkpoint externo verificado, ventana y runbook autorizado.
