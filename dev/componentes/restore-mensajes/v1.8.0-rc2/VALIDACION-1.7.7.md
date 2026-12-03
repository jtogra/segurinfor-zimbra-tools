# Validación de restore-mensajes 1.7.7-rc1

## Evidencia funcional local

- Regresión con un respaldo ficticio y fases de planificación y lectura del plan. La revisión de metadatos no calcula SHA-256 de los TGZ. Al sustituir un paquete y su sidecar, el lector de preparación lo rechaza frente al hash guardado en el plan.
- Interoperabilidad de solo lectura. Se verificó el ZIP publicado de `1.7.6-rc1`, se ejecutaron sus `plan` y `precheck` con un respaldo ficticio y destino simulado, y `1.7.7-rc1` validó los mismos archivos, sus hashes y el estado pendiente. En la prueba los archivos permanecieron intactos y no se llamó a Zimbra.
- La suite incluye checksums, recuperación parcial, estimación de capacidad, journal y estados de reanudación. La prueba de lectura entre versiones es adicional a la suite.

En Windows con Python 3.14 pasaron 81 pruebas y se omitieron 25 por los controles de plataforma y dependencias de la suite. Se validaron 44 scripts y ejemplos con `bash -n` y se comprobaron 19 enlaces locales.

## Revisión del candidato

Se revisaron README, guía, diseño, capacidad, recuperación, compatibilidad, historial y ejemplos. La compilación comprueba que fuente, candidato y ZIP contienen los mismos archivos y bytes UTF-8 sin BOM con LF. Se verifican el catálogo SHA-256 interno y la huella externa. ShellCheck no está disponible en la estación de construcción.

## Prueba pendiente

Ejecutar el flujo con un respaldo representativo de laboratorio en Ubuntu/Zimbra, tanto plano como cifrado. Medir el tiempo desde la confirmación hasta la primera unidad, probar falta de acceso a la clave, un artefacto cambiado, y reanudación con unidades completas. La revisión local no mide rendimiento de un servidor real ni acredita operación en producción. Conservar el release anterior y sus archivos de operación para rollback del motor.
