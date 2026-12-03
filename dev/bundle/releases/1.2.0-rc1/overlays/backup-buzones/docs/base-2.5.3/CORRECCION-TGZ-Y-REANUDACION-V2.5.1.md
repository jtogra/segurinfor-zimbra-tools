# Candidata 2.5.1-rc1: TGZ y reanudación de un conjunto 2.5.0

## Problema y alcance

En una captura real de Zimbra 8.8.15 P45, 120 de N cuentas quedaron pendientes porque el TGZ REST contenía `\` dentro del nombre final de un archivo regular. La 2.5.0-rc1 rechazaba cualquier `\` como `validacion: TGZ inseguro`. Una cuenta adicional quedó pendiente por `colision-o-checksum-invalido`; esta versión **no repara** esa colisión.

La entrada es un TGZ privado obtenido por HTTPS de Zimbra. El programa lo trata como artefacto opaco: lee las entradas y el contenido para verificar integridad, pero no extrae sus miembros al filesystem. El bundle exterior contiene `messages/messages.tgz` y el restaurador previsto entrega ese TGZ a Zimbra por `postRestURL`. No se deben publicar nombres internos, cuentas ni datos del TGZ en diagnósticos.

## Flujo y límites de seguridad

1. Descubrir versión/rol/perfil de Zimbra y validar las variables HTTPS y la raíz autorizada.
2. Si se reanuda un ID 2.5.0-rc1, conservar su inventario, alcance, protección y `tool_version=2.5.0-rc1`. Registrar en el log que el motor es 2.5.1-rc1. No aceptar otras versiones anteriores ni cambiar el formato `account-bundle-v1`.
3. Capturar el TGZ en staging privado `0700`. Validar cada entrada sin extraerla: ruta POSIX y Windows relativas, sin `..`, enlaces ni dispositivos; nombres únicos incluso según Windows. Se permite `\` únicamente dentro del nombre final de un archivo regular, nunca en directorios, al inicio o final, ni formando segmentos vacíos, `.` o `..`.
4. Verificar lectura y CRC del TGZ, empaquetar componentes, verificar inventario interno y hashes, publicar sin sobrescritura y registrar estado. Los fallos permanecen parciales y conservan los temporales para diagnóstico.

La versión nueva genera conjuntos nuevos con `tool_version=2.5.1-rc1`. En conjuntos 2.5.0 reanudados, los bundles nuevos y el manifest mantienen `2.5.0-rc1`, lo que evita mezclar versiones declaradas dentro del mismo conjunto. Nunca editar `RUN_CONFIG.tsv` ni cambiar los archivos ya verificados.

## Validación antes de usar con datos reales

Las pruebas locales usan TGZ sintéticos: aceptan un archivo con `\` en el nombre final y rechazan barra en directorios, traversal Windows, rutas absolutas, enlaces y nombres equivalentes bajo Windows. También se verifica compilación Python. El shell y los flujos reales de Zimbra requieren validación en Linux/laboratorio.

Evidencia operativa recibida el 2026-10-20: el verificador `tar` de 2.5.1-rc1 leyó **un** TGZ real previamente rechazado y reportó N miembros y N archivos `.eml`, con `restore_test=not-tested`. El verificador 2.5.0-rc1 rechazó ese mismo TGZ. Esta prueba se ejecutó en una shell `root`; antes de reanudar, comprobar la lectura y los permisos con `zimbra`, que es el usuario exigido por el motor. No se han probado los demás TGZ afectados ni la captura o restauración de extremo a extremo.

Evidencia adicional recibida: el mismo TGZ fue leído satisfactoriamente por el verificador 2.5.1-rc1 ejecutado como `zimbra`, con los mismos conteos. `bash -n` sobre el script principal 2.5.1-rc1 terminó sin diagnóstico. Estas pruebas cubren lectura estructural y sintaxis, no una exportación completa ni restauración.

Antes de reanudar, copiar esta candidata a una ubicación de prueba en el servidor y ejecutar en modo **solo lectura** su validador contra un TGZ temporal de una cuenta afectada, después de verificar procedencia e integridad del paquete instalado:

```bash
python3 /opt/backup_tools/app/programas/respaldar-buzones/v2.5.1-rc1/backup_mensajes_v2_support.py tar RUTA_ABSOLUTA_AL_TGZ_PRIVADO
```

`RUTA_ABSOLUTA_AL_TGZ_PRIVADO` debe ser un `messages/messages.tgz` conservado bajo `.componentes.part.*` de la ejecución; no publique su ruta completa ni su contenido. Un resultado correcto confirma solo lectura estructural del archivo probado. Si aparece otra regla insegura, conservar el conjunto y detener el avance.

## Reanudación controlada y rollback

La 2.5.1-rc1 puede reanudar el ID parcial 2.5.0-rc1 desde `tmux`, con el usuario `zimbra` y el entorno HTTPS cargado. `--resume` no acepta cambiar el alcance. La confirmación de datos sin cifrar sigue siendo interactiva. Antes, comprobar que no hay otro proceso activo, capacidad e inodos disponibles y una copia protegida del conjunto parcial. No ejecutar la 2.5.0-rc1 en paralelo ni editar artefactos del conjunto.

La cuenta con colisión no se recupera automáticamente: el programa evita sobrescribir un artefacto cuyo checksum o estado no se verificó. Analizar y preservar esa evidencia por separado antes de cualquier decisión sobre una nueva exportación.

Para rollback operativo, detener la ejecución de forma controlada; el conjunto queda parcial y los archivos existentes no se sobrescriben. Conservar el paquete 2.5.0 y el conjunto original. No declarar recuperabilidad ni migración completada hasta que un restaurador reconozca la versión registrada y una restauración representativa pase en laboratorio. El restaurador candidato 1.4.0-rc1 aún no declara compatibilidad con 2.5.x.
