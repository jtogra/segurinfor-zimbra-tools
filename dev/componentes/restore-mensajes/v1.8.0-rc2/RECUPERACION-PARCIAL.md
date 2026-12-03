> Actualización 1.7.4-rc1: ver RECUPERACION-DE-EJECUCION.md para fix,
> resume --defer-uncertain y resume --account. La excepción de compatibilidad
> admite planes/prechecks clásicos 1.7.2-rc1 intactos. Tras fix el journal requiere
> este motor. Las instrucciones generales anteriores se mantienen salvo esa
> excepción explícita. No amplía soporte productivo ni certifica duplicados.

# Cuentas OK de un backup incompleto

El modo estricto predeterminado conserva el comportamiento anterior: conjuntos
2.5.x parciales bloquean inspect/plan. --recover-ok-accounts permite un snapshot
detenido, con manifest/catálogo coherentes, para recuperar solo cuentas OK.

| Situación | Decisión |
|---|---|
| OK, marcador, bundle y SHA-256 válidos | Elegible dentro del selector |
| failed / pending | Excluir: backup-failed / backup-pending |
| Estado ausente y conteos coherentes | Excluir: missing-state |
| invalid en un inventario aceptado | Excluir: backup-invalid |
| Cuenta OK fuera del selector | Excluir: not-selected |
| Declarada OK sin marcador/artefacto o hash correcto | Bloquear |
| Estado malformado, globales incoherentes, catálogo inseguro | Bloquear |
| Backup running | Bloquear |
| Ninguna cuenta OK seleccionada | No emitir plan; consultar inspect |

No se importan fragmentos de buzones incompletos. Una excluida requiere backup
válido y operación nueva; resume no la considera pendiente del plan actual.
No se relaja validación de nombres/inventario ni se oculta corrupción de cuentas OK.

## Uso con una operación nueva
Usar el motor completo 1.8.0-rc2 en su instalación independiente.
Ejemplos ficticios, root en laboratorio:

```bash
umask 077
CLI=/opt/backup_tools/componentes/restore-mensajes/v1.8.0-rc2/zimbra_mailbox_restore.py
OP=/opt/backup_tools/operaciones/restore/R002/operation.json
install -d -m 0700 /opt/backup_tools/operaciones/restore
python3 "$CLI" init --operation "$OP" \
  --backup-dir /opt/backup_tools/datos/buzones/.runs/BK-EJEMPLO-001 \
  --source-backup-id BK-EJEMPLO-001
python3 "$CLI" inspect --operation "$OP" --recover-ok-accounts
python3 "$CLI" plan --operation "$OP" --recover-ok-accounts \
  --domain example.test --messages last-n-days --days 30 \
  --components none --environment lab --max-changes 10 \
  --accept-unsigned-backup-lab --experimental-migration-lab
```

max-changes limita acciones incluidas. Selectores exclusivos: cuenta, dominio,
archivo de cuentas o mapa origen/destino. Se incluyen solo las OK del selector.
messages full requiere backup full; last-n-days conserva el corte del origen.
No combinar --recover-ok-accounts con --mapped-only: el primero exige todos los
artefactos declarados OK del inventario; el segundo admite copia física parcial
de un conjunto completo. Nunca editar manifest, inventario, catálogo o estados.

Después usar la secuencia de GUIA-DE-USO.md:

```bash
python3 "$CLI" precheck --operation "$OP" \
  --checkpoint-id CKPT-REAL-001 --approver operador-autorizado --window-id WIN-REAL-001
python3 "$CLI" restore --operation "$OP"
python3 "$CLI" verify --operation "$OP"
python3 "$CLI" reconcile --operation "$OP"
python3 "$CLI" status --operation "$OP"
```

precheck/restore/resume conservan la política del plan sin repetir el flag. El
plan fija selección, exclusiones y huella de estados, markers y RUN_STATE. Si el
backup cambia se bloquea; preservar snapshot y generar operación nueva autorizada.
No reutilizar planes/descriptores de otra versión. El ID de checkpoint no lo crea
ni demuestra que sea recuperable. GO real sigue obligatorio.

## Declaración de lo no restaurado
inspect guarda account_eligibility, cobertura ok-accounts-only y
whole_set_verified=false; el resultado es valid-recoverable-accounts, sin afirmar
que el conjunto está completo. plan.json contiene excluded_accounts con account_id,
source_account, backup_state, reason y restore_status=excluded. Incluye además
source_capture_status, source_pending_accounts y source_requested_accounts_summary.

status y reconcile conservan las exclusiones; restore imprime su cantidad. Las
incluidas que fallen/queden pendientes constan aparte en unidades/journal.
complete en status se refiere a las acciones seleccionadas recuperables, como
indica completion_scope; no significa recuperar todo el backup.

La declaración por cuenta cubre el inventario original. Solicitudes que nunca
entraron al inventario quedan resumidas en source_requested_accounts_summary;
consultar además informes/cuentas_no_encontradas.tsv del backup protegido original.
No se inventan identidades ni se usan direcciones inválidas como destinos.

## Límites y recuperación
Solo formatos 2.5.x admitidos, misma matriz de laboratorio de 1.7.0. partial o
interrupted requiere manifest/catalog coherentes y cuentas contables; una
interrupción sin metadatos verificables sigue bloqueada. Las cuentas OK corruptas
bloquean incluso si otra podría recuperarse. Los fragmentos no OK pueden faltar:
se declaran excluidos y no se usan/verifican como recuperables. Globales siempre
verificados. Capacidad solo para incluidas, margen mínimo 30%.

running/failed en el journal de restauración pertenece al destino y bloquea
reimportar automáticamente: conciliar y recuperar checkpoint. No confundir ese
estado con failed/pending del backup origen, que se puede excluir del plan.
Sin cambios de producción ni restauración ejecutada contra un Zimbra real.
