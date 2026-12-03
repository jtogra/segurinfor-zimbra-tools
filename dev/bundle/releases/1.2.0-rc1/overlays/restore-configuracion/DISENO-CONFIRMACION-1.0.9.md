> Referencia del motor original para desarrollo y diagnóstico. Conserva notas
> de instalación independiente y ejemplos históricos. Para deploy de rc4 usar
> GUIA-DE-USO.md y examples/fases, con CLI=$RELEASE/bin/szt-restore-configuracion. La política
> de permisos e instalación vigente del bundle prevalece sobre esas notas.

# Confirmación con tres intentos — 1.0.9

Fecha: 2026-10-28. Problema: una entrada incorrecta cancela restore después de
una comprobación larga. Objetivo: hasta tres intentos dentro de la misma corrida,
sin repetir preflight/inventario entre entradas y sin aplicar cambios hasta aceptar.
Entradas: hash del plan validado y respuesta de terminal no confiable. Salidas:
eventos de intento y aceptación/rechazo, diagnósticos breves y confirmación booleana
implícita al retornar. No registrar texto introducido ni hash en esos eventos.
Flujo: comprobaciones existentes → journal → preguntar (máximo 3) → ejecutar solo
si coincide RESTAURAR + espacio normal + hash minúsculo aprobado. Mantener strip
exterior; no normalizar ni aceptar texto interno distinto. EOF cancela de inmediato;
Ctrl+C conserva salida 130 del flujo principal. No hay timeout de input ni modo
sin confirmación. Una coincidencia basta; no exige tres aprobaciones correctas.
Al tercer fallo se detiene sin mutaciones Zimbra; puede existir journal vacío y logs.
El reinicio del proceso sí vuelve a comprobar inventario; no añade --resume.
Sin nuevos temporales, secretos, dependencias ni cambios de privilegios. Se mantienen
límites, logs 0600/0700 y LF/sin BOM. Conserva diseño previo en DISENO-EVENTOS.md.
Aceptación: primera/segunda/tercera válida, tres fallos, EOF, interrupción y no
mutación antes de aceptación; garantizar una sola comprobación de inventario al
reintentar. Pruebas locales con mocks; Ubuntu/Zimbra/tmux reales pendientes.
Rollback: invocar 1.0.8 conservada; no revierte objetos ya restaurados. Esta mejora
no reduce la primera comprobación de cuentas ni bloquea cambios concurrentes del
destino durante la espera: mantener ventana coordinada y no ejecutar otros cambios.
