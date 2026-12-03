> Documento heredado de 2.3.0-rc1. Para ejecutar 2.5.0-rc1 use [GUIA-DE-EJECUCION-V2.5.md](GUIA-DE-EJECUCION-V2.5.md); los ejemplos de rutas de este documento pueden estar desactualizados.

# Diseño y seguridad — 2.3.0-rc1

## Problema, alcance y autorización

El problema es crear recovery points lógicos verificables de datos de buzones
sin convertir nombres, contenido de correos, contraseñas o tokens en entradas
inseguras. La herramienta opera únicamente sobre el Zimbra local bajo el
usuario `zimbra`; el backup no autoriza restaurar, purgar, cambiar cuentas ni
modificar servicios.

## Entradas y salidas

Entradas: perfil exacto de Zimbra/Ubuntu, raíz autorizada, dominio opcional,
cuentas técnicas excluidas, alcance de mensajes, componentes, protección GPG o
aceptación interactiva de texto claro y timeout. El perfil se detecta con
`perfiles_zimbra.tsv`.

Salidas: ID de ejecución, inventario congelado, bundles `cuenta.tgz` o
`cuenta.tgz.gpg`, hashes, estado por cuenta, manifest JSON, catálogo e informes
privados. El estado de captura y la prueba de restauración son distintos: el
manifest registra `restore_test_status=not-tested` hasta que exista evidencia.

## Límite con el backup de configuración

El motor de configuración 3.0.1 es autoritativo para dominios, COS, cuentas,
alias, listas, identidades, firmas, filtros y hashes de contraseña. El motor de
mensajes es autoritativo para mensajes, contactos, calendarios, tareas y
etiquetas. La RC sigue exportando firmas y filtros para compatibilidad y
portabilidad, pero una restauración conjunta debe tratarlos como auxiliares y
aplicarlos desde una sola fuente aprobada.

La separación permite calendarios, repositorios, claves y políticas de
retención distintos. Un futuro wrapper solo podrá relacionar IDs y evidencia;
no fusionará artefactos ni permisos.

## Controles

- `set -Eeuo pipefail`, `umask 077`, directorios 0700 y archivos 0600.
- Validación de versiones, cuentas, dominios, rutas, fingerprints y opciones.
- Bloqueo exclusivo, inventario congelado, límites de espacio/inodos y timeout.
- Temporales seguros, publicación sin sobrescritura y reanudación por estado.
- HTTPS sin redirects, token delegado en memoria y ningún secreto en
  argumentos, manifiestos ni documentación.
- Validación de bundle/TGZ sin extraer, SHA-256 por artefacto y catálogo.

## Límites y riesgos residuales

La captura en línea no es un snapshot transaccional de todos los buzones. SHA-256
detecta corrupción accidental, pero el catálogo no está firmado: la autenticidad
criptográfica del repositorio es un riesgo residual. GPG protege confidencialidad
si la clave pública y la custodia del destinatario son correctas. Se requiere una
copia fuera del dominio de fallo, política de retención separada y una prueba de
restauración periódica.
