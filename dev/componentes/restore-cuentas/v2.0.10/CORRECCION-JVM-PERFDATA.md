# Corrección del aviso JVM en atributos de origen

## Problema, alcance y flujo

Un archivo account.attrs exportado contiene en su primera línea un aviso de Java
perf,memops. El lector 2.0.9 rechaza esa línea antes de leer el encabezado de cuenta.
El objetivo es permitir la lectura y reanudación con los bytes originales.
La implementación y las pruebas son locales. La versión exacta del servidor destino
y su build de Zimbra quedan pendientes de verificación operativa.

La entrada es el respaldo V3 con integridad validada y el journal privado original.
La salida mantiene los contratos de cuentas, informes, estados y códigos de salida.
Primero se valida el respaldo, se omite el aviso conocido en memoria y se leen los
atributos con el lector existente. Resume valida la corrida y continúa sus etapas.
No hay dependencias nuevas ni almacenamiento temporal adicional.

## Regla y controles

Solo la primera línea puede coincidir completamente con el aviso siguiente.
El tiempo admite segundos enteros o decimales y el PID debe ser entero positivo.

```text
[0.001s][warning][perf,memops] Cannot use file /tmp/hsperfdata_zimbra/12345 because it is locked by another process (errno = 11)
```

El lector conserva el rechazo de otros diagnósticos, texto añadido, errno diferente
y avisos repetidos o situados después del encabezado. El mismo texto dentro de una
firma multilínea sigue siendo contenido. Los archivos originales y sus checksums
permanecen verificables. La excepción no elimina la exigencia de atributos válidos.

La versión 2.0.10 admite journals 2.0.2 a 2.0.9 y los propios. Los archivos de trabajo
mantienen los controles de propietario, permisos, host/build, selección y UUID.
El código requiere Python 3.10 o superior y se ejecuta como root para la restauración.
La corrección es de formato y aplica a exportaciones V3 de las ramas contempladas
por el motor. Zimbra 8.8.x y 10.1.x reales permanecen sin verificar en esta entrega.

## Instalación separada y reanudación

Conservar los archivos de la corrida y el respaldo en sus ubicaciones originales.
Transferir el paquete y su checksum al servidor por el canal administrativo habitual.
Desde el directorio que contiene ambos, ejecutar como root.

```bash
sha256sum --check --strict restore-cuentas-2.0.10.tar.gz.sha256
```

Continuar solo si indica OK. El directorio de destino debe estar libre.

```bash
install -d -o root -g root -m 0750 /opt/backup_tools/soporte
test ! -e /opt/backup_tools/soporte/restore-cuentas-2.0.10 &&
tar --no-same-owner --no-same-permissions -xzf restore-cuentas-2.0.10.tar.gz \
  -C /opt/backup_tools/soporte
```

El paquete declara directorios 0750 y archivos 0640. Revisar la extracción y ejecutar
el CLI mediante Python. Este componente separado conserva el release rc5 instalado.

```bash
CLI=/opt/backup_tools/soporte/restore-cuentas-2.0.10/restaurar_cuentas.py
python3 "$CLI" --version
```

Antes de resume, comprobar localmente el archivo afectado con attrs_for_single_object
de esta versión. La lectura debe terminar y conservar SHA-256 del archivo.
Usar el run-id original, sin otra restauración concurrente.

```bash
RUN_ID='sustituir_por_id_original_de_24_hexadecimales'
python3 "$CLI" resume --run-id "$RUN_ID" \
  --work-root /opt/backup_tools/trabajo/restore/cuentas
python3 "$CLI" verify --run-id "$RUN_ID" \
  --work-root /opt/backup_tools/trabajo/restore/cuentas
```

Resume modifica Zimbra según la autorización y configuración de la corrida original.
Verify escribe evidencia y consulta el destino. Revisar retorno y resumen de cada
operación. Credenciales ausentes conservan el retorno 2 y requieren resolución por
un proceso separado. La aceptación operativa requiere procesar los pendientes,
verificar las cuentas recuperadas y revisar conflictos, autenticación y correo.

## Recuperación y límites

Si falla una validación, conservar su salida y detener la reanudación para revisarla.
Para retirar el motor nuevo, volver a seleccionar el CLI previo una vez finalizada
la ejecución. No revierte cambios ya aplicados a Zimbra. El motor previo seguirá
rechazando el aviso. Conservar journal, respaldo, logs y checkpoint original.
No se requiere borrar temporales ni cambiar permisos sobre datos o archivos JVM.

Las pruebas usan datos ficticios y Zimbra simulado. La validación en Linux real y
el resultado de la corrida del operador se registran por separado.
