> Documento heredado de 2.3.0-rc1. Para ejecutar 2.5.0-rc1 use [GUIA-DE-EJECUCION-V2.5.md](GUIA-DE-EJECUCION-V2.5.md); los ejemplos de rutas de este documento pueden estar desactualizados.

# Notas de release candidate — 2.3.0-rc1

Fecha de empaquetado: 2026-10-09.

## Objetivo

Respaldar los servidores Zimbra 8.8.15 de los clientes (P45, P46, P47 y GA3869
P45) con un único programa para migrarlos a Zimbra 10.1.20, y poder
programarlo sin menús.

## Cambios respecto de 2.2.1-rc1

- Tabla de perfiles `perfiles_zimbra.tsv` y detección automática del perfil.
  Se retiraron los cinco wrappers por parche. Los IDs de perfil no cambian
  (`zimbra-8.8.15-p45`, `zimbra-8.8.15-p46`, `zimbra-8.8.15-p47`,
  `zimbra-8.8.15-ga3869-ubuntu18-p45`, `zimbra-10.1-foss`), así que el
  restaurador los reconoce igual.
- Nueva opción `--profile ID` para exigir un perfil concreto; si el servidor
  detecta otro, el programa se detiene.
- Retirada la copia a NAS: opción `--nas-root`, menú de NAS, réplica integrada
  `replicate_to_nas`, script `backup_existente_a_nas_v2_2.sh`,
  `backup_nas_v2_manifest.py` y su documentación. El estado intermedio
  `complete-local` desaparece: un conjunto sin pendientes termina en `complete`.
- `RUN_CONFIG.tsv` ya no tiene la clave `nas_root`.
- Nueva opción `--accounts-file RUTA` (agregada el 2026-10-09): respalda solo
  las cuentas del archivo que existen en Zimbra y reporta las demás en
  `informes/cuentas_no_encontradas.tsv`. `RUN_CONFIG.tsv` gana la clave
  `accounts_file`, `MANIFEST.json` la sección `requested_accounts`, y hay un
  código de salida nuevo, `6`.
- Se retiró del paquete el ejemplo `respaldos_zimbra88_componentes.sh.txt`, que
  contenía un dominio real de cliente.

## Compatibilidad de conjuntos

Los conjuntos se identifican con `tool_version=2.3.0-rc1`. Un ID creado con
2.2.1-rc1 u otra versión se reanuda solo con su paquete original.

## Fallos conocidos que esta versión resuelve

Del análisis de versiones 2.0.0 a 2.2.1-rc1:

- Fallo 1: no podía ejecutarse sin terminal si no se usaba NAS.
- Fallo 4: la réplica NAS integrada escribía sin staging ni firma.
- Fallo 16: el script NAS exigía permiso de ejecución en su auxiliar Python.
- Fallo 17: el paquete incluía un dominio real en un ejemplo.

Los demás fallos del análisis siguen abiertos en esta RC.

## Criterios de salida de RC

1. Pruebas de detección de perfil con salidas simuladas de `zmcontrol -v`
   (hechas: 11 casos, ver más abajo).
2. Exportación y validación en una cuenta ficticia vacía y una con cada
   componente, para cada uno de los cuatro perfiles 8.8.15.
3. Restauración controlada en Zimbra 10.1.20 sobre Ubuntu 24.04 y
   conciliación de los objetos exportados, por perfil.
4. Revisión del titular y aprobación formal de la licencia definitiva.

Hasta completar esos puntos, el estado es **RC para laboratorio autorizado**.

## Pruebas de detección realizadas

Con `zmcontrol -v` y `/etc/os-release` simulados: P45, P46 y P47 sobre 20.04
detectan su perfil; GA3869 sobre 18.04 se rechaza sin
`--accept-unverified-ubuntu18` y se acepta con ella; 10.1.20 se acepta con
`--accept-unverified-zimbra10`; se rechazan P46 sobre 18.04, P44, Network
Edition y un `--profile` distinto del detectado.

## Pruebas de la lista de cuentas realizadas

Con un inventario `zmprov` simulado: se incluyen solo las cuentas existentes
(sin distinguir mayúsculas ni espacios), y se informan como `duplicada`,
`no-existe`, `excluida-cuenta-tecnica`, `fuera-del-dominio` y
`direccion-invalida` las líneas que corresponden. Se rechazan un archivo con
permisos 0644, un archivo sin cuentas y `--resume` junto con `--accounts-file`.
Si ninguna cuenta existe, el programa se detiene con el informe escrito. No se
probó contra un Zimbra real.
