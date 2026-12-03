# Restore2.0.9 — resume por journal y remitentes pendientes

2026-10-29, Ecuador. Autorización: optimizar resume y continuar pruebas; sin
restaurar remitentes adicionales ni delegaciones automáticamente. Identidad con
From fuera de dirección principal/alias requiere revisión aunque sea del dominio.

Entradas: respaldo íntegro, plan/job privados originales, journal fsync con UUID y
etapas, estado de destino. Salidas: resume rápido sin repetir etapas hechas,
identidades no autorizadas en reporte pendiente y cuenta contenida, no éxito falso.

Flujo resume: verificar backup/job/plan/host/COS como antes → confiar en journal
privado para omitir cuentas complete (sin consultas/escrituras) y encolar ready
para finalización (sin consultar componentes) → para parciales comprobar UUID/COS/
estado y ejecutar solo etapas pendientes → listas → comprobar UUID/COS/estado y
hash vigente antes de habilitar cada cuenta ready → finalizar/reportar. Cuenta
ajena ya skipped permanece sin adoptar ni consultar. No recrear objetos ajenos.

Una ready requiere todas las etapas solicitadas hechas y UUID válido; complete
además exige final en done. Incoherencias no habilitan el atajo. Antes de escribir
o activar se comprueba propiedad. Completes no se modifican ni se validan online
por resume; verify siempre hace lectura exhaustiva y detecta cambios externos.
La optimización confía en evidencias de la corrida y no equivale a verificar de
nuevo el servidor. Evitar cambios concurrentes; ejecutar verify al cerrar la ola.

Identidades: diferir solo direcciones válidas fuera del conjunto permitido, guardar
índice/campo/motivo sin direcciones/nombres y seguir otras identidades válidas.
No marcar etapa identities hecha mientras falten esas decisiones. Account queda
identity_pending (o credential_pending si también falta hash), restringida como
en2.0.6; otras cuentas continúan. No consume stop-after-errors, pero retorno2 y
reporte identidades-pendientes.csv. Datos inválidos, conflictos de destino y fallos
operativos mantienen error/umbral. No crear alias ni importar derechos sendAs.

Compatibilidad de resume2.0.2..2.0.9 preserva version original, SHA, UUID y mapas;
ningún operador debe editar plan/journal para activar el atajo. Campo fast_resume
es decisión del subcomando, no nuevo parámetro de trabajo. Restore nuevo no usa
atajo y verify jamás omite etapas. No se valida superficialmente y se llama éxito
a una identidad omitida: queda pendiente hasta un procedimiento separado aprobado.

Pruebas: conteos de consultas complete/ready/parcial, skip sin adoptar, guardas
UUID/estado/hash antes de activar y verify que detecta deriva omitida en resume;
From ajeno diferido, identidad válida procesada, contención sin activación, retorno2,
reportes sin PII, credencial e identidad pendientes simultáneas, resume2.0.6 sin
duplicación. LF/sinBOM, guías completas e historial; fuente/paquetes previos intactos.
Rollback conserva journal/objetos; versiones previas pueden volver a verificar más
lentamente. Sin ejecución de servidor; pruebas solo locales/ficticias.
