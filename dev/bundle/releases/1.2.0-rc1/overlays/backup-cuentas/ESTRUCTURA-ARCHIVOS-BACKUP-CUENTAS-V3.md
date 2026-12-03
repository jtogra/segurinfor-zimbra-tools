# Estructura de archivos del backup lógico de cuentas V3

## Política de archivo heredada de 3.1.2

El esquema lógico continúa en 1.1. El TAR declara propietario numérico 0:0 y modos
privados para sus miembros; staging y archivo externo siguen siendo de zimbra.
protection.archive_file_attributes declara policy=root-root-private-v1, owner_uid=0,
owner_gid=0 y group_other_access=false. Esta declaración no modifica contenido de
account.attrs, hashes, firmas, filtros ni checksums internos. Extraer como root
conservando propietario numérico y permisos según POLITICA-PERMISOS-Y-EXTRACCION.md.
Los respaldos anteriores pueden carecer de este campo y conservar dueño zimbra.

## 1. Propósito

Esta guía describe los archivos creados por `BackupCuentasZimbra-v3.bash`
versión 3.2.0, tanto en el filesystem de destino como dentro del archivo final.
Está destinada a operadores, revisores y responsables de una futura migración
Zimbra OSE 8.8.x -> Zimbra 10.1.x.

El backup contiene configuración lógica e identidades. No contiene mensajes,
blobs, índices ni bases de datos de buzones y no constituye por sí solo un
backup completo de Zimbra.

## 2. Dataset de ejemplo

Se incluye un conjunto sanitizado y verificable en:

un fixture ficticio generado durante tests/test_configuration_contract.bash (en la raíz del repositorio del bundle)

El dataset representa:

- Un servidor ficticio `mail.example.test`.
- Dos dominios reservados para pruebas: `example.test` y `subsidiaria.test`.
- Tres cuentas ficticias; una de ellas está en estado `locked`.
- Una lista de distribución y un recurso de calendario.
- Hashes `{SSHA}` deliberadamente inválidos y no utilizables.
- Dos advertencias opcionales de ejemplo.
- Ejecución sin GPG, con hashes incluidos y configuración de `/etc` excluida.

El fixture no debe restaurarse. Su finalidad es explicar relaciones, formatos y
procedimientos de verificación sin usar información productiva.

## 3. Estructura del filesystem de destino

Durante y después de una ejecución pueden existir los siguientes elementos:

```text
BACKUP_ROOT/                    [por defecto: /opt/backup_tools/datos/configuracion]
├── .BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz.part
│                                                        [temporal]
├── .BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz.gpg.part
│                                                        [temporal, con GPG]
├── .BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz.sha256.part
│                                                        [temporal]
├── .BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz.gpg.sha256.part
│                                                        [temporal, con GPG]
├── BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz
├── BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz.sha256
├── BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz.gpg
│                                                        [alternativa con GPG]
└── BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz.gpg.sha256
                                                         [alternativa con GPG]
```

No aparecen al mismo tiempo las dos variantes finales:

| Modo | Archivo final | Sidecar |
|---|---|---|
| Texto claro autorizado | `BACKUP_ID.tar.gz` | `BACKUP_ID.tar.gz.sha256` |
| Cifrado GPG | `BACKUP_ID.tar.gz.gpg` | `BACKUP_ID.tar.gz.gpg.sha256` |

El staging se guarda bajo `/opt/backup_tools/trabajo/backup/`; el lock en
`/opt/backup_tools/locks/backup/backup-config-v3.lock` y el log operativo en
`/opt/backup_tools/logs/backup/BACKUP_ID.log`. Cada raíz puede cambiarse con
`--work-root`, `--lock-root` o `--log-root`. El staging puede usar otro filesystem:
los archivos `.part` del tar y su sidecar se crean en `BACKUP_ROOT`, de modo que
el `mv` final se mantiene dentro del mismo filesystem.

### Ejecución correcta

El script crea el conjunto bajo `trabajo/backup`, verifica el contenido, construye el
archivo final y elimina el directorio de staging. Solo permanecen el archivo
publicado, su sidecar, el lock reutilizable y el log operativo externo.

### Ejecución fallida

El staging se conserva con `RUN_STATUS.tsv` en estado `failed`. Los hashes y
archivos de publicación parcial conocidos se eliminan. Ese directorio sirve
para diagnóstico, pero no es un backup válido ni debe restaurarse.

