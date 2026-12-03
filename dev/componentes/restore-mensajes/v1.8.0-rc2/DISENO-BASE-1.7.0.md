# Diseño — restore-mensajes 1.7.0-rc1

Fecha: 2026-10-30. Alcance autorizado: desarrollo y pruebas locales; sin ejecutar
restauraciones ni desplegar sobre servidores. Se conserva 1.6.1 y el bundle rc3.

## Problema y entradas/salidas
Las fases independientes pierden variables de terminal y pueden reemplazar planes.
La confirmación no identifica su hash. La continuación implícita no distingue una
operación nueva. El chequeo comprimido no estima el crecimiento del destino.
Entradas: backup verificado, selección/mapeo, perfil exacto Ubuntu/Zimbra, matriz,
operación privada, autorización por ejecución y checkpoint externo recuperable.
Salidas: operation.json, plan inmutable, reportes únicos, journal encadenado,
capacidad por sistema de archivos, estados y códigos 0/2. Sin secretos en argumentos.

## Fases y almacenamiento
init -> inspect -> plan -> precheck -> restore/resume -> verify -> reconcile.
Descriptor JSON leído como datos; no source/eval. Una raíz privada por operación;
planes de esta versión únicamente. Reanudación por buzón, nunca por mensaje.
Estados restored/verified se omiten; running/failed bloquean. Cada ejecución exige
confirmación del hash, nueva validación de destino, integridad y capacidad.
Bloqueo de operación y bloqueo global por destino bajo raíz fija protegida.
Temporales privados con limpieza; journal fsync. Reportes no se sobrescriben.

## Capacidad y límites
Inspección en streaming de TGZ anidado sin extraer archivos. Suma tamaños lógicos
y conteos; redondeo por archivo al bloque de destino. Se reserva crecimiento de
mensajes, índices (100% adicional) y DB (10%), preparación de Zimbra,
pico secuencial de temporales y evidencia. Se agrupa por st_dev; margen >=30%
aplicado al consumo máximo simultáneo, no al tamaño total del disco.
Descubrimiento de volúmenes mediante zmvolume -l; salida no reconocida bloquea.
Se reserva conservadoramente crecimiento completo en cada volumen primario/index
y /opt/zimbra/db/data; no se suman requisitos repetidos de un mismo rol/FS.
GPG se mide descifrando por pipe con agente y timeout 1h, sin copia temporal para
la medición; se cuenta la copia descifrada necesaria durante precheck/importación.
Si no se puede medir: indeterminado y bloqueado, sin adivinar compresión.
Sin certificación de cuotas, thin provisioning o fidelidad
del factor de índices. Solo laboratorio; comprobar cuotas/capacidad física aparte.
Revalidación en precheck y antes de cada buzón; parada previa a nueva importación
si insuficiente. No garantiza espacio frente a escritores concurrentes durante
una importación individual; checkpoint y monitoreo externo siguen obligatorios.

## Aceptación, pruebas y reversión
Pruebas sintéticas: FS compartido/separado, margen, inodos, cifrado indeterminado,
integridad de journal, interrupción, selección, operación persistente, no overwrite,
confirmación y resume. Regresión contra fuentes anteriores sin alterarlas.
Laboratorio Ubuntu/Zimbra pendiente: builds exactos de matriz, GPG, volúmenes,
cuotas, corte durante importación, conteos/adjuntos y recuperación de checkpoint.
Rollback de código: conservar 1.6.1 y rc3; no ejecutar planes nuevos con motor viejo.
Rollback de datos externo: parar y recuperar checkpoint autorizado; no borrar
mensajes ni reintentar running/failed. No se habilita producción.

Fuentes primarias consultadas 2026-10-30:
- https://zimbra.github.io/documentation/zimbra-10/adminguide.html
- https://zimbra.github.io/adminguide/8.8.15/adminguide-8.8.15.pdf
- https://wiki.zimbra.com/wiki/How_to_move_data_between_volumes_without_HSM
La salida de zmvolume requiere validación en los builds reales; no se infiere
compatibilidad operativa de la documentación.
