# Reanudación del respaldo lógico v3.2.0

Como usuario zimbra, repetir las opciones originales de rutas, alcance, protección y perfil y agregar `--resume ID`. Se permiten ajustes de concurrencia, timeout y capacidad. `--resume ID --dry-run` usa el bloqueo existente y consulta el origen sin escribir estado.

Flujo: validar destino y bloqueo, fijar contrato e inventario nombre/UUID, capturar configuración, exportar cuentas, verificar hashes, regenerar metadatos y publicar. La captura lógica cubre un intervalo UTC y puede combinar intentos. El inventario es una lista cerrada; cualquier cambio de nombres o UUID detiene la reanudación. El área privada de trabajo pertenece a zimbra, modo 0700. El proceso verifica rutas canónicas, tipos de archivo y SHA-256. Estos hashes detectan daños accidentales dentro de raíces administradas de confianza. No autentican evidencia frente a quien controla esas raíces.

Cada cuenta se valida con un catálogo de cinco archivos y una marca de tiempo de captura. La configuración compartida y del sistema se verifica como una unidad. Se repite una unidad incompleta o con daños. Si se solicitaron hashes de contraseña, se vuelven a consultar por UUID, con la política original y sin reutilizar restos sensibles. Los parciales se conservan para diagnóstico. Administrar la retención en un procedimiento separado.

La publicación usa partes en el filesystem de destino y conserva un registro del checksum antes de mover los artefactos. Una pareja completa y válida se reconoce en reintentos. Una colisión no atribuible al intento exige conciliación manual. Un fallo conserva el ID y devuelve código distinto de cero. Las señales INT y TERM usan 130 y 143. Para revertir el cambio de programa, usar v3.1.2 e iniciar una corrida nueva con otro ID. Conservar el parcial v3.2.0 si se requiere continuar con esa versión.

La recuperación de un proceso terminado abruptamente supone un filesystem íntegro y un bloqueo compartido por todos los operadores de esas raíces. Usar almacenamiento cifrado y controlado para trabajo y datos. Los SHA-256 adjuntos sirven para verificar integridad estructural. La firma y custodia externa del catálogo corresponden al flujo de entrega. Estimar espacio para parciales, TAR, GPG y margen operativo. Medir RPO/RTO y probar restauración aislada antes de habilitar la versión en producción.

Referencia primaria para `zmprov` y los identificadores aceptados por sus consultas, consultada el 2026-11-05. [Zimbra Tech Center](https://wiki.zimbra.com/index.php?title=Zmprov). Verificar salida y comportamiento en el build y patch exactos de OSE 8.8.x o 10.1.x sobre Ubuntu.

## Diseño base

# Diseño de integración — backup-cuentas

Candidata de laboratorio; no certifica restauración en un servidor real.

Problema: fases repetibles y rutas persistentes. Entradas: configuración privada,
backup o selección ficticia reemplazada por alcance autorizado. Salidas: artefactos,
planes/reportes/journal privados según motor. Secuencia: preparar -> validar ->
planificar donde exista -> ejecutar autorizado -> verificar -> registrar/conciliar.
Separación root/zimbra, argumentos citados, fuente de variables propia revisada,
sin eval ni shell construido. Temporales del motor privados y cleanup; evidencia
persistente no se borra automáticamente. No sobrescribir operaciones/releases.
Fallo incierto de restore exige conciliación/checkpoint externo, nunca reintento ciego.

# Backup-cuentas 3.2.0 — contrato de propietario y permisos del archivo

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
historial acumulado y paqueteLF/sin BOM. Próximo bundle debe seleccionar 3.2.0
explícitamente; no editar copias deploy ni reemplazar silenciosamente su launcher.

Fuente primaria GNU tar consultada 2026-10-28:
https://www.gnu.org/software/tar/manual/html_node/Option-Summary.html
UID/GID y modo son metadatos del TAR; no se transforman los contenidos de archivos.
