> Integración 1.2.0-rc1: los motores y sus defaults permanecen intactos. Las rutas releases de ejemplos históricos se sustituyen por versiones/1.2.0-rc1 al preparar una operación nueva. Usar la guía del bundle para instalación y scripts en español. No trasladar operaciones previas. Laboratorio; producción pendiente.

# Operación de backup-cuentas en rc5

El launcher público usa la composición fijada en el bundle. Como usuario zimbra:

    python3 /opt/backup_tools/versiones/1.2.0-rc1/bin/szt-backup-cuentas --expected-zimbra-series 10.1 --gpg-recipient HUELLA_ORIGINAL --resume ID --dry-run

Para aplicar, repita la línea sin --dry-run. Conserve las opciones originales de
rutas, protección y alcance. Los ejemplos de motor corresponden al uso independiente.

# Guía completa de backup-cuentas 3.2.0

## Reanudar un respaldo interrumpido

Como usuario efectivo **zimbra**, recupere el ID exacto del log operativo o del
directorio bajo trabajo/backup. Repita las opciones originales de origen,
protección, alcance y rutas. Ejemplo para una corrida cifrada con rutas
predeterminadas en Zimbra 10.1.x, desde el directorio del componente:

    bash BackupCuentasZimbra-10-v3.bash --gpg-recipient HUELLA_ORIGINAL --resume ID --dry-run
    bash BackupCuentasZimbra-10-v3.bash --gpg-recipient HUELLA_ORIGINAL --resume ID

Para Zimbra 8.8.x use BackupCuentasZimbra-8-v3.bash. En el bundle rc5 use
el launcher szt-backup-cuentas con --expected-zimbra-series y los mismos argumentos.
En la simulación se validan las rutas, el bloqueo, el contrato y el inventario.
En una corrida que todavía no llegó a congelar el inventario, la simulación informa
que falta ese paso. La ejecución real puede inicializarlo en ese caso.

Un ID de v3.2.0 tiene el prefijo BackupConfig-zimbra88-v3-r32- o su equivalente
para 10.1. Los parciales de v3.1.2 se conservan para diagnóstico y requieren una
corrida nueva. La reanudación comprueba el inventario original por nombre y UUID,
reutiliza capturas íntegras, repite unidades fallidas y vuelve a consultar los hashes
de contraseña si el perfil los incluye. Las cuentas agregadas, renombradas,
eliminadas o reemplazadas desde la captura original bloquean la continuación.

Un código cero indica publicación verificada o simulación correcta según el modo.
Con error, preserve el parcial y consulte el log operativo. Si ya existe una pareja
publicada, el programa vuelve a comprobar el checksum. Un archivo que no coincide
o un checksum huérfano sin parte registrada exige conciliación manual. El hash
externo verifica integridad y debe custodiarse de forma independiente para validar
procedencia. Consulte DISENO-REANUDACION.md y VALIDACION.md para límites y rollback.


Esta entrega contiene la política actual de permisos y el manual completo de operación.
Conservar ambos en cada versión y al componer futuros bundles.

# Compatibilidad de permisos — backup-cuentas 3.2.0

Fecha: 2026-10-28, Ecuador. Cambia la publicación de nuevas capturas, sin modificar
backups existentes ni la corrida de restore en curso.

El productor sigue ejecutándose como **zimbra**. No utiliza sudo ni cambia el
propietario del staging a root. GNU tar declara UID/GID numéricos **0:0** en todos
los miembros del archivo y elimina permisos de grupo/otros y bits especiales.
Directorios: 0700. Archivos ordinarios, incluidos hashes: 0600. Archivos previamente
ejecutables pueden quedar 0700; no se importan ni se ejecutan como programas.
Cambian los metadatos del TAR, no bytes de archivos ni checksums internos.

La política se aplica antes de GPG y cubre .tar.gz y .tar.gz.gpg. El artefacto externo
y los directorios de captura siguen perteneciendo a zimbra con permisos privados.
No cambiar datos/configuracion, trabajo/backup, locks/backup ni logs/backup a root.
El preflight exige GNU tar antes de capturar. No se añadieron parámetros para omitir
estas protecciones, cambiar algoritmos de contraseña ni relajar el restaurador.

Manifest schema 1.1 se conserva. Campo nuevo, aditivo:

```json
"archive_file_attributes": {
  "policy": "root-root-private-v1",
  "owner_uid": 0,
  "owner_gid": 0,
  "group_other_access": false
}
```

Está bajo protection. Los lectores V3 anteriores pueden ignorarlo. El conjunto
verificado es compatible con el lector de restore-cuentas 2.0.3. El backup guarda
userPassword sin convertirlo; SSHA512 se admite en el restaurador desde 2.0.3.

