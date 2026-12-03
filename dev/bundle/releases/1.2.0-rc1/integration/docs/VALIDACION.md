# Validación del bundle 1.2.0-rc1

Candidato de laboratorio. Las pruebas usaron fuentes locales, identidades
ficticias, respaldos sintéticos y adaptadores simulados de Zimbra.
Consulta [los resultados estructurados](INFORME-VALIDACION.json).

| Control | Evidencia |
| --- | --- |
| B-01 y B-03 | Suite integrada Ubuntu WSL con Python 3.12.3, 71 pruebas aprobadas. Se consultó la CLI real y se comprobaron las versiones, validación de rutas, fase por launcher, modos y bloqueos. Python 3.8 se comprobó con sintaxis y despacho simulado de los launchers de respaldo. |
| B-02 | Instalación nueva, actualización sobre raíz anterior, cancelación y rechazo de sobrescritura comprobados con montajes privados de /opt, /run/lock y datos NSS ficticios. Se verificaron permisos de scripts y conservación de un release y una carpeta de scripts anteriores. |
| B-03 | Los 56 scripts públicos pasaron ShellCheck 0.9.0. El ensayo de wrappers desde el árbol instalado recorrió las fases con capturadores de argumentos, incluidas las dos familias de alcance temporal y la ruta con descriptor. |
| B-04 y B-05 | Interoperabilidad con archivos ficticios. La suite integrada validó un V3 reanudado de 3.2.0 con el lector 2.0.10 y comprobó el contrato del productor 2.5.4 con el lector 1.8.0-rc2. Se probaron casos de restauración ficticia, reanudación, capacidad y recuperación parcial. |
| B-06 | Tres pruebas de composición en Windows verificaron versiones, guías, ejemplos y rechazo de catálogos inconsistentes. El empaquetador comprueba bytes, inventario, modos, catálogos, CRC y SHA-256 externo durante construcción y verificación. |
| B-07 | Pendiente. Validar servidor de origen y destino exactos, recuperación real, GPG operativo y checkpoint. |

Las pruebas locales no certifican instalación ni recuperabilidad en un servidor
Zimbra real. Se requiere ejecutar las entradas en Linux con los intérpretes
mínimos 3.8 y 3.10 para los roles correspondientes. La restauración de
configuración global 1.0.13 conserva el estado **NO PROBADA**.
