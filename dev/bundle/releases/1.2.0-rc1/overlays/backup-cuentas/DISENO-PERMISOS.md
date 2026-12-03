# Backup-cuentas 3.1.2 — contrato de propietario y permisos del archivo

Fecha: 2026-10-28, Ecuador. Implementación local autorizada; sin ejecución de Zimbra.

## Problema, entradas y objetivo

El productor 3.1.1 corre como zimbra y conserva ese propietario en el TAR. El
restaurador, ejecutado como root, exige archivos privados de hashes de su propio
usuario. Una extracción root que conserva el propietario del TAR antiguo deja
los hashes como zimbra y falla ARCHIVO_REQUIERE_0600 aun con modo 0600 correcto.

Entradas: staging lógico V3 íntegro generado por zimbra, inventarios y checksums,
GNU tar de Ubuntu, políticas GPG/texto claro ya autorizadas. Salidas: TAR con
UID/GID numéricos 0:0 y modos privados, contenido/checksums internos intactos,
manifest schema 1.1 con declaración aditiva de la política de archivo. .tar.gz y
.gpg externos continúan perteneciendo al productor zimbra con umask077.

## Descomposición y flujo

1. Validar GNU tar en preflight antes de capturar datos.
2. Capturar como zimbra con temporales/árbol privados; no añadir sudo ni chown root.
3. Integrar hashes y conservar el valor userPassword original, incluido SSHA512.
4. Declarar política root-root-private-v1 en manifest, cerrar y verificar SHA256SUMS.
5. Crear TAR con --owner=0 --group=0 --numeric-owner y modo simbólico privado:
   u=rwX,go=,a-s,a-t. Directorios 0700; archivos ordinarios 0600; un ejecutable
   previamente capturado puede quedar 0700. Hashes capturados ordinarios quedan0600.
6. Validar tabla/rutas con control existente, cifrar si se indicó GPG y publicar
   por rename/checksum externo como antes. No alterar bytes del staging ni usar
   permisos de root en el productor.
7. En destino, verificar checksum/estructura y extraer como root en carpeta nueva
   privada con --same-owner --numeric-owner --same-permissions. Verificar hashes
   root:root 0600 y directorios 0700 antes de inspect/restore.

No cambiar directorios operativos del productor a root: debe seguir escribiendo
como zimbra. Extraer como zimbra o usar --no-same-owner anula el contrato de destino;
los UID reales no pueden imponerse sin privilegios al extraer. No se modifica
ningún backup ya publicado ni la corrida de restore actual. No cambiar permisos
del filesystem Zimbra ni restaurar ownership del sistema desde este backup lógico.

## Amenazas, límites y rollback

No exponer valores, generar contraseñas ni decodificar hashes. Lista cerrada de
opciones GNU tar, sin eval ni archivos de opciones externos. Limitar operaciones a
staging/destino validados. Limpiar bits especiales en metadatos; no crear TAR con
permisos de grupo/otros. Captura/cifrado/opt-in y límites previos siguen vigentes.
Las opciones TAR no cifran contenidos ni prueban autenticidad/recuperabilidad.
Un fallo de TAR impide publicación completa. Se conserva gestión de parciales.

Rollback: volver a 3.1.1 conservado para nuevas capturas; los backups nuevos pueden
leerse con contrato V3 anterior, pero su consumidor debe respetar owner/mode. No
reescribir archivos existentes; no recalcular SHA de respaldos del operador. Para
la corrida actual continuar la corrección de permisos ya aplicada y resume original.

## Evidencia y aceptación

Pruebas con funciones reales y datos ficticios: flags TAR, metadatos UID/GID/mode
de todos los miembros, cero bits especiales/grupo/otros, bytes/SHA idénticos, sin
modificar staging, rutas inválidas, fallo de TAR, publicación/cifrado simulado,
reconocimiento por lector restore-cuentas 2.0.3, modos reales tras extracción Linux
root en directorio temporal aislado, sintaxis Bash, ShellCheck disponible y pruebas
de opciones/ramas. No se declara prueba de Zimbra real ni cifrado GPG end-to-end.

Guía completa y duplicada por release, formato V3, uso sin GPG, matriz de validación,
historial acumulado y paqueteLF/sin BOM. Próximo bundle debe seleccionar 3.1.2
explícitamente; no editar copias deploy ni reemplazar silenciosamente su launcher.

Fuente primaria GNU tar consultada 2026-10-28:
https://www.gnu.org/software/tar/manual/html_node/Option-Summary.html
UID/GID y modo son metadatos del TAR; no se transforman los contenidos de archivos.
