# Corrección de TGZ en v2.5.3-rc1

## Problema y datos de entrada

Zimbra exportó dos TGZ de mensajes cuyos miembros 6607 y 6375 son archivos regulares con barras invertidas consecutivas en el nombre final. No hay barras en directorios ni segmentos `.` o `..`. La v2.5.1 trata el segmento vacío entre barras como inseguro y deja ambas cuentas pendientes. Los nombres y contenidos no se registran.

## Flujo y control de seguridad

El TGZ se conserva opaco y no se extrae localmente. Por cada miembro, el validador comprueba que la ruta POSIX y Windows sea relativa, sin retroceso, tipo permitido y única. Solo para archivos regulares se permiten barras invertidas en el nombre final, incluidas las consecutivas. La representación Windows normalizada se usa para detectar alias: si dos miembros se interpretan como el mismo nombre, el TGZ se rechaza. Persisten los rechazos de barras en directorios, segmentos `.` o `..`, rutas absolutas, enlaces y dispositivos.

El resultado exitoso sigue siendo una validación estructural. Los dos TGZ reales deben probarse con el comando `tar` del soporte v2.5.3 antes de reanudar; luego se requiere manifest, checksums y restauración controlada en laboratorio. Un fallo conserva el staging y el estado parcial. Para revertir, volver a la carpeta versionada 2.5.2 sin modificar los artefactos. No borrar manualmente los temporales del conjunto.