## Instalación y captura

Conservar juntos los tres scripts y la documentación en la carpeta nueva
`/opt/backup_tools/versiones/1.2.0-rc1/libexec/backup-cuentas/3.2.0/`. No reemplazar
archivos de 3.1.1. Para 8.8 usar BackupCuentasZimbra-8-v3.bash; para 10.1 la entrada
BackupCuentasZimbra-10-v3.bash. Ejemplo de preflight de origen8.8, desde root:

```bash
runuser -u zimbra -- /usr/bin/env bash \
  /opt/backup_tools/versiones/1.2.0-rc1/libexec/backup-cuentas/3.2.0/BackupCuentasZimbra-8-v3.bash \
  --include-password-hashes --allow-plaintext \
  --accept-plaintext-password-hash-risk --dry-run
```

El ejemplo usa modo de emergencia sin cifrar por opción explícita; preferir GPG
para custodia habitual. Tras revisar alcance, permisos/capacidad y custodia, la
captura real usa esos mismos argumentos sin --dry-run. Parámetros completos y
ejemplos de GPG y rutas están en la guía completa. No ejecutar el motor como root.
El .tar.gz publicado sigue siendo de zimbra 0600; solo su contenido serializado
declara root. La política no cambia configuraciones, dominios ni cuentas Zimbra.

El launcher del bundle actual no se actualiza por copiar este componente. El
bundle candidato 1.2.0-rc1 selecciona 3.2.0 explícitamente e incluye estas guías.

## Preparación en destino, como root

El código instalado debe ser propiedad de root y legible/ejecutable por zimbra:
carpetas de programa y scripts 0755. Este permiso del software no debe confundirse
con los datos privados 0700/0600. Verificar también acceso de zimbra por los padres
de libexec; no ampliar permisos de los directorios que contienen respaldos reales.

Verificar origen autorizado, checksum externo y tabla segura de rutas relativas,
sin enlaces/salidas fuera del conjunto antes de extraer. Un checksum de origen
desconocido no autentica el archivo: custodiar la huella por canal independiente.
Usar carpeta de extracción nueva 0700, nunca /opt/zimbra ni un conjunto existente.
La siguiente secuencia corresponde a un TAR ya verificado; sustituir IDENTIFICADOR
por el valor real y disponer de la carpeta padre privada con propietario root:

```bash
umask 077
ARCHIVO=/opt/backup_tools/datos/configuracion/BackupConfig-IDENTIFICADOR.tar.gz
DESTINO=/opt/backup_tools/trabajo/restore/cuentas/preparacion-IDENTIFICADOR
mkdir -m 0700 -- "$DESTINO"
tar --extract --gzip --file "$ARCHIVO" --directory "$DESTINO" \
  --same-owner --numeric-owner --same-permissions
```

Ejecutar como root. Para GPG, primero verificar sidecar y descifrar bajo custodia de
claves a un TAR privado; después aplicar revisión de tabla y extracción iguales.
No usar --no-same-owner ni extraer como zimbra: un usuario sin privilegios no puede
crear archivos de root. Si NAS/root-squash/FAT o montaje sin POSIX impide metadatos,
usar almacenamiento Linux compatible para la preparación de restore.

Verificar `sha256sum -c SHA256SUMS` dentro del conjunto y consultar con stat los
archivos de hashes sin mostrarlos: root:root 0600 y directorios root:root 0700.
Mantener ACL coherentes. Una extracción Windows no demuestra permisos POSIX.
Pasar a inspect/plan la raíz del conjunto extraído, no su carpeta contenedora.

## Respaldos previos, rollback y evidencia

No reempaquetar ni recalcular checksums de los backups ya publicados. El cambio
afecta nuevas capturas. El anterior que ya preparaste puede seguir usándose con
su corrección acotada de propietario/permisos: no requiere volver a respaldar.
Continuar la corrida restore con su run_id; esta entrega no altera su journal.

Rollback del programa: volver al release 3.1.1 conservado para futuras capturas,
sin borrar respaldos. Un fallo de TAR impide publicar el artefacto final; conservar
el diagnóstico y la limpieza sensible que realiza el programa como antes.
Es un backup lógico en línea, sin consistencia transaccional global ni mensajes;
no es imagen completa ni evidencia forense de propietarios originales del sistema.

VALIDACION.md registra pruebas con fixtures ficticios en Ubuntu WSL, GNU tar y
extracción root, sin servidor Zimbra. GPG simulado solo comprueba el flujo, no
criptografía ni disponibilidad de claves. Hace falta captura/restauración real
controlada por build y una prueba de autenticación antes de producción.

