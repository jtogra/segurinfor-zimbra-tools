# Backup lógico V3 de configuración y cuentas Zimbra OSE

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
