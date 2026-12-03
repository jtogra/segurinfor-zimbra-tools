> Documento heredado de 2.3.0-rc1. Para ejecutar 2.5.0-rc1 use [GUIA-DE-EJECUCION-V2.5.md](GUIA-DE-EJECUCION-V2.5.md); los ejemplos de rutas de este documento pueden estar desactualizados.

# Compatibilidad, prerrequisitos y dependencias — 2.3.0-rc1

Fecha de revisión: 2026-10-08. Esta matriz es una declaración de lo que el
programa acepta; no equivale a soporte de fabricante ni a recuperación probada.

## Matriz de Zimbra y Ubuntu

`backup_mensajes_zimbra.sh` detecta el perfil comparando `zmcontrol -v` y
`/etc/os-release` con `perfiles_zimbra.tsv`. Debe coincidir exactamente una
fila; si no coincide ninguna, el programa se detiene sin respaldar.

| Perfil | Zimbra exacto | Ubuntu | Estado RC | Gate |
|---|---|---|---|---|
| `zimbra-8.8.15-p45` | 8.8.15 GA4179, P45, FOSS | 20.04 amd64 | No verificado | Ninguno |
| `zimbra-8.8.15-p46` | 8.8.15 GA4179, P46, FOSS | 20.04 amd64 | No verificado | Ninguno |
| `zimbra-8.8.15-p47` | 8.8.15 GA4179, P47, FOSS | 20.04 amd64 | No verificado | Ninguno |
| `zimbra-8.8.15-ga3869-ubuntu18-p45` | 8.8.15 GA3869, P45, FOSS | 18.04 amd64 | No verificado; plataforma fuera de soporte estándar | `--accept-unverified-ubuntu18` |
| `zimbra-10.1-foss` | 10.1.x FOSS | Cualquier Ubuntu | No verificado por build/Ubuntu | `--accept-unverified-zimbra10` |

Destino de la migración de fase 1: Zimbra 10.1.20 GA4876 FOSS sobre Ubuntu
24.04 para todos los clientes. Un perfil nuevo se agrega como fila de la tabla,
sin cambiar el motor, y empieza como `no-verificado`.

No usar con Zimbra Network Edition, Carbonio, otro build, arquitectura o Ubuntu
distinto. Para Zimbra 10.1 se debe registrar el build,
procedencia y versión exacta de Ubuntu, y validarlos antes de uso operativo.

## Prerrequisitos comunes

1. Autorización del propietario, ventana de backup, RPO/RTO y destino definidos.
2. Nodo y rol de Zimbra identificados; `hostname -f`, `zmcontrol -v`, Ubuntu,
   espacio, inodos, puertos y estado de servicios registrados antes de ejecutar.
3. Ejecución como usuario efectivo `zimbra`, nunca como `root`.
4. Raíz existente, privada y propiedad de `zimbra`: `/opt/backupZimbra26` o
   `/opt/backupZimbra`, permisos 0700, espacio suficiente y sin enlace simbólico.
5. Archivo de cuentas técnicas regular, legible por `zimbra`, con permisos 0640
   o más restrictivos y una dirección válida por línea.
6. Resolución TLS funcional hacia los endpoints locales de Zimbra; no desactivar
   validación de certificados para resolver un fallo.
7. Para GPG, la clave pública del destinatario debe existir en el keyring de
   `zimbra`; la clave privada no se instala ni se guarda con el backup.

## Dependencias por Ubuntu

| Componente | Ubuntu 18.04 | Ubuntu 20.04 | Motivo |
|---|---|---|---|
| Bash | 4.x o posterior | 5.x o posterior | Motor |
| Python | 3.6 o posterior | 3.8 o posterior | Capturadores; solo biblioteca estándar |
| GNU coreutils / findutils / util-linux | `timeout`, `sha256sum`, `tar`, `df`, `stat`, `base64`, `sort`, `mktemp`, `findmnt`, `flock`, `numfmt` | Mismos comandos | Validación, capacidad, bloqueo y publicación |
| GnuPG | Requerido con `--protection gpg` | Requerido con `--protection gpg` | Cifrado de bundles |

Instale dependencias desde los repositorios aprobados del sistema y fije las
versiones en el inventario del servidor. Ubuntu 18.04 requiere un plan de
actualizaciones/ESM; su antigüedad es un riesgo que esta herramienta no corrige.

## Dependencias de Zimbra

El usuario `zimbra` debe poder ejecutar y leer los binarios locales:
`/opt/zimbra/bin/zmcontrol`, `zmprov` y `zmmailbox`. La herramienta también usa
las interfaces REST/SOAP locales mediante el capturador Python y una sesión
delegada por cuenta. No suministra ni modifica paquetes, licencias, secretos o
configuración de Zimbra.
