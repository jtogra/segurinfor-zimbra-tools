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
