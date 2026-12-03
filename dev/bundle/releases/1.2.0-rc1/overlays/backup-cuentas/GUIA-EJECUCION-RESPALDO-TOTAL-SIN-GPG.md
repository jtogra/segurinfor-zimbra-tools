# Guía de ejecución: configuración y todas las cuentas, sin GPG

## Objetivo y límites

Esta guía usa `BackupCuentasZimbra-v3.bash` **3.2.0** para respaldar la configuración lógica de Zimbra y todas las cuentas de todos los dominios visibles para `zmprov -l gaa`. Incluye el atributo `userPassword` actual de cada cuenta cuando Zimbra lo devuelve. **No recupera contraseñas legibles**: Zimbra entrega hashes, y las cuentas con autenticación externa o sin `userPassword` pueden no tener uno exportable. Tampoco incluye historial de contraseñas, mensajes, contactos, calendarios ni bases de datos de buzones.

El modo solicitado produce un `.tar.gz` **sin cifrar** que contiene hashes reutilizables. Úselo solo en un destino privado, con acceso restringido, traslado cifrado por otro medio y eliminación controlada tras la migración. El programa 3.2.0 es una candidata sin restauración de laboratorio demostrada. Su detección acepta Zimbra OSE/FOSS 8.8.x o 10.1.x; otras ramas 8.x aún no están cubiertas por este motor.

## Configuración incluida y límite de `/etc`

Sin parámetros adicionales, el motor exporta configuración global Zimbra, servidores, COS, dominios, cuentas, alias, listas, recursos, identidades, firmas, fuentes de datos, filtros/atributos y un `zmlocalconfig` redactado, además del contexto operativo disponible. Por tanto, **no se necesita `--include-system-config` para la configuración lógica de Zimbra**.

`--include-system-config` añade archivos permitidos bajo `/etc` (por ejemplo, red y firewall), pero **exige `--gpg-recipient`**. No se puede combinar con el respaldo sin GPG descrito aquí. Si también se requieren esos archivos, haga una captura separada cifrada conforme al procedimiento aprobado; no quite esta protección del programa.

## Prerrequisitos

1. Instalar la versión 3.2.0 bajo `/opt/backup_tools/versiones/1.2.0-rc1/libexec/backup-cuentas/3.2.0/` y preparar los permisos del árbol con el programa `bin/szt-permisos` del release. Ejecutar el motor como usuario efectivo `zimbra`, nunca como root.
2. Confirmar versión/build de Zimbra, rol y topología del nodo. En multinodo, `zmprov` puede inventariar cuentas globales, pero el contexto de servidores y los archivos locales dependen del nodo donde se ejecuta.
3. Comprobar espacio e inodos tanto en `/opt/backup_tools/datos/configuracion` como en `/opt/backup_tools/trabajo/backup`. El mínimo inicial del motor es 1024 MiB en cada zona; dimensione según el inventario real.
4. Confirmar que `datos/configuracion`, `trabajo/backup`, `locks/backup` y `logs/backup` son privados y escribibles por `zimbra`. Los tres directorios operativos deben pertenecer a `zimbra` y tener modo `0700`.
5. Definir custodio, plazo de conservación, medio de traslado cifrado y laboratorio de restauración. No dejar el archivo sin cifrar en un volumen compartido ni copiarlo a control de versiones.

## Ejecución de prueba, sin escritura

Desde una sesión administrativa autorizada en el servidor de origen:

```bash
sudo -u zimbra -- /usr/bin/env bash \
  /opt/backup_tools/versiones/1.2.0-rc1/libexec/backup-cuentas/3.2.0/BackupCuentasZimbra-v3.bash \
  --include-password-hashes \
  --allow-plaintext \
  --accept-plaintext-password-hash-risk \
  --dry-run
```

Revise el perfil detectado, el destino y las rutas operativas que muestra el plan. `--dry-run` valida el entorno Zimbra y las opciones; no crea archivos ni comprueba por sí solo los permisos y el espacio de las rutas de salida.

## Respaldo real de todas las cuentas

Tras revisar el plan y la custodia del archivo, ejecute el mismo comando **sin** `--dry-run`:

```bash
sudo -u zimbra -- /usr/bin/env bash \
  /opt/backup_tools/versiones/1.2.0-rc1/libexec/backup-cuentas/3.2.0/BackupCuentasZimbra-v3.bash \
  --include-password-hashes \
  --allow-plaintext \
  --accept-plaintext-password-hash-risk
```

El motor no recibe un dominio ni un archivo de cuentas en este modo: consulta todas las cuentas mediante `zmprov -l gaa`. Si falla una cuenta durante la exportación, la ejecución termina con error y no publica un respaldo completo. Con éxito crea `BackupConfig-*.tar.gz` y su `.sha256` en `/opt/backup_tools/datos/configuracion/`; el log operativo queda en `/opt/backup_tools/logs/backup/`.

