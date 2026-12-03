> Documento heredado de 2.3.0-rc1. Para ejecutar 2.5.0-rc1 use [GUIA-DE-EJECUCION-V2.5.md](GUIA-DE-EJECUCION-V2.5.md); los ejemplos de rutas de este documento pueden estar desactualizados.

# Casos de uso — 2.3.0-rc1

Todos los ejemplos se ejecutan en un entorno autorizado como `zimbra`. Cambie
los valores de ejemplo y no copie datos de producción a tickets o terminales
compartidos.

## UC-01: backup lógico completo de un dominio

**Objetivo:** proteger los siete componentes de las cuentas del dominio.

**Entrada:** servidor con un perfil de `perfiles_zimbra.tsv`, raíz preparada y
archivo de exclusiones. **Salida:** un bundle validado por cuenta o estado
parcial reanudable.

```bash
bash /opt/backup_zimbra_tools/backup_mensajes_zimbra.sh \
  --backup-root /opt/backupZimbra26 \
  --domain example.test \
  --scope full \
  --technical-accounts-file /etc/zimbra-mailbox-backup/cuentas_tecnicas.txt
```

En el menú, seleccione GPG salvo que exista una aceptación explícita del riesgo
de texto claro. Verifique `RUN_STATE`, `MANIFEST.json` y `SHA256SUMS`; después
planifique una restauración de muestra con un procedimiento independiente.

## UC-02: copia complementaria de objetos no-mensaje

**Objetivo:** capturar contactos, calendarios, tareas, firmas, filtros y
etiquetas sin modificar un conjunto anterior.

```bash
bash /opt/backup_zimbra_tools/backup_mensajes_zimbra.sh \
  --backup-root /opt/backupZimbra26 \
  --domain example.test --scope full \
  --components contacts,calendars,tasks,signatures,filters,tags \
  --technical-accounts-file /etc/zimbra-mailbox-backup/cuentas_tecnicas.txt
```

El conjunto recibe un ID nuevo y no tiene el mismo punto de consistencia que
otro backup. Registre ambos IDs en el plan de recuperación.

## UC-03: reanudar una ejecución parcial

**Objetivo:** reintentar solo cuentas pendientes sin sobrescribir cuentas ya
verificadas. **Precondición:** mismo paquete 2.3.0-rc1, mismo perfil detectado y causa
del fallo corregida.

```bash
bash /opt/backup_zimbra_tools/backup_mensajes_zimbra.sh \
  --backup-root /opt/backupZimbra26 \
  --resume Mensajes-v2-host-ejemplo-AAAAMMDDThhmmssZ-123-456
```

No agregue alcance, dominio, componentes, GPG, perfil ni archivo técnico: el
programa los lee de la configuración congelada. Si fue creado por otra versión,
use el paquete original, no esta RC.

## UC-04: Zimbra 10.1 FOSS en laboratorio

**Objetivo:** validar una combinación exacta antes de aprobarla. Añada
`--accept-unverified-zimbra10` únicamente tras registrar build y Ubuntu y crear
una cuenta ficticia con todos los componentes. Exporte, valide, restaure en un
destino aislado y documente resultado/RTO. La aceptación permite probar; no
convierte la plataforma en soportada.

## UC-05: backup global de todos los dominios

**Objetivo:** capturar todas las cuentas no excluidas del sistema. **Riesgo:**
la omisión de `--domain` activa este alcance y puede cambiar sustancialmente
capacidad, duración e impacto.

Antes de ejecutar, valide el inventario global, cuentas técnicas, espacio,
inodos, ventana y destino. Ejecute el programa sin `--domain`, manteniendo
el resto del alcance explícito:

```bash
bash /opt/backup_zimbra_tools/backup_mensajes_zimbra.sh \
  --backup-root /opt/backupZimbra26 \
  --scope full \
  --components messages,contacts,calendars,tasks,tags \
  --technical-accounts-file /etc/zimbra-mailbox-backup/cuentas_tecnicas.txt
```

El ejemplo excluye firmas/filtros porque la configuración es autoritativa en un
recovery set conjunto. Si se solicitan como copia auxiliar, deben quedar
declarados en el manifest y no restaurarse desde ambos motores.

## UC-06: respaldar una lista de cuentas

**Objetivo:** respaldar solo las cuentas que indica el cliente, por ejemplo las
que se migran en un lote.

**Entrada:** archivo con una dirección por línea, permisos 0600. **Salida:**
bundles de las cuentas que existen e `informes/cuentas_no_encontradas.tsv` con
las que no, y el motivo.

```bash
bash /opt/backup_zimbra_tools/backup_mensajes_zimbra.sh \
  --backup-root /opt/backupZimbra26 \
  --accounts-file /etc/zimbra-mailbox-backup/lote1.txt \
  --technical-accounts-file /etc/zimbra-mailbox-backup/cuentas_tecnicas.txt \
  --scope full --protection gpg --gpg-recipient FINGERPRINT
```

Código `6` significa que algunas cuentas del archivo no existían o no eran
válidas; las demás quedaron respaldadas. Si ninguna existe, el programa se
detiene antes de exportar.
