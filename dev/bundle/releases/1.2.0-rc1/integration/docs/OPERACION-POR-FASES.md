# Operación por fases del bundle 1.2.0-rc1

El release instalado queda en `/opt/backup_tools/versiones/1.2.0-rc1`. En una instalación nueva, los ejemplos operativos quedan bajo `/opt/backup_tools/scripts`. Si la raíz ya existe, quedan bajo `/opt/backup_tools/scripts-nuevos-1.2.0-rc1`. Consulta [instalación](INSTALACION.md), [permisos](PERMISOS.md) y el [índice de guías](guias/README.md).

Usa una copia privada y revisada de las variables de ejemplo para cada operación. Las variables Bash son código local. Conserva claves GPG, contraseñas y artefactos operativos fuera del release. Los dos respaldos se ejecutan como `zimbra`, y las restauraciones como `root` con operaciones de Zimbra ejecutadas bajo `zimbra` por los motores.

## Respaldo de cuentas y configuración 3.2.0

En `respaldo-cuentas`, prepara `CONFIG_FILE` con serie exacta, raíz, huella GPG, inclusión de hashes si está aprobada y confirmación. Sigue `00-preparar.sh`, `10-preflight.sh` y `20-backup.sh`. El preflight de una captura nueva revisa entorno y opciones, y el motor revisa destino, espacio y bloqueo al preparar la captura. `30-verificar-artefacto.sh` compara el SHA-256 externo. Verifica en área privada el inventario extraído y el manifiesto antes de probar recuperación.

Para continuar una operación, conserva el ID y las opciones originales en sus variables. `25-resume.sh --dry-run` revisa el contrato del ejemplo y el motor. `25-resume.sh --apply` exige la confirmación del operador. El ejemplo cubre capturas GPG, con inclusión optativa de hashes. Si la corrida original usó opciones adicionales, replica sus valores con `szt-backup-cuentas --resume ID` y sus mismos argumentos. Ante colisión de publicación, conserva artefacto, checksum, estado privado y log para conciliar.

## Respaldo de buzones 2.5.4

Elige `respaldo-mensajes/completo` o `respaldo-mensajes/por-dias`. Define variables HTTPS y CA del servidor autenticado, raíz, alcance, selección de componentes y destinatario GPG. `COMPONENTS=all` incluye los siete componentes. `COMPONENTS=messages` limita la captura a correo. El filtro temporal se aplica al correo. Para restringir cuentas por dominio o archivo, usa las opciones `--domain` o `--accounts-file` de la entrada pública.

`00-preparar.sh` consulta la ayuda. `10-backup.sh` ejecuta la captura cifrada con confirmación. `20-resume.sh` usa `RUN_ID` y la raíz para recuperar el contrato original. Admite corridas registradas entre 2.5.0-rc1 y 2.5.3-rc1, además de 2.5.4. Una captura nueva sin cifrar requiere la selección y confirmación interactiva que exige el motor. `30-verificar-artefactos.sh` comprueba el catálogo. Revisa `RUN_STATE`, cobertura y exclusiones, y ensaya descifrado bajo custodia antes de restaurar.

## Restauración de cuentas 2.0.10

En `restauracion-cuentas`, prepara un job JSON privado y la extracción V3. Verifica el checksum externo del artefacto mediante el canal aprobado, inspecciona las rutas y tipos antes de extraer en una raíz privada nueva, conserva los UID/GID numéricos y modos privados del TAR, y valida los SHA-256 internos. Elige un COS y configura host destino y selección en el job.

`00-preparar.sh`, `10-inspect.sh`, `15-audit-cos.sh` y `20-plan.sh` registran ayuda, cobertura, COS y acciones previstas. `30-restore.sh` usa el checkpoint, aprobador y ventana del job. El motor crea y registra su propio plan operativo a partir de la misma configuración revisada. Anota `RUN_ID`. `40-resume.sh`, `50-verify.sh` y `60-report.sh` usan ese ID sobre la misma raíz de trabajo. Interpreta el cierre, las credenciales e identidades pendientes y los conflictos desde los reportes. El código `2` puede corresponder a cierre con novedades o a ejecución incompleta.

## Restauración de mensajes 1.8.0-rc2

Elige `restauracion-mensajes/completo` o `restauracion-mensajes/por-dias` y prepara variables con el launcher, la matriz del release, respaldo, selección, límites y raíz nueva. Para N días, la captura debe contener ese mismo tramo. Comprueba plan, capacidad e inodos, y exige el checkpoint, el aprobador y la ventana del laboratorio.

- **Rutas explícitas.** Pasa el archivo de variables como primer argumento. Ejecuta `00-preparar`, `10-inspect`, `20-plan`, `30-precheck`, `40-restore`, `50-verify` y `60-reconcile`. Usa `70-status` y `75-fix-diagnostico` para revisar una interrupción. `80-resume` requiere conciliación previa de resultados inciertos y confirmación en la CLI. `90-rollback-plan` prepara la referencia de recuperación.
- **Descriptor.** Crea `operation.json` con `05-init-descriptor.sh VARIABLES /ruta/privada/nueva/operation.json`. Usa una raíz distinta del modo explícito. Desde `restauracion-mensajes` se ejecuta `bash operar-descriptor.sh completo VARIABLES DESCRIPTOR FASE` o la variante `por-dias`. Las fases admitidas son `inspect`, `plan`, `precheck`, `restore`, `verify`, `reconcile`, `status`, `resume` y `rollback-plan`. Los reportes y el journal quedan bajo la raíz del descriptor. Para `fix --dry-run` usa las rutas explícitas de los archivos de esa operación.

Comprueba el SHA-256 del plan en la confirmación de `restore` o `resume`. La ejecución usa política `skip`, conserva el journal y compara la huella de la unidad al preparar la importación. La reversión efectiva usa el checkpoint del destino y requiere atender los datos creados desde ese punto.

## Configuración global 1.0.13

`szt-restore-configuracion` conserva el estado **NO PROBADA** y limita la CLI a `inspect`, `plan` y `restore` de configuración. Para cuentas individuales se usa `szt-restore-cuentas`. Los ejemplos históricos de 1.0.13 deben interpretarse según el alcance que permite su launcher.