## 4. Convenciones del árbol interno

En los árboles siguientes se utilizan estas marcas:

| Marca | Significado |
|---|---|
| `[A]` | Presente en una ejecución completa normal. |
| `[O]` | Opcional; depende del rol, componente o comando disponible. |
| `[H]` | Solo con `--include-password-hashes`. |
| `[S]` | Solo con `--include-system-config`; actualmente exige GPG. |
| `[F]` | Puede aparecer únicamente en un staging fallido. |
| `[T]` | Temporal; nunca debe quedar dentro de un backup publicado. |

## 5. Árbol interno completo

El archivo final contiene un único directorio superior llamado `BACKUP_ID`:

```text
BACKUP_ID/
├── MANIFEST.json                                      [A]
├── SHA256SUMS                                         [A]
├── RUN_STATUS.tsv                                     [A]
├── logs/
│   ├── backup.log                                     [A]
│   └── optional_warnings.tsv                          [A]
├── inventory/
│   ├── admin-accounts.txt                             [A]
│   ├── accounts.raw                                   [A]
│   ├── accounts.txt                                   [A]
│   ├── accounts-index.tsv                             [A]
│   ├── servers.raw                                    [A]
│   ├── servers.txt                                    [A]
│   ├── servers-index.tsv                              [A]
│   ├── domains.raw                                    [A]
│   ├── domains.txt                                    [A]
│   ├── domains-index.tsv                              [A]
│   ├── distribution-lists.raw                         [A]
│   ├── distribution-lists.txt                         [A]
│   ├── distribution-lists-index.tsv                   [A]
│   ├── calendar-resources.raw                         [O]
│   ├── calendar-resources.txt                         [O]
│   └── calendar-resources-index.tsv                   [O]
├── status/
│   └── accounts/
│       ├── 00000001.ok                                [A]
│       ├── 00000002.ok                                [A]
│       └── 00000003.failed                            [F]
├── system/
│   ├── context/
│   │   ├── zimbra-version.txt                         [A]
│   │   ├── ubuntu-version.txt                         [A]
│   │   ├── hostname-fqdn.txt                          [A]
│   │   ├── zmcontrol-status.txt                       [O]
│   │   ├── uname.txt                                  [O]
│   │   ├── timedatectl.txt                            [O]
│   │   ├── filesystems-space.txt                      [O]
│   │   ├── filesystems-inodes.txt                     [O]
│   │   ├── listening-ports.txt                        [O]
│   │   ├── packages.tsv                               [O]
│   │   ├── apt-holds.txt                              [O]
│   │   ├── zimbra-crontab.txt                         [O]
│   │   ├── ufw-status.txt                             [O]
│   │   ├── iptables-v4.rules                          [O]
│   │   ├── iptables-v6.rules                          [O]
│   │   ├── nftables.rules                             [O]
│   │   └── fail2ban-status.txt                        [O]
│   ├── system-config-inventory.tsv                    [S]
│   └── files/                                         [S]
│       └── etc/
│           ├── hosts
│           ├── hostname
│           ├── nsswitch.conf
│           ├── os-release
│           ├── resolv.conf
│           ├── apt/
│           │   ├── sources.list                       [según existencia]
│           │   └── sources.list.d/                    [según existencia]
│           ├── ufw/                                   [según existencia]
│           ├── iptables/                              [según existencia]
│           ├── nftables.conf                          [según existencia]
│           ├── fail2ban/                              [según existencia]
│           ├── netplan/                               [según existencia]
│           ├── systemd/
│           │   ├── resolved.conf                      [según existencia]
│           │   └── timesyncd.conf                     [según existencia]
│           ├── chrony/                                [según existencia]
│           ├── chrony.conf                            [según existencia]
│           ├── ntp.conf                               [según existencia]
│           ├── logrotate.d/zimbra                     [según existencia]
│           ├── sysctl.conf                            [según existencia]
│           └── sysctl.d/                              [según existencia]
└── zimbra/
    ├── global/
    │   ├── global-config.attrs                        [A]
    │   ├── localconfig-redacted.txt                   [O]
    │   ├── account-loggers.txt                        [O]
    │   ├── freebusy-providers.txt                     [O]
    │   ├── reverse-proxy-urls.txt                     [O]
    │   ├── mta-auth-urls.txt                          [O]
    │   ├── memcached-servers.txt                      [O]
    │   └── zimlets.txt                                [O]
    ├── cos/
    │   └── all-cos.attrs                              [A]
    ├── servers/
    │   └── ID.attrs                                   [uno por servidor]
    ├── domains/
    │   └── ID.attrs                                   [uno por dominio]
    ├── accounts/
    │   └── ID/
    │       ├── account.attrs                          [A]
    │       ├── identities.attrs                       [A]
    │       ├── signatures.attrs                       [A]
    │       ├── data-sources.attrs                     [A]
    │       ├── memberships.txt                        [A]
    │       └── errors.log                             [solo si hubo stderr]
    ├── distribution-lists/
    │   ├── ID.attrs                                   [uno por lista]
    │   └── ID.members                                 [uno por lista]
    ├── calendar-resources/
    │   └── ID.attrs                                   [O, uno por recurso]
    └── sensitive/
        └── password-hashes/
            └── ID.attrs                               [H, uno por cuenta]
```