Fuente primaria consultada 2026-10-28:
https://www.gnu.org/software/tar/manual/html_node/Option-Summary.html


# Backup lógico V3 de configuración y cuentas Zimbra OSE

Versión actual del motor: **3.2.0**.

La 3.2.0 conserva `/opt/backup_tools/datos/configuracion` como destino por defecto y las rutas de staging, bloqueo y log operativo en `trabajo/backup`, `locks/backup` y `logs/backup`. Cada ruta admite un parámetro explícito. El `.part` del archivo final sigue creándose en el destino para publicación atómica. Las versiones previas se conservan sin cambios.

Política heredada de 3.1.2: el TAR declara UID/GID 0:0 y permisos privados sin cambiar el propietario
del staging ni requerir root para capturar. Extraer como root conservando metadata;
ver POLITICA-PERMISOS-Y-EXTRACCION.md, incluido íntegro al principio de GUIA-DE-USO.md
y README.md. El productor, sus directorios y su archivo externo siguen siendo de zimbra.

Corrección 3.0.1: los acumuladores de cuentas exitosas y fallidas usan
asignaciones aritméticas que no devuelven un falso error cuando el valor
acumulado es cero bajo `set -e`. V3.0.0 podía detenerse después del primer lote
correcto con `BATCH_FAILED=0`.

## 1. Decisión y objetivo

La V2 **no permite** la combinación solicitada: `--include-password-hashes`
termina con error cuando no se proporciona `--gpg-recipient`.

La V3 conserva ese comportamiento como opción recomendada y agrega un modo de
emergencia explícito para crear un `.tar.gz` sin cifrar que incluya el valor
actual de `userPassword` de cada cuenta. La finalidad es conservar material de
migración desde Zimbra OSE 8.8.x hacia un servidor Zimbra 10.1.x.

El backup no ejecuta una restauración ni autoriza cambios en el servidor
destino. La restauración lógica V3 se entrega como herramienta independiente,
con inspección, plan y registro de ejecución. Restore-cuentas2.0.3 es desatendido,
genera su propio plan y exige identificadores de checkpoint/aprobador/ventana;
no consume el plan aprobado por SHA de versiones1.x. Consultar su guía completa
en su release; no mezclar parámetros de motores distintos.

## 2. Límites de recuperación y autorización

El backup incluye configuración lógica LDAP, dominios, COS, cuentas, aliases,
listas, recursos, identidades, firmas, filtros, fuentes de datos, contexto del
nodo e inventarios. Con la opción indicada también incluye el hash actual de la
contraseña.

No incluye mensajes, carpetas, contactos, calendarios, tareas, blobs, índices,
bases de datos de mailboxd, un LDAP físico consistente, certificados o claves
privadas. Por tanto, no es un backup completo de la plataforma.

Un salto 8.8.x -> 10.1.x es una migración, no una restauración idéntica. La V3
preserva entradas necesarias, pero no garantiza por sí sola que todos los
atributos o formatos de hash sean aceptados por el build Zimbra 10 de destino.

## 3. Entradas requeridas

Antes de ejecutar se deben registrar:

- Salida completa de `zmcontrol -v`, edición FOSS/OSE y patch de Zimbra 8.8.x.
- Versión y arquitectura de Ubuntu, kernel, FQDN, roles y topología.
- Mecanismo de autenticación de cada dominio: interno, LDAP o AD externo.
- Raíz absoluta de backup, filesystem, propietario, permisos, espacio, inodos y
  condición de montaje.
- Custodio del archivo, medio de traslado, destino, ventana y fecha límite para
  eliminar las copias sin cifrar.
- Build/procedencia, Ubuntu, topología y política de colisiones del Zimbra 10.1.x
  destino.

El script detecta y registra parte de este contexto, rechaza otras ramas y exige
ejecución como usuario `zimbra`.

## 4. Salidas

La estructura completa y el dataset sanitizado se documentan en
[`ESTRUCTURA-ARCHIVOS-BACKUP-CUENTAS-V3.md`](ESTRUCTURA-ARCHIVOS-BACKUP-CUENTAS-V3.md).

Una ejecución correcta publica:

- `BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz`.
- El sidecar `.sha256` correspondiente.
- Dentro del archivo: `MANIFEST.json`, `SHA256SUMS`, inventarios, atributos,
  bitácora y estados por cuenta.
- Los hashes solicitados bajo
  `zimbra/sensitive/password-hashes/ID.attrs`, relacionados con la cuenta por
  `inventory/accounts-index.tsv`.

