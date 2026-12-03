> Referencia del motor original para desarrollo y diagnóstico. Conserva notas
> de instalación independiente y ejemplos históricos. Para deploy de rc4 usar
> GUIA-DE-USO.md y examples/fases, con CLI=$RELEASE/bin/szt-restore-configuracion. La política
> de permisos e instalación vigente del bundle prevalece sobre esas notas.

# Diagnóstico de creación y modo batch — 1.0.11 (2026-10-28)

Problema: creación por stdin devolvió 0 pero la cuenta no existía; sac falló después.
No se conservó respuesta, por lo que no está probada la causa exacta. Dominios/COS
requeridos de la primera cuenta sí existen; no aplicar configuración global como
solución. Objetivo: evitar falso éxito, localizar etapa y diagnosticar sin secretos.
Entradas: respuestas no confiables de zmprov, comandos permitidos y secretos por PIPE.
Salidas: etapa y código Zimbra catalogado en eventos/consola/journal, nunca salida
cruda, cuenta, contraseña ni hash. Fases: validar → batch -f /dev/stdin + exit →
interpretar error interno/retorno → ga estado/ID → exigir locked → COS → atributos →
hash/subcomponentes → estado final. Un error impide pasos posteriores; no borra datos.
No reintentar creación automáticamente ni asumir que retorno 0 prueba éxito.
Si la lectura posterior falla, conservar cuenta/journal para conciliación.
Errores de consulta dejan de interpretarse todos como ausencia: solo códigos
NO_SUCH_* esperados permiten planificar creación; otros fallan cerrados.
Modo batch evita JLine/historial de órdenes sensibles; stdin de lecturas permanece
DEVNULL. Sin archivos temporales nuevos, sin secretos en argv. exit al final fuerza
salida de modo de comandos; se comprueban también stdout/stderr por errores/usage.
Los códigos no catalogados se registran como ZIMBRA_ERROR_NO_CATALOGADO; no almacenar
mensajes arbitrarios del servidor. Compatibilidad objetivo 10.x/Python 3.8 heredada;
Linux /dev/stdin requiere validación en servidor. Mantener tres confirmaciones,
checkpoints y gates; sin mode --yes, sin configuración global, sin --resume nuevo.
Rollback: usar 1.0.10 conservada para el programa; datos mediante checkpoint aprobado.
No reparar ni eliminar cuenta parcial automáticamente. Sin restauración operativa
local. Todos los textos LF/sin BOM; guía completa duplicada y diseño previo conservado.

Fuentes primarias consultadas el 2026-10-28:
https://raw.githubusercontent.com/Zimbra/zm-mailbox/develop/store/src/java/com/zimbra/cs/account/ProvUtil.java
Métodos interactive/main/EXIT: opción -f evita edición interactiva; ERROR se imprime
por fallo de comando y EXIT consulta errorOccursDuringInteraction. Fuente develop,
no prueba de equivalencia de la build instalada. No se copió código externo.