Durante la fase de cuentas también existe temporalmente:

```text
BACKUP_ID/sensitive-working/password-hashes/ID.attrs    [T]
BACKUP_ID/.../archivo.part                              [T]
```

Antes de generar el manifest, el script mueve ese directorio a
`zimbra/sensitive/password-hashes/`. Ante una salida anormal lo elimina.

## 6. Relación entre inventarios e IDs

Los nombres recuperados desde Zimbra nunca se utilizan directamente como rutas.
Cada tipo de objeto recibe un ID secuencial de ocho dígitos.

Ejemplo de `inventory/accounts-index.tsv`:

```tsv
id	account
00000001	admin@example.test
00000002	ana@example.test
00000003	soporte@subsidiaria.test
```

El ID `00000003` enlaza estos elementos:

```text
inventory/accounts-index.tsv
zimbra/accounts/00000003/account.attrs
zimbra/accounts/00000003/identities.attrs
zimbra/accounts/00000003/signatures.attrs
zimbra/accounts/00000003/data-sources.attrs
zimbra/accounts/00000003/memberships.txt
zimbra/sensitive/password-hashes/00000003.attrs
status/accounts/00000003.ok
```

Los IDs son independientes por inventario. `00000001` puede identificar una
cuenta, un dominio, un servidor y una lista diferentes. Siempre debe consultarse
el archivo `*-index.tsv` de su tipo.

## 7. Función de los archivos principales

| Archivo o directorio | Función |
|---|---|
| `MANIFEST.json` | Describe versión, origen, alcance, conteos, protección y estado del conjunto. No contiene los hashes. |
| `SHA256SUMS` | SHA-256 de todos los archivos cerrados, excepto de sí mismo. Permite detectar corrupción interna. |
| `RUN_STATUS.tsv` | Indica `running`, `complete` o `failed` y su timestamp UTC. Solo `complete` puede publicarse. |
| `logs/backup.log` | Eventos operativos redactados; no debe mostrar cuentas, contraseñas ni valores de configuración. |
| `logs/optional_warnings.tsv` | Secciones no capturadas por componente ausente, rol no aplicable o permisos insuficientes. |
| `*.raw` | Salida original del comando de inventario. |
| `*.txt` | Inventario normalizado, sin líneas vacías, ordenado y sin duplicados. |
| `*-index.tsv` | Mapa entre un ID seguro y el nombre real del objeto. |
| `*.attrs` | Salida de atributos de Zimbra para un objeto o conjunto. No debe ejecutarse como script. |
| `*.members` | Una dirección miembro por línea, extraída de `zimbraMailForwardingAddress` con `zmprov gdl`. No contiene encabezado. `gdlm` consulta las listas a las que pertenece una identidad y no debe usarse para exportar los miembros de una lista. |
| `memberships.txt` | Listas o grupos a los que pertenece una cuenta. |
| `status/accounts/*.ok` | Marcador vacío que confirma que todos los componentes de esa cuenta se capturaron. |
| `errors.log` | Stderr de consultas de una cuenta; si está vacío se elimina. Su presencia exige revisión. |
| `system/context/` | Evidencia del entorno y estado observado al momento de la captura. |
| `system/files/` | Copia opcional de archivos permitidos de Ubuntu, conservando su ruta relativa. |
| `zimbra/sensitive/` | Material de credenciales altamente sensible; solo aparece cuando se solicita. |