La V3 exporta únicamente `userPassword`; deliberadamente no agrega
`zimbraPasswordHistory`, porque no es necesario para mantener la contraseña
actual y aumenta la exposición y el riesgo de incompatibilidad/caducidad.

La vista general `account.attrs` elimina `userPassword` y
`zimbraPasswordHistory`, para que las credenciales queden en un ámbito único y
reconocible.

## 5. Flujo y fases

1. Validar argumentos, usuario, edición y versión exacta.
2. Resolver la raíz de backup, medir capacidad e inodos y adquirir un bloqueo.
3. Crear staging único dentro del filesystem destino con `umask 077`.
4. Capturar contexto del nodo y configuración lógica por componentes.
5. Exportar cuentas con concurrencia y timeout acotados.
6. Separar el hash actual en el directorio sensible cuando fue solicitado.
7. Crear manifest, calcular SHA-256 interno y verificarlo.
8. Empaquetar, validar la tabla del tar y publicar mediante rename.
9. Calcular el SHA-256 externo y retirar el staging exitoso.

Ante un fallo parcial, el script devuelve código no cero, no publica un backup
completo y elimina los temporales de hashes que conoce. Conserva el staging no
sensible como evidencia para diagnóstico.

## 6. Modo de emergencia sin cifrado

El modo requiere las tres opciones simultáneas:

- `--allow-plaintext`
- `--include-password-hashes`
- `--accept-plaintext-password-hash-risk`

La tercera opción no puede usarse sola ni junto con GPG. Evita que una tarea
antigua, un error de tipeo o una ejecución automática empiece a publicar hashes
sin una decisión inequívoca.

`--include-system-config` continúa exigiendo GPG. No es necesario para exportar
la configuración lógica de Zimbra; se refiere a una lista permitida de archivos
de Ubuntu bajo `/etc`.

### Preparar el destino

Ejecutar como `root`, usando como raíz el punto de montaje exacto de un volumen
dedicado ya montado:

```bash
mountpoint -q /mnt/zimbra-backup-v3
chown zimbra:zimbra /mnt/zimbra-backup-v3
chmod 0700 /mnt/zimbra-backup-v3
```

No usar `/opt/zimbra`, `/tmp`, un directorio compartido, una carpeta sincronizada
sin control de acceso ni el mismo filesystem cuya pérdida se pretende cubrir.

### Preflight sin crear el backup

```bash
su - zimbra -c '/ruta/BackupCuentasZimbra-8-v3.bash \
  --backup-root /mnt/zimbra-backup-v3 \
  --require-mountpoint \
  --jobs 1 \
  --allow-plaintext \
  --include-password-hashes \
  --accept-plaintext-password-hash-risk \
  --dry-run'
```

El `dry-run` comprueba argumentos, identidad, herramientas, edición y versión de
Zimbra. No escribe archivos y no sustituye la validación manual del montaje,
capacidad y permisos del destino.

### Ejecución real

```bash
su - zimbra -c '/ruta/BackupCuentasZimbra-8-v3.bash \
  --backup-root /mnt/zimbra-backup-v3 \
  --require-mountpoint \
  --jobs 1 \
  --min-free-mib 1024 \
  --command-timeout 120 \
  --allow-plaintext \
  --include-password-hashes \
  --accept-plaintext-password-hash-risk'
```

Empezar con `--jobs 1` en el servidor de emergencia. Solo elevarlo después de
observar carga, latencia de LDAP/mailboxd, cola, IOPS y espacio.

## 7. Verificación inmediata

Trabajar con el nombre exacto emitido por el script:

```bash
cd /mnt/zimbra-backup-v3
sha256sum -c BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz.sha256
tar -tzf BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz >/dev/null
stat -c '%a %U:%G %n' BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz
```

El modo esperado es `600` por `umask 077`. Comprobar además en una copia de
trabajo protegida:

- `MANIFEST.json` con `status=complete`, `password_hashes=true`,
  `password_history=false`, `protection.mode=plaintext` y
  `password_hashes_stored_plaintext=true`.
- `sha256sum -c SHA256SUMS` dentro del conjunto extraído.
- Conteo de cuentas y un archivo no vacío por cada ID esperado.
- Presencia de `userPassword` solo en `zimbra/sensitive/password-hashes/`.
- Ausencia de errores y revisión de `logs/optional_warnings.tsv`.

El sidecar SHA-256 detecta corrupción accidental, pero un atacante con acceso de
escritura al archivo y al sidecar puede reemplazar ambos. Copiar el conjunto a
un medio con acceso restringido o inmutable y registrar su hash por un canal
separado.

## 8. Riesgos y controles compensatorios

