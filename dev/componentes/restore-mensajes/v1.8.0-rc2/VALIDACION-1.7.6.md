# Validación de restore-mensajes 1.7.6-rc1

## Alcance y resultados

Componente independiente derivado de 1.7.5-rc1. Se valida con datos ficticios y consultas Zimbra simuladas. La ejecución admitida sigue limitada a laboratorio Ubuntu con Python 3.10 o superior y una combinación de matriz admisible.

En Windows con Python 3.14 se registraron 80 pruebas aprobadas y 25 omitidas por las condiciones de plataforma y dependencias de la suite. Se verificaron 44 scripts y ejemplos con `bash -n` y 18 enlaces locales.

- Regresión de escalabilidad del medidor con 2 000 001 cabeceras simuladas y bytes lógicos por encima de 4 TiB. La salida es un solo resumen de cuenta. Se prueban también paquetes reales pequeños anidados, vacíos y el caso GPG simulado.
- Lectura verificada de un plan sintético intacto con lista heredada, mayor de 8 MiB canónicos y 16 MiB indentados. La prueba fabrica deliberadamente un archivo que el constructor anterior hubiera rechazado.
- Equivalencia de resúmenes y listas heredadas para bloques de 4096 y 8192 bytes, picos temporales, inodos y subconjuntos pendientes. La CLI de prueba genera un plan compacto y bloquea el precheck cuando se simula un tamaño de bloque nuevo sin medición.
- Revisión de las rutas, versiones, comandos y enlaces incluidos en README, guía de uso, diseño, capacidad, compatibilidad, recuperación, progreso e historial. El ZIP se verifica contra la fuente y el candidato por inventario, bytes, SHA-256 y UTF-8 sin BOM con LF.

## Límites y comprobaciones pendientes

- ShellCheck no está disponible en la estación de construcción. Los ejemplos Bash se validan con `bash -n` y las entradas Python mediante compilación y suite del componente.
- No se ejecutó una importación en Ubuntu/Zimbra ni se midió tiempo o memoria con el respaldo representativo del laboratorio. Realizar un ensayo de laboratorio con el volumen esperado y medir el plan, el uso de memoria, el precheck y la reanudación.
- La capacidad sigue siendo una estimación por filesystem y depende de las cuotas, el espacio físico y la concurrencia. Para un motor anterior, conservar las operaciones que esa versión pueda leer. La recuperación de mensajes depende del checkpoint externo.
