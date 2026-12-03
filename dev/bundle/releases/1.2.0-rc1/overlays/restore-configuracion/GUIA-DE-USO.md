> Integración 1.2.0-rc1: los motores y sus defaults permanecen intactos. Las rutas releases de ejemplos históricos se sustituyen por versiones/1.2.0-rc1 al preparar una operación nueva. Usar la guía del bundle para instalación y scripts en español. No trasladar operaciones previas. Laboratorio; producción pendiente.

# Restauración de configuración 1.0.13 — NO PROBADA

Esta entrada del bundle está **NO PROBADA** para restauración operativa. Python
3.10/3.12, root en destino, órdenes Zimbra mediante usuario zimbra. No certificar
producción por pasar ayuda, compilación o tests de guardas. Sin cambios a Zimbra
al instalar el ZIP. El motor original y su guía completa se conservan bajo
`docs/origen/GUIA-DE-USO.md` para trazabilidad; el flujo de deploy es el de esta guía.

## Problema, entradas y salidas
Recuperar configuración lógica desde un árbol BackupCuentasZimbra V3 previamente
verificado/extraído de forma segura. Entradas: raíz del backup, destino/build exactos,
mapa de mailhost si aplica, plan revisado y checkpoint/aprobador/ventana reales.
Salidas: JSON de inspección/plan, logs privados y journal de acciones. No importa
mensajes, claves externas ni credenciales de fuentes de datos por esta entrada.

Alcance configuration del motor incluye global-config permitido, COS, dominios,
recursos de calendario, listas y miembros. No hay filtro por dominio/cuenta: se
recorre el conjunto del respaldo. Se pueden modificar atributos globales permitidos;
esto afecta más que una cuenta piloto. Revisar todos los create/modify/manual/skip.
No transformar este comando en un “preparar solo COS/dominio” supuesto.

El launcher bloquea scope accounts, abreviaciones de opciones y comandos de
menú/diagnóstico. Cuentas se maneja con szt-restore-cuentas2.0.9. No encadenar
configuración y cuentas automáticamente; listas/recursos pueden solaparse y requieren
revisión del destino y de sus políticas de colisión antes de continuar.

## Descubrimiento y preparación
Registrar hostname -f, Ubuntu/kernel, zmcontrol -v como zimbra, topología/rol,
servicios, puertos, hora, firewall, Fail2ban, espacio/inodos y almacenamiento real.
Validar compatibilidad Ubuntu/Zimbra exacta. Conjunto V3 con MANIFEST.json,
SHA256SUMS, inventario/attrs/estados coherentes y propiedad root privada después
extraer según la política del productor3.1.2. No usar el TAR/GPG como --backup-dir.
No extraer hacia /opt/zimbra, no seguir enlaces ni editar metadata/checksums.

Preparar config/restore-configuracion/1.2.0-rc1/variables.sh, reportes/trabajo/logs
root privados. El ejemplo usa MAX_CHANGES=10; ampliar solo tras revisar el plan.
Un checkpoint es una recuperación externa probada, no una cadena inventada.

## Entradas públicas y fases
```bash
RELEASE=/opt/backup_tools/versiones/1.2.0-rc1
CLI="$RELEASE/bin/szt-restore-configuracion"
python3 "$CLI" --version
python3 "$CLI" --operator-help
python3 "$CLI" inspect --backup-dir "$BACKUP_DIR" --log-dir "$LOG_DIR"
python3 "$CLI" plan --backup-dir "$BACKUP_DIR" --scope configuration \
  --plan-dir "$REPORT_DIR" --log-dir "$LOG_DIR"
```

inspect valida archivos sin consultar destino; plan consulta destino como root.
En multinodo, plan admite --mailhost-map con origen<TAB>destino por línea sin
encabezado. No copiar UUID de COS del origen; verificar nombres y mapeos reales.
La versión objetivo del motor es Zimbra FOSS10.x; no inferir equivalencia8.8/10.1.
La ayuda SUBCOMANDO --help detalla parámetros; los avisos NO PROBADA son deliberados.

## Revisión y ejecución controlada
Registrar archivo de plan exacto y su SHA-256 según el motor, no el nombre del
archivo ni el checksum del backup. Revisar destino, scope, acciones, manuales,
colisiones y límites. No aprobar un plan con contexto distinto ni recrearlo después.
Después de crear checkpoint, aprobar ventana/responsable y habilitar la ejecución
solo en el ejemplo operativo revisado:

```bash
python3 "$CLI" restore --backup-dir "$BACKUP_DIR" --scope configuration \
  --approved-plan "$PLAN_FILE" --approved-plan-sha256 "$PLAN_HASH" \
  --checkpoint-id "$CHECKPOINT_ID" --approver "$APPROVER" --window-id "$WINDOW_ID" \
  --work-root "$WORK_ROOT" --journal "$WORK_ROOT/configuracion.jsonl" \
  --log-dir "$LOG_DIR" --max-changes "$MAX_CHANGES" --stop-after-errors 1
```

El motor exige confirmación interactiva ligada al hash. El ejemplo 30-restore.sh
exige además CONFIRM_EXECUTION=SI y rechaza placeholders. Esto no autoriza ejecución
productiva ni verifica por sí mismo que el checkpoint sea recuperable.
Sin overwrite/replace de cuentas ni elevación administrativa automática. Los
atributos omitidos quedan manuales y no se deben forzar desde el wrapper.

## Verificación, errores y recuperación
Esta entrada no añade un subcomando verify/resume que el motor no tiene. Conservar
plan/journal y aplicar el procedimiento exacto de la versión original antes de una
continuación; no repetir ciegamente tras interrupción ni usar el resume2.x de cuentas.
Verificación manual de globales/COS/dominios/listas/miembros/recursos y del correo:
servicios, cola, autenticación, web y envío/recepción según rol. Registrar manuales,
fallidos, omitidos y divergencias; exit0 no demuestra toda la configuración recuperada.

Errores de dependencia, propiedad, hash, destino o límites detienen la operación;
conservar diagnósticos privados, no publicarlos ni activar trazas de secretos.
Logs/journal contienen evidencia sensible:0700/0600, retención/cifrado aprobados,
fuera de Git. No se limpia evidencia automáticamente.

Rollback de código: conservar versiones previas y seleccionar motor correcto para
cada plan. No revierte datos. Rollback de contenido/configuración desde checkpoint
externo, con responsable y ventana, validando el servicio después. No borrar datos
reales, planes o journals para conseguir un “restore limpio”.
