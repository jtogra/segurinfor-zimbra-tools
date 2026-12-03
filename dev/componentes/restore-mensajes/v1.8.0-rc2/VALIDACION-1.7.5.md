# Validación de restore-mensajes 1.7.5-rc1

## Alcance

Candidato independiente basado en `1.7.4-rc1`. La prueba usa respaldos ficticios y consultas Zimbra simuladas. El entorno admitido sigue siendo laboratorio en Ubuntu con Python 3.10 o superior y una fila de matriz admisible.

## Evidencia local

- Suite del componente en Windows con Python 3.14. Se ejecutaron 101 pruebas, con 76 aprobadas y 25 omitidas por los controles de plataforma y dependencias de la suite.
- Las regresiones de planificación comprueban el rechazo por matriz, alcance, selección, límite o aceptación de autenticidad antes de verificar checksums. Comprueban también la validación estricta cuando la configuración es válida, el bloqueo ante un cambio de destino y la lectura de un plan íntegro con versión 1.7.4.
- Revisión de README, guía, diseño, recuperación, capacidad, compatibilidad, progreso, historial acumulado, ejemplos y rutas de la CLI. Compilación Python, sintaxis Bash y enlaces locales verificados. ShellCheck no está disponible en esta estación.
- La construcción confronta inventario, bytes y SHA-256 de cada archivo fuente, candidato y ZIP. Los archivos de texto deben ser UTF-8 sin BOM y LF. Se exige concordancia del catálogo interno y del hash externo.

## Pendientes operativos

- Probar instalación independiente y flujo completo en Ubuntu/Zimbra de laboratorio con el build y la topología reales. Probar el perfil P45 a 10.1.21 con la matriz alternativa y un respaldo representativo.
- Medir el tiempo ahorrado en un rechazo temprano y el tiempo total de un plan válido con el mismo conjunto. La mejora de orden no elimina los cálculos de checksums ni el escaneo de capacidad de un plan válido.
- Conservar la versión anterior y su operación para rollback del motor. Para revertir importaciones se requiere el checkpoint externo y la conciliación de correo posterior.