### Parámetros de ubicación y operación

| Opción | Uso |
|---|---|
| `--backup-root RUTA` | Cambia el destino del archivo y su SHA-256. |
| `--work-root RUTA` | Cambia el staging; debe existir, ser canónico y privado (`zimbra`, `0700`). |
| `--lock-root RUTA` | Cambia el directorio del bloqueo; mismos requisitos. |
| `--log-root RUTA` | Cambia el directorio del log operativo; mismos requisitos. |
| `--min-free-mib N` | Eleva el mínimo de espacio libre requerido; predeterminado 1024 MiB. |
| `--jobs N` | Controla concurrencia de cuentas, de 1 a 16; predeterminado 2. |
| `--command-timeout N` | Tiempo límite por consulta Zimbra, de 10 a 1800 s. |
| `--require-mountpoint` | Exige que **la ruta exacta** de `--backup-root` sea un punto de montaje. No usar si el montaje está en su directorio padre. |

Los parámetros de ruta sustituyen defaults; no cambian el alcance global ni relajan las comprobaciones. No use `--gpg-recipient` junto con `--allow-plaintext`.

## Comprobación y custodia

Política heredada de 3.1.2: los miembros del TAR declaran root:root y permisos privados. El productor
y el .tar.gz externo siguen siendo de zimbra; no necesitan chown root. Extraer como
root en carpeta nueva 0700 con --same-owner --numeric-owner --same-permissions tras
verificar integridad, origen y seguridad de tabla. Hashes extraídos: root:root 0600;
directorios 0700. No usar --no-same-owner. GUIA-DE-USO.md explica el procedimiento.

Con el nombre exacto del archivo que el programa informó, compruebe su sidecar y lectura, sin extraer datos sensibles:

```bash
ARCHIVO=/opt/backup_tools/datos/configuracion/BackupConfig-IDENTIFICADOR.tar.gz
cd /opt/backup_tools/datos/configuracion
sha256sum -c -- "${ARCHIVO##*/}.sha256"
tar -tzf "$ARCHIVO" >/dev/null
```

`IDENTIFICADOR` representa el nombre real generado por el programa; no se debe escribir literalmente. Revise `MANIFEST.json`: `scope.logical_configuration=true`, `scope.password_hashes=true`, `protection.mode=plaintext`, conteos de dominios/cuentas y `counts.warnings`. El indicador `password_hashes=true` registra la opción solicitada; **no prueba que cada cuenta tenga un hash no vacío**. Antes de dar por completa una migración con contraseñas, concilie las cuentas inventariadas con los hashes efectivamente presentes mediante una revisión controlada que solo publique conteos, sin mostrar valores de `userPassword`.

Esta comprobación lee el archivo sin extraerlo y muestra únicamente cantidades:

```bash
python3 - "$ARCHIVO" <<'PY'
import json
import sys
import tarfile

manifest = None
files_with_hash = 0
with tarfile.open(sys.argv[1], "r:gz") as bundle:
    for member in bundle:
        if not member.isfile():
            continue
        if member.name.endswith("/MANIFEST.json"):
            stream = bundle.extractfile(member)
            if stream is not None:
                manifest = json.loads(stream.read(1048576))
        elif "/zimbra/sensitive/password-hashes/" in member.name and member.name.endswith(".attrs"):
            stream = bundle.extractfile(member)
            if stream is not None and any(
                line.startswith(b"userPassword:") and line.partition(b":")[2].strip()
                for line in stream
            ):
                files_with_hash += 1

if manifest is None:
    sys.exit("Falta MANIFEST.json")
accounts = manifest["counts"]["accounts"]
print(f"Cuentas inventariadas: {accounts}; cuentas con userPassword: {files_with_hash}")
if files_with_hash != accounts:
    sys.exit("Cobertura de hashes incompleta: revisar cuentas con autenticación externa o sin hash")
PY
```

Si los conteos difieren, el respaldo puede contener toda la configuración lógica y aun así no permitir migrar las contraseñas de todas las cuentas. Investigue esa diferencia sin copiar los hashes a informes o tickets.

Una salida exitosa y un SHA-256 correcto prueban la integridad del archivo leído, no su recuperabilidad. Transporte y almacene el archivo por un canal cifrado y pruebe la restauración en laboratorio. Si la prueba falla, conserve el respaldo y los logs bajo custodia; no borre el original hasta resolver la causa. El rollback de esta ejecución consiste en volver a la versión anterior para nuevas capturas, sin sobrescribir ni mover este archivo.
