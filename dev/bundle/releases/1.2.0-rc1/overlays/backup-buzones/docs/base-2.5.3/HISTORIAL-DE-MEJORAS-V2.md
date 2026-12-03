# Evolución del respaldo de buzones: 2.0.0 a 2.5.1-rc1

Fecha de revisión: 2026-10-20. Este historial compara **el capturador de buzones** disponible en el proyecto. Se revisaron las carpetas históricas `Zimbra Soporte/respaldar/mensajes/backup-mensajes-v2.*`, las candidatas en `scripts/backup/mensajes/`, notas de versión y diferencias de código. Las restauraciones tienen su propio historial. Una mejora implementada no equivale a una restauración probada.

| Versión | Mejora o cambio frente a la anterior | Efecto sobre conjuntos y operación |
|---|---|---|
| **2.0.0** | Primera familia V2 separada de V1: inventario congelado, selección por dominio y exclusión técnica explícita, continuación tras fallos por cuenta, progreso, validación TGZ, SHA-256, publicación sin sobrescribir, GPG y control de espacio/inodos. Incluía réplica NAS dentro del flujo. | Conjuntos reanudables; perfiles iniciales Zimbra 8.8.15 P46 y 10.1 FOSS. Era exportación lógica de buzones, no backup integral del servidor. |
| **2.0.1** | Sustituyó la descarga Java `zmmailbox getRestURL` por HTTPS/REST en bloques de 1 MiB con autenticación SOAP delegada. Añadió verificación TLS y rechazo de respuestas vacías, truncadas, redirects y HTTP inesperado. | Redujo el riesgo de agotar el heap Java en buzones grandes. Admitió `/opt/backupZimbra` además de `/opt/backupZimbra26`; requirió configurar endpoints HTTPS. |
| **2.0.2** | Corrigió la lectura de `localconfig.xml`: si `zimbra_ldap_user` no aparece de forma explícita, usa el valor predeterminado `zimbra`; exige contraseña local no vacía. | Evitó un falso fallo de precheck sin inventar credenciales. |
| **2.0.3** | Añadió selección exacta y wrappers por Zimbra 8.8.15 P45, P46 y P47 sobre Ubuntu 20.04, con avisos diferenciados. | La reanudación verifica el perfil congelado y rechaza un patch distinto. La entrada histórica 8.8 quedó asociada a P46. |
| **2.0.4** | Amplió la captura a mensajes, contactos, calendarios, tareas, firmas, filtros y etiquetas; `messages` usa `is:anywhere` para incluir Spam y Trash. Añadió `--components`, evidencia SOAP para vacíos y hashes internos por componente. Sumó perfil GA3869/P45 sobre Ubuntu 18.04. | Cambió de un TGZ simple de mensajes a `cuenta.tgz[.gpg]` con `COMPONENTS.json` (`account-bundle-v1`). Los IDs 2.0.3 no se reanudan con 2.0.4. |
| **2.1.0-rc1** | Empaquetó el motor 2.0.4 como candidata autocontenida con manual, perfiles, casos de uso y límites documentados. | Sin cambio funcional de captura. Registró `tool_version=2.1.0-rc1` y rechazó reanudación con IDs de otra versión. |
| **2.2.0-rc1** | Añadió un **programa separado** para copiar a NAS un conjunto local ya completo: prechecks, staging remoto, validación, publicación sin sobrescribir y manifiesto de transferencia firmado con OpenPGP. | No volvió a exportar buzones ni cambió la captura frente a 2.1.0. La copia NAS seguía pendiente de laboratorio. |
| **2.2.1-rc1** | Añadió `--scope days --days N` (1 a 3650 días). Congeló N y corte UTC para usar el mismo filtro en búsqueda SOAP, descarga REST y reanudación. | Contactos y demás componentes continuaron completos; solo los mensajes reciben el filtro temporal. Los IDs 2.2.0 requieren sus binarios originales. |
| **2.3.0-rc1** | Unificó los wrappers por patch en un solo programa con `perfiles_zimbra.tsv`, detección automática y `--profile`. Añadió `--accounts-file` e informe de cuentas solicitadas no encontradas. Retiró del paquete la copia NAS y sus menús, y eliminó un ejemplo con dominio real. | Un conjunto sin pendientes termina en `complete`. Los IDs de otras versiones se reanudan con su paquete original. En esta versión una lista solicitada con ausentes podía producir un manifest `complete` para las cuentas encontradas; emitía código 6. |
| **2.4.0-rc1** | Corrigió el estado de `--accounts-file`: cualquier cuenta solicitada no capturada deja `RUN_STATE=partial`, `capture_status=partial` y código 4. Añadió SHA-256 del selector congelado al manifest. | Hace visible que el conjunto no cubre toda la lista solicitada. Conserva formato y perfiles de 2.3.0. |
| **2.5.0-rc1** | Integró la raíz predeterminada `/opt/backup_tools/datos/buzones` y conservó como opciones explícitas las raíces heredadas `/opt/backupZimbra26` y `/opt/backupZimbra`. Añadió guía de endpoints HTTPS y operación en sesión persistente. | Se instaló como candidata en la estructura `backup_tools`. En la corrida analizada terminó parcial: 169/N cuentas correctas, 120 TGZ rechazados por `\` en un nombre interno y una colisión pendiente. La guía no implica que el cambio de raíz haya sido la causa de esos fallos. |
| **2.5.1-rc1** | Ajustó la validación del TGZ opaco para permitir `\` solo dentro del nombre final de un archivo regular; conserva rechazo de rutas absolutas, traversal, enlaces, dispositivos, barras en directorios y alias Windows. Mejoró el motivo de rechazo del verificador `tar`. Permite reanudar un ID 2.5.0 preservando la versión registrada en bundles y manifest. | Ocho pruebas sintéticas, compilación Python, `bash -n` en servidor y lectura de **un** TGZ real previamente rechazado pasaron. La cuenta en colisión no se repara automáticamente. No existe aún una restauración de laboratorio de 2.5.x. |

## Cambios de contrato que afectan integración

- **Formato:** 2.0.4 introdujo `account-bundle-v1`; no mezclarlo con el TGZ simple de 2.0.0–2.0.3. El contenedor exterior y los TGZ internos cumplen funciones distintas.
- **Versión registrada:** las versiones candidatas normalmente reanudan solo IDs de su propia versión. La excepción implementada es 2.5.1-rc1 sobre un ID 2.5.0-rc1, conservando `tool_version=2.5.0-rc1` en ese conjunto. Esta compatibilidad aún requiere comprobar el resultado real de la reanudación.
- **Alcance:** `full` y `last365` preceden a `days`; desde 2.2.1 el corte temporal queda fijo. Desde 2.3 existe selección por archivo; desde 2.4 una cuenta solicitada ausente impide declarar completitud.
- **NAS:** la réplica integrada de la familia inicial se separó en 2.2.0 y se retiró del paquete 2.3.0. No asumir que `--nas-root` existe en las candidatas actuales.
- **Raíces:** 2.5.0 añadió `/opt/backup_tools/datos/buzones` como default. Cambiar la ruta predeterminada no migra automáticamente datos ni IDs guardados en otra raíz.
- **Restauración:** el restaurador candidato 1.4.0-rc1 revisado declara fuentes hasta 2.4.0-rc1. No afirmar compatibilidad de restauración 2.5.x ni migración 8.x→10.x recuperable hasta adaptar el restaurador y probarla en laboratorio.

## Evidencia y límites de esta revisión

Las versiones 2.0.0–2.2.0 se contrastaron principalmente con `docs/backup-mensajes/CHANGELOG.md`, las notas de cada paquete y la presencia de sus programas. Para 2.2.1–2.4.0 se consultaron sus notas/README y las condiciones relevantes del código. Para 2.5.0–2.5.1 se revisaron código y `change.log`, junto con la salida operativa facilitada por el titular. No hay evidencia de una prueba de restauración completa para estas versiones en este proyecto; «validado estructuralmente» describe solo lectura, inventario y hashes, no recuperabilidad funcional.

Fuentes principales en el repositorio:

- `docs/backup-mensajes/CHANGELOG.md` y `docs/backup-mensajes/MOTOR-DE-CAPTURA-POR-VERSION-2026-10-08.md`.
- `Zimbra Soporte/respaldar/mensajes/backup-mensajes-v2.0.1/CORRECCION-EXPORTADOR-V2.0.1.md`.
- `Zimbra Soporte/respaldar/mensajes/backup-mensajes-v2.0.4/docs/NOTAS-DE-VERSION.md`.
- `Zimbra Soporte/respaldar/mensajes/backup-mensajes-v2.1.0-rc1/docs/NOTAS-DE-RELEASE-CANDIDATE.md` y sus equivalentes 2.2.0, 2.2.1 y 2.3.0.
- `Zimbra Soporte/respaldar/mensajes/backup-mensajes-v2.4.0-rc1/README.md`.
- `scripts/backup/mensajes/v2.5.0-rc1/README.md` y `scripts/backup/mensajes/v2.5.1-rc1/change.log`.
