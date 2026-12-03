# Recuperación explícita de restore 1.7.4-rc1

## Objetivo y autorización
Continuar pendientes y autorizar un reintento de mensajes inciertos con skip.
Autorizado: desarrollo local, pruebas simuladas y paquete independiente. No ejecutar
contra servidor, cambiar producción ni reemplazar el bundle rc6 automáticamente.

## Contrato
Entradas: plan y precheck íntegros 1.7.2-rc1 o 1.7.4-rc1, journal encadenado,
artefactos originales, matriz y rutas privadas del plan. Ubuntu/Zimbra exactos se
revalidan con el motor y matriz existentes. Prueba operativa 8.8/10.1 pendiente.
Salidas: evento pending autorizado, copia privada del journal anterior, estado y
reporte de diferidas. Plan/precheck permanecen byte a byte iguales.

Fases: descubrir/validar integridad y selección; bloquear operación/journal/cuentas;
validar artefacto estricto; dry-run por defecto; confirmar unidad y ausencia de
importación activa en el servidor; copiar journal; anexar evento; verificar cadena.
El reconocimiento del operador no es detección automática de actividad REST remota.

Resume --defer-uncertain no reintenta running/failed; continúa únicamente pendientes.
Resume --account limita por destino dentro del plan original, sin crear otro plan.
Fix solo habilita una unidad messages running/failed seleccionada con resolve=skip.
No autoriza automáticamente otras unidades inciertas ni convierte fallo de
verificación en reimportación. El historial no se edita ni se elimina.

## Seguridad, persistencia y rollback
Root o usuario operativo según motor; umask 077, journal 0600 y padres 0700.
No secretos en argumentos. Motivo/operador son identificadores sin PII.
Locks compatibles con ejecución clásica; no coexistir con una ejecución activa ni
usar dos planes solapados. La copia privada permanece junto al journal: conservar
según retención de la operación, cifrado y traslado protegido del sitio.
No borrar backups, mensajes o eventos. No reset/replace. No rollback global del
servidor que recibe correo nuevo. Antes de reimportar preservar el buzón actual
con mecanismo recuperable del sitio. Skip no prueba ausencia universal de duplicados.
Rollback de software: volver al launcher anterior solo antes de anexar pending;
tras fix usar nueva versión para leer el journal extendido. No restaurar la copia
del journal después de nuevas importaciones. Un fix equivocado requiere revisión
y evento compensatorio en desarrollo, no edición manual.

## Aceptación
Rechazar hash incorrecto, journal corrupto/truncado, unidad ajena, completada,
symlinks, versión no admitida, selección ambigua y cambio de TGZ. Dry-run no cambia
journal/plan/precheck. Reaplicar fix no duplica eventos. Resume omite terminadas,
difiere inciertas y devuelve incompleto; account no toca otras cuentas. Incluir
pruebas de fallo, locks, interrupción y conservación de bytes. No declarar listo
para producción ni ampliar restricciones lab/checkpoint del motor.
