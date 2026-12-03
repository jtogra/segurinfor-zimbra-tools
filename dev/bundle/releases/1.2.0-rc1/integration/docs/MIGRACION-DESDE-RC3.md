# Migración de código desde rc3

Instalar en paralelo, conservar rc3. No cambiar los scripts existentes ni current.
Crear copias operativas versionadas y config nuevas. --version debe coincidir con
README/composición. La entrada de cuentas cambia1.0.5->2.0.9: no pasar --scope,
--plan-dir, --approved-plan ni --journal; usar JOB y RUN_ID nativos. Restore2.0.9
no consume el plan anterior por SHA ni crea dominios/COS. Configuración se ofrece
por entrada independiente1.0.13 restringida y NO PROBADA.

Mensajes1.6.1->1.7.1 usa operaciones nuevas, no acepta planes viejos. OP persiste
rutas/hash/journal entre terminales. status/resume omite restored/verified y bloquea
running/failed. --recover-ok-accounts solo en inspect/plan, parcial2.5 coherente.

No reempaquetar ni cambiar estados/checksums de backups existentes. Cada corrida
activa sigue con motor original; generar nueva operación solo tras conciliar estado
cuando corresponda. Volver al código anterior no revierte contenido importado.

Para comprobar una entrega anterior, validar su checksum externo y su propio
SHA256SUMS, sin comparar su documentación con fuentes actuales modificadas. La
comparación fuente/entrega histórica requiere el snapshot o commit correspondiente.