## 8. Diferencias según las opciones

### Ejecución predeterminada cifrada, sin hashes

```text
scope.password_hashes = false
zimbra/sensitive/      = ausente
archivo final          = .tar.gz.gpg
```

### Texto claro sin hashes

Requiere `--allow-plaintext`:

```text
scope.password_hashes = false
zimbra/sensitive/      = ausente
archivo final          = .tar.gz
```

### Texto claro con hash actual

Requiere las tres autorizaciones de emergencia:

```text
--allow-plaintext
--include-password-hashes
--accept-plaintext-password-hash-risk
```

Resultado:

```text
scope.password_hashes                         = true
scope.password_history                        = false
protection.mode                               = plaintext
protection.password_hashes_stored_plaintext   = true
zimbra/sensitive/password-hashes/             = presente
```

### Configuración del sistema operativo

`--include-system-config` agrega `system/system-config-inventory.tsv` y
`system/files/etc/...`. Esta opción exige GPG y no es necesaria para obtener la
configuración lógica de Zimbra.

## 9. Lectura del manifest del ejemplo

El manifest sanitizado declara:

```json
{
  "status": "complete",
  "scope": {
    "mailbox_content": false,
    "logical_configuration": true,
    "password_hashes": true,
    "password_history": false,
    "system_configuration": false
  },
  "protection": {
    "mode": "plaintext",
    "password_hashes_stored_plaintext": true
  }
}
```

Los conteos del manifest deben coincidir con los inventarios. Un estado
`complete` no sustituye la validación de `SHA256SUMS`, los conteos ni una prueba
de restauración en laboratorio.

## 10. Verificación del dataset

En Linux o Git Bash:

```bash
cd /ruta/privada/al/arbol-V3-extraido
sha256sum -c SHA256SUMS
```

La comprobación debe terminar sin archivos fallidos.

Para un backup real en texto claro:

```bash
sha256sum -c BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz.sha256
tar -tzf BackupConfig-zimbra88-v3-r32-HOST-UTC-PID.RANDOM.tar.gz >/dev/null
```

Después de extraer una copia de trabajo en un filesystem protegido, ejecutar
`sha256sum -c SHA256SUMS` desde el directorio superior del conjunto.

El sidecar y `SHA256SUMS` detectan corrupción accidental, pero no prueban
autenticidad frente a un atacante que pueda sustituir los datos y sus hashes.

## 11. Clasificación de seguridad

Aunque el ejemplo está sanitizado, en producción deben tratarse como sensibles:

- Inventarios: contienen nombres de cuentas, dominios, listas y servidores.
- Atributos: pueden contener PII, filtros, firmas, aliases y topología.
- `data-sources.attrs`: puede reflejar integraciones externas según el build y
  la configuración real.
- `system/context`: expone versiones, puertos y detalles defensivos.
- `password-hashes`: permite ataques offline y reutilización de credenciales en
  destinos compatibles.

Aplicar `umask 077`, raíz `0700`, artefactos `0600`, transporte cifrado, acceso
mínimo y custodia documentada. Nunca enviar un backup real por correo o chat.

## 12. Lo que no debe inferirse

- Un archivo `.attrs` no es un script de restauración.
- Un ID del origen no debe copiarse como UUID del destino.
- El archivo de configuración no contiene mensajes ni blobs.
- Un backup estructuralmente válido no demuestra que Zimbra 10 acepte todos sus
  atributos o hashes.
- Un staging fallido no equivale a un recovery point.
- Un SHA-256 almacenado junto a los datos no constituye firma ni MAC.

La restauración requiere inventario, plan, mapeos, política de colisiones,
checkpoint, autorización separada, validación por versión y prueba de laboratorio.

## Estado reanudable

status/resume conserva el contrato por huella, el inventario original de nombres
y UUID, fechas UTC de los intentos, el catálogo de configuración compartida y los
catálogos por cuenta. Cada catálogo de cuenta registra la fecha de captura y el
SHA-256 de los cinco archivos lógicos requeridos. El registro transitorio de
publicación se escribe después de generar el TAR y queda en el staging hasta el cierre.
