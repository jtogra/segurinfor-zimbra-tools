# Restore-cuentas2.0.6 — credencial no capturada

2026-10-29, Ecuador. El archivo attrs verificado de una cuenta no contiene
userPassword. No es un algoritmo desconocido ni se puede reconstruir la credencial.
Puede ser cuenta técnica/autenticación externa, pero no se infiere ese rol.

Entrada: archivo sensible V3 existente/privado/con checksum y un objeto attrs
válido, con userPassword ausente o vacío; opciones/journal originales del trabajo.
Salida: HASH_ORIGEN_AUSENTE, cuenta credential_pending y bloqueada, demás etapas
y cuentas continúan; reporte credenciales-pendientes.csv y retorno global2.
Nunca marcar hash o cuenta complete ni habilitar con la contraseña temporal.

Fases: integridad → plan distingue deferred frente a algoritmo inválido → propiedad
por UUID → crear locked si procede → básicos → ausencia de hash registrada sin
aplicación → componentes restantes → listas → verificar estado de contencion del pendiente y
habilitar solo otras cuentas autorizadas con hash/etapas verificadas. Una ausencia
esperada no consume stop-after-errors; fallos reales mantienen ese límite.

No relajar permisos, aceptar base64 opaco ni tolerar archivos faltantes/corruptos,
valores duplicados, hashes mal formados o fallos Zimbra. Esos siguen siendo errores.
Si journal afirma hash completo pero origen carece de él, detener como incoherencia.
Si se detecta que una pendiente fue activada externamente, fallar sin sobrescribirla.

verify no muta Zimbra/journal y devuelve2 mientras existan credenciales pendientes;
report refleja el estado histórico con motivo/acción fija sin usuarios ni secretos.
Resume reutiliza UUID/mapas/etapas originales de2.0.2..2.0.6 y no regenera planes.
No se implementa aún optimización de resume solicitada para después de las pruebas.

Resolución: revisión autorizada del tipo de cuenta y del mecanismo de autenticación,
o recuperación/captura de credenciales por proceso separado. No editar backup,
SHA o journal para simular éxito. Un password nuevo establecido externamente no
equivale a recuperar el hash de origen; el pendiente original debe seguir visible.
Sin reset automático, nueva contraseña conocida ni activación con secreto temporal.

Pruebas: ausencia/vacío, diferencias con malformed/LDIF/duplicados/fichero ausente,
límite1 sigue procesando otras cuentas, pendientes locked y otras activas solo tras
listas, no aplicar hash inexistente ni marcarlo hecho, reportes/verify/resume
compatibles con un fallo2.0.5, sin duplicación ni exposición. Fuentes/paquetes previos
conservados. Rollback de programa no borra objetos ni evidencia y no cambia datos.
Pruebas solo ficticias/locales; Zimbra real pendiente. LF/sinBOM y guías completas.

Contencion: active/locked/lockout quedan locked; closed/pending/maintenance conservan
su restriccion al finalizar. Resume valida el estado de contencion registrado antes
de modificar componentes; activaciones/cambios externos no se sobrescriben.
