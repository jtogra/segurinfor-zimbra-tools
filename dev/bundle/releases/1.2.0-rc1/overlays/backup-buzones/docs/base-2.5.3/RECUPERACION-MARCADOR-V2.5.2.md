# Recuperación de marcador en v2.5.2-rc1

## Problema y alcance

Una interrupción entre la publicación del bundle, la escritura del checksum y el registro de éxito puede dejar `cuenta.tgz` y su `.sha256` íntegros, pero sin `estado/cuentas/ID.ok`. La v2.5.1 rechaza ese estado como colisión para evitar sobrescritura. La v2.5.2 solo recupera automáticamente el marcador de bundles **sin cifrar** durante `--resume`; no modifica el backup publicado ni resuelve las dos exportaciones TGZ pendientes.

## Entradas, flujo y salidas

Entradas: conjunto reanudable 2.5.0, 2.5.1 o 2.5.2; inventario congelado; bundle y checksum existentes; protección `plain`; permisos del usuario `zimbra`. El motor comprueba presencia, ausencia de enlaces, digest SHA-256 y estructura/hashes internos del bundle. Solo entonces escribe `.ok` con temporal privado y cambio atómico, registra el estado correcto y continúa con las otras cuentas. El log conserva el ID de cuenta y la recuperación, sin contenido de correo.

Si falla cualquiera de las comprobaciones, conserva los archivos y marca la cuenta como pendiente con `rc=66`. Para GPG mantiene el rechazo porque un checksum del contenedor cifrado no demuestra la integridad estructural del bundle interno. No borre ni reemplace manualmente el artefacto o su checksum.

## Verificación y reversión

Antes de ejecutar en el servidor, preservar copia protegida del conjunto parcial y confirmar que no haya otro proceso activo. Ejecutar `--resume` en una sesión persistente interactiva como `zimbra`. Verificar el nuevo marcador, `cuentas_no_respaldadas.tsv`, manifest, catálogo SHA-256 y estado global. Si falla, detener la ejecución y conservar el conjunto para análisis. La reversión del programa consiste en volver a la carpeta versionada 2.5.1; los artefactos y la versión registrada no se alteran. El estado `complete` solo se alcanza cuando también se resuelvan las otras cuentas; ninguna comprobación estructural sustituye una restauración de laboratorio.
