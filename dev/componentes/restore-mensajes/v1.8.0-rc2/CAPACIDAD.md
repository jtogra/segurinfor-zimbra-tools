# Cálculo de capacidad

Se leen TGZ anidados en streaming sin extraerlos. Se suman tamaños lógicos y
archivos; nombres REST con backslash literal se conservan porque no se extraen.
GPG se descifra por pipe con agente, sin passphrase en argumentos ni copias para
medir; timeout 1h. Un fallo, falta de clave, formato inseguro o volumen desconocido
produce capacidad indeterminada y bloquea. La ejecución sí necesita temporales.

Para cada sistema de archivos, agrupado por st_dev:

    requerido = ceil(consumo adicional máximo simultáneo estimado × (1 + margen/100))

Margen entero entre 30 y 1000%, por defecto 30. No significa dejar libre 30% de la
capacidad total del disco. El backup existente ya ocupa espacio y no se cuenta otra
vez. statvfs consulta bytes disponibles, tamaño de bloque e inodos del usuario.
Sin contabilidad de inodos se bloquea conservadoramente.

Reservas documentadas del método v1:
- Mensajes: suma expandida redondeada por archivo a bloques, acumulativa.
- Índices: 100% de esa suma; DB/metadatos: 10% adicional, estimaciones conservadoras.
- Staging interno de Zimbra: otro buzón expandido de mayor tamaño.
- Precheck: pico de TGZ preparado en WORK_ROOT (incluye bundle descifrado con GPG).
- Restore: pico de TGZ preparado en /tmp (incluye bundle descifrado con GPG).
- Evidencia: 64 MiB en trabajo y 16 MiB en informes; inodos adicionales reservados.

Se toma el mayor pico de precheck o restore por partición; no se suman fases que
no coinciden. Si varios volúmenes del mismo rol comparten FS se cuenta una reserva
del rol. Cada FS distinto recibe conservadoramente toda la reserva del rol.
Se incluyen todos los volúmenes primaryMessage/index listados y /opt/zimbra/db/data;
no se asume que /opt, /tmp y trabajo tengan almacenamiento distinto. Cambios de
volúmenes desde plan bloquean. Layout DB diferente: indeterminado hasta adaptar y probar.

`inspect` informa tamaño fuente y pico temporal. `plan` guarda por cuenta bytes
lógicos, archivos, pico temporal y bytes redondeados por tamaño de bloque de los
volúmenes de destino. Guarda también espacio libre, estimado, requerido, margen,
déficit e inodos por FS. El hash cubre ambos conjuntos de datos. `precheck` y `restore`/`resume`
recalculan; entre buzones se resta el trabajo restored/verified y se consulta
otra vez el libre actual. Unidades running/failed bloquean antes de reintentar.

Límites: índices/DB y staging son heurísticos; no garantizan todo crecimiento
posible. Cuotas de usuario, disponibilidad física de thin provisioning, reservas
externas y escritores concurrentes requieren revisión operativa. No se interrumpe
a ciegas un postRestURL por falta de espacio, pues deja un resultado incierto:
se bloquean nuevas unidades y se concilia. Solo laboratorio, no producción.
El medidor y el JSON de plan admiten superar los topes de dos millones de archivos,
4 TiB por buzón y 8/16 MiB de JSON de versiones anteriores. Cada stream conserva
su plazo de 1 h comprobado durante las lecturas. Si cambia el tamaño de bloque y
el plan carece de ese total, se requiere un plan nuevo. Los planes anteriores con
listas de tamaños recalculan a partir de su medición original. El rendimiento con
respaldos grandes se verifica en un ensayo representativo.