Un hash sin cifrar no revela directamente la contraseña, pero permite cracking
offline y puede reutilizarse para tomar control de la cuenta si se importa a un
servidor compatible. Todo el archivo también contiene PII, aliases, filtros,
firmas, topología y posibles secretos de fuentes de datos.

Controles mínimos para este modo:

- Directorio `0700`, artefactos `0600`, acceso solo al custodio autorizado.
- Volumen dedicado; preferentemente cifrado a nivel de disco aunque el archivo
  no use GPG.
- Sin copia por correo, chat, almacenamiento público o estación no administrada.
- Transporte mediante canal cifrado y verificación SHA-256 al recibir.
- Una segunda copia fuera del fallo común; preferentemente inmutable.
- Inventario de cada copia, responsable y fecha de destrucción segura.
- Rotación de contraseñas y revocación de sesiones si se pierde el control de
  cualquier copia.

## 9. Uso posterior en Zimbra 10.1.x

La documentación de Zimbra 10 describe `userPassword` como un valor almacenado
en SSHA. La documentación histórica de migración muestra que `userPassword`
puede modificarse con `zmprov`, pero la propia página está archivada y advierte
que no es válida ni soportada para versiones recientes. En consecuencia, la
compatibilidad debe tratarse como hipótesis y probarse con el build exacto.

Antes de una migración real:

1. Verificar el prefijo/formato de los hashes exportados sin imprimirlos.
2. Confirmar autenticación interna en el dominio; no importar un hash local para
   LDAP/AD externo sin una decisión explícita.
3. Crear una cuenta ficticia `pending` en un laboratorio Zimbra 10.1.x.
4. Aplicar el hash mediante entrada batch/archivo `0600` o stdin controlado, no
   como argumento visible de proceso ni como script guardado.
5. Probar autenticación de esa cuenta y comportamiento de cambio/caducidad.
6. Crear el plan completo con mapeos de dominio, COS y servidor. No copiar UUIDs
   del Zimbra 8 ni aplicar atributos desconocidos o calculados.
7. Mantener cuentas `pending` o `locked` hasta verificar el lote; administradores
   se restauran aparte desde una allowlist aprobada.

El archivo V3 es una entrada para esa migración; no reemplaza el plan, el
checkpoint, el rollback ni la prueba de laboratorio.

## 10. Criterios de aceptación

La implementación queda validada estáticamente cuando pasan sintaxis, pruebas
de opciones, separación/redacción de hashes, perfiles 8.8/10.1 y seguridad de
rutas tar. El backup de un servidor queda aceptado cuando, además:

- La ejecución termina en `0` sin cuentas fallidas.
- El checksum externo y todos los checksums internos son válidos.
- Manifest, conteos, inventarios y permisos coinciden con lo esperado.
- Existe una copia externa verificada y custodiada.
- Se documenta una restauración de muestra en laboratorio y su RTO observado.

Hasta realizar la última prueba, el estado máximo es: **verificado
estructuralmente; recuperación no demostrada**.

## 11. Rollback y limpieza

El backup es de solo lectura respecto de Zimbra. Si falla, no cambia cuentas ni
servicios; el rollback consiste en aislar el staging incompleto, revisar la
bitácora y reejecutar después de corregir el precheck. No borrar staging o
artefactos mediante globs ni rutas construidas.

Cuando el conjunto ya se haya importado, verificado y reemplazado por una copia
protegida, la eliminación del archivo sin cifrar debe ser una operación separada:
resolver la ruta canónica exacta dentro de la raíz autorizada, registrar el
SHA-256/ID, confirmar que no es la única copia recuperable y obtener autorización
del custodio.

## 12. Fuentes primarias consultadas

Consultadas el 2026-09-14:

- Zimbra, referencia oficial de `zmprov` y comandos de cuentas:
  <https://github.com/Zimbra/adminguide/blob/develop/cmdlineutils.adoc>
- Zimbra 10, guía de configuración y definición de `userPassword`:
  <https://zimbra.github.io/documentation/zimbra-10/config-guide.html>
- Zimbra 10, guía administrativa y modelo de aprovisionamiento:
  <https://zimbra.github.io/documentation/zimbra-10/adminguide.html>
- Zimbra 8.8.11, guía administrativa histórica:
  <https://zimbra.github.io/adminguide/8.8.11/adminguide-8.8.11.pdf>
- Zimbra Tech Center, referencia histórica archivada de migración de hashes:
  <https://wiki.zimbra.com/wiki/Password_Migration>

Las fuentes históricas no convierten el salto 8.8.x -> 10.1.x en una ruta
soportada. Registrar el build/tag/procedencia real y el resultado de laboratorio.
