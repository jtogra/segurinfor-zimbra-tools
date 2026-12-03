# Diseño de planificación — restore-mensajes 1.7.5-rc1

Los rechazos tardíos motivaron la validación temprana. El objetivo es detectar incompatibilidades de configuración antes de leer los artefactos, preservando la validación estricta y los controles de importación de 1.7.4.

1. La CLI valida rutas, argumentos, matriz y política de laboratorio. Lee el manifest, `RUN_CONFIG.tsv` y el inventario con los límites existentes. Valida selector, alcance temporal y el límite cuando se puede determinar desde el inventario. Consulta el perfil Zimbra destino en modo de lectura y comprueba la fila admisible y la política de autenticidad.
2. Solo después verifica checksums, estados y paquetes con las mismas reglas de 1.7.4, incluida la recuperación parcial. Los metadatos iniciales son provisionales y permanecen en memoria. La comprobación final vuelve a consultar el destino y la matriz y bloquea si cambian durante la inspección.
3. El motor mide la capacidad por filesystem y publica un plan inmutable con SHA-256 o el diagnóstico de capacidad que corresponda. Los errores tempranos devuelven 2 sin crear un plan nuevo. La evidencia de las fases posteriores sigue ligada al mismo plan y journal.

La planificación no importa mensajes ni modifica el respaldo. El motor conserva el bloqueo de producción, las excepciones explícitas de laboratorio y sus permisos de evidencia. Las importaciones exigen precheck, checkpoint y confirmación por hash. El rollback de un cambio de motor consiste en conservar y usar la instalación previa con sus operaciones originales. El rollback de mensajes depende del checkpoint externo y de la conciliación del correo posterior.

La matriz predeterminada se conserva. Como opción explícita para reproducir la planificación del bundle 1.1.0-rc2, se incluye una copia de su matriz, cuyos perfiles siguen siendo experimentales. No se agregaron filas y los formatos de plan, precheck y journal se conservan. La ruta y el procedimiento están en la [guía de uso](GUIA-DE-USO.md).
