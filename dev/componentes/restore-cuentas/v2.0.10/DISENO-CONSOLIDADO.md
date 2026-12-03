# Diseño 2.0.9 — cierre con novedades y consolidado de cuentas

Objetivo: una migración recorrida puede terminar con incidencias particulares.
No confundirla con una ejecución detenida ni afirmar credenciales no recuperadas.
Autorización explícita del operador: incluir ID y email en pantalla/log privado y
reporte. No incluir hashes, claves, nombres personales ni contenido de mensajes.

Entradas: inventario de emails del respaldo validado, journal privado y resultado
del recorrido. Salidas: consolidado-cuentas.csv y .md, tabla final en consola,
resultado_operativo en manifiesto/resumen y eventos asociados al email de cuenta.
Los archivos conservan modos privados; contienen datos personales autorizados y no
se incorporan a Git. Fixtures ficticios exclusivamente.

Fases: validación/preflight → ejecución existente con controles/contención → cierre
del recorrido → clasificación completa/completa_con_novedades/incompleta → tabla.
Cada fila describe creación (propia por UUID o ajena omitida), último estado
registrado (no presume lectura actual), hash aplicado/verificado según journal o
no solicitado/ausente/pendiente, y notas de código fijo sin errores crudos.
No adoptar cuentas existentes ni activarlas por cambiar la etiqueta global.

Runner conserva umbral de errores: alcanzarlo detiene y deja recorrido incompleto.
Sin errores sistémicos, recorrer cuentas/listas/finalización permite cierre con
novedades por credencial o identidad pendiente y por fallos particulares tolerados.
Exit0 sin novedades; exit2 con novedades O detención operativa: distinguir con campo
resultado_operativo. Exit1 validación/sistémico,130 interrupción. Verify mantiene
criterio exhaustivo separado; nunca llama completa una verificación con deriva.

Compatibilidad2.0.2..9, sin cambiar job/plan/SHA originales. Report histórico no
inventa un cierre no registrado: indica sin_clasificar hasta ejecutar resume.
No modificar fuente ni proceso en curso; nueva carpeta de versión. Rollback conserva
journal y objetos; release anterior puede seguir verificando pero omite nueva tabla.
Pruebas: cierres y detenciones, filas/hash/creación/estado/notas, emails autorizados,
reportes privados y escape CSV/Markdown; regresiones y transporte ficticio.
