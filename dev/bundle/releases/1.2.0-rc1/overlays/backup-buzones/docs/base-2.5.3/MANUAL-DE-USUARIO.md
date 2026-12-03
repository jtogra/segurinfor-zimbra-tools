> Documento heredado de 2.3.0-rc1. Para ejecutar 2.5.0-rc1 use [GUIA-DE-EJECUCION-V2.5.md](GUIA-DE-EJECUCION-V2.5.md); los ejemplos de rutas de este documento pueden estar desactualizados.

# Manual de usuario — 2.3.0-rc1

## Instalación controlada

Copie **todo** el contenido de este paquete a un directorio administrado, por
ejemplo `/opt/backup_zimbra_tools`; no mezcle auxiliares de versiones distintas.
Como `root`, deje el directorio sin escritura para `zimbra` y permita únicamente
lectura/ejecución del grupo que corresponda. Prepare la raíz de datos por
separado, propiedad de `zimbra`, permisos 0700 y fuera del árbol de programas.

Antes del primer uso, complete los prerrequisitos de
[compatibilidad y dependencias](COMPATIBILIDAD-Y-DEPENDENCIAS.md) y conserve un
registro de las versiones detectadas. El programa no instala dependencias.

## Perfil del servidor

No hay que elegir wrapper: `backup_mensajes_zimbra.sh` lee `zmcontrol -v` y
`/etc/os-release` y busca la fila que coincide en `perfiles_zimbra.tsv`. El log
registra el perfil detectado. GA3869/Ubuntu 18.04 exige además
`--accept-unverified-ubuntu18`, y Zimbra 10.1 exige `--accept-unverified-zimbra10`.
Con `--profile ID` el programa se detiene si el perfil detectado es otro; sirve
para que una tarea programada no corra sobre un servidor equivocado.

## Ejecutar un backup nuevo

Ejecute como `zimbra`, por ejemplo:

```bash
bash /opt/backup_zimbra_tools/backup_mensajes_zimbra.sh \
  --backup-root /opt/backupZimbra26 \
  --domain example.test \
  --scope full \
  --technical-accounts-file /etc/zimbra-mailbox-backup/cuentas_tecnicas.txt
```

Sin `--protection` el asistente pide elegir GPG o texto claro. Sin
`--components`, captura `messages,contacts,calendars,tasks,signatures,filters,tags`.
`--scope last365` y `--scope days --days N` solo limitan los mensajes. `N` debe
ser un entero entre 1 y 3650. Por ejemplo, para 30 días:

```bash
bash ./backup_mensajes_zimbra.sh --scope days --days 30 --domain example.test
```

El menú ofrece la misma elección. El corte UTC se calcula una vez, se guarda
junto con `days` en `RUN_CONFIG.tsv` y no cambia al reanudar. Una ejecución
`--scope days` sin `--days`, o `--days` con otro alcance, termina con error antes
de crear el respaldo. Con `--scope` y `--protection gpg --gpg-recipient` el
programa no abre ningún menú y puede ejecutarse desde cron.

La ausencia de `--domain` significa **todos los dominios del sistema**. Como
esta RC todavía no dispone de `--all-domains`, una ejecución global exige que
el operador revise y apruebe inventario, exclusiones, capacidad y ventana antes
de continuar. Para limitar el impacto, prefiera inicialmente un dominio exacto.

En el ciclo 2.2 RC, `signatures` y `filters` se conservan por compatibilidad pero
son copias auxiliares cuando existe un backup de configuración del mismo
recovery set. El plan de restauración debe elegir una sola fuente autoritativa.

## Respaldar solo una lista de cuentas

Con `--accounts-file RUTA` el programa respalda únicamente las cuentas del
archivo, una dirección por línea (vea `cuentas_a_respaldar.example.txt`). El
archivo debe ser regular y tener permisos 0640 o más restrictivos.

```bash
bash /opt/backup_zimbra_tools/backup_mensajes_zimbra.sh \
  --backup-root /opt/backupZimbra26 \
  --accounts-file /etc/zimbra-mailbox-backup/cuentas_a_respaldar.txt \
  --technical-accounts-file /etc/zimbra-mailbox-backup/cuentas_tecnicas.txt \
  --scope full --protection gpg --gpg-recipient FINGERPRINT
```

Antes de exportar, cada línea se compara con el inventario de `zmprov -l gaa`
sin distinguir mayúsculas. Solo se respaldan las cuentas que existen; las demás
no detienen la ejecución y quedan en `informes/cuentas_no_encontradas.tsv` con
uno de estos motivos:

| Motivo | Significado |
|---|---|
| `no-existe` | Zimbra no tiene esa cuenta principal (un alias también cae aquí). |
| `direccion-invalida` | La línea no es una dirección de correo válida. |
| `fuera-del-dominio` | La cuenta no pertenece al dominio indicado con `--domain`. |
| `excluida-cuenta-tecnica` | Está en el archivo de cuentas técnicas. |

`informes/cuentas_solicitadas.tsv` lista todas las líneas con su resultado
(`incluida`, `duplicada` o uno de los motivos anteriores) y el archivo original
se conserva en `inventario/cuentas_solicitadas.txt`. `MANIFEST.json` resume los
conteos en `requested_accounts`. Si ninguna cuenta del archivo existe, el
programa se detiene antes de exportar y deja el informe escrito. Se puede
combinar con `--domain`; al reanudar se usa la lista original, por eso
`--resume` no admite `--accounts-file`.

Opciones principales: `--backup-root`, `--technical-accounts-file`, `--accounts-file`, `--domain`,
`--scope full|last365|days`, `--days N`, `--components LISTA`, `--protection gpg|plain`,
`--gpg-recipient FINGERPRINT`, `--profile ID`, `--timeout SEGUNDOS`, `--resume ID`
y `--help`. No entregue contraseñas, tokens o claves privadas como opciones.

## Interpretar el resultado

Código `0` indica captura local completa y validación estructural. Código `4`
indica resultado parcial: lea `informes/cuentas_no_respaldadas.tsv`, corrija la
causa y reanude el mismo ID. Código `6` solo aparece con `--accounts-file`:
todas las cuentas encontradas quedaron respaldadas, pero algunas del archivo no
se respaldaron; lea `informes/cuentas_no_encontradas.tsv`. Reanudar no las
agrega: corrija el archivo y cree una ejecución nueva para esas cuentas. Cualquier otro código requiere revisión antes de
reintentar. El ID, el log y los reportes están bajo
`RAIZ/.runs/Mensajes-v2-...`; contienen información sensible.

Para revisar sin modificar:

```bash
sha256sum -c "$RUN_DIR/SHA256SUMS"
cat "$RUN_DIR/RUN_STATE"
cat "$RUN_DIR/MANIFEST.json"
```

No edite manifest, checksum, inventario ni marcadores `.ok`. Una comprobación
de hashes no sustituye la restauración controlada; mantenga la evidencia de esa
prueba junto con el recovery point.

Consulte [Validación y recuperabilidad](VALIDACION-Y-RECUPERABILIDAD.md) para
clasificar correctamente captura, transporte y prueba de restore, y la
[Guía de diagnóstico](GUIA-DE-DIAGNOSTICO.md) antes de reintentar fallos.

## Rollback y recuperación

El programa no altera Zimbra durante el backup; detenerlo deja el conjunto en
estado parcial y conserva los diagnósticos. No borre temporales o conjuntos
parciales automáticamente. La restauración requiere una autorización separada,
validación de manifest y hashes, plan de colisiones, checkpoint del destino y
validación funcional posterior.

