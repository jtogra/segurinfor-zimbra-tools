# Implementación de restauración de cuentas V2

Fecha: 2026-10-28. Estado: implementación local autorizada, no ejecución de servidor.

Corrección 2.0.1 conservada: reconocer lockout y conservarlo como estado origen, con estado
destino locked para que no caduque el bloqueo. Ver CORRECCION-LOCKOUT.md. No se
cambian backups, cuentas preexistentes ni COS.

Corrección 2.0.2 conservada: lector específico de gdl para separar atributos y pie members en
backup y destino, con contraste contra .members y atributos de miembros cuando
existen. No se relaja el lector genérico. Ver CORRECCION-GDL-MEMBERS.md.

Corrección 2.0.3 conservada: SSHA512 original admitido con validación estricta de base64 y sal;
resume acepta manifiestos 2.0.2, 2.0.3, 2.0.4, 2.0.5, 2.0.6, 2.0.7 y 2.0.9 sin cambiar sus huellas ni adoptar objetos
ajenos. Conserva version de creación y registra last_engine_version del motor nuevo.
Ver CORRECCION-SSHA512.md. No se cambia política ni contenido del backup.

Corrección 2.0.4 conservada: excluir usuario del secreto temporal y clasificar motivos fijos
de INVALID_PASSWORD sin conservar respuesta. Máximo3 ca únicamente si el motivo
es usuario/común, consultando ausencia antes de cada repetición. Sin reintentos
ante timeout, otras reglas, códigos desconocidos o cuenta presente/ambigua.
Ver CORRECCION-PASSWORD-CREACION.md. La COS no se modifica.

Corrección2.0.5 conservada: SIG_ID_NONE se conserva solo en preferencias; no exige mapa ni
crea objeto. Referencias reales conservan traducción/validación. El marcador como
ID de objeto se rechaza en origen/destino. Ver CORRECCION-SIG-ID-NONE.md.

Corrección2.0.6 conservada: atributo userPassword ausente/vacío se distingue de formato inválido,
sin tolerar archivos faltantes o corruptos. La cuenta sigue credential_pending,
sin habilitarla ni marcar hash/final completo; otras continúan incluso con umbral1.
Conserva estados restrictivos de origen y verifica la contención en resume. Reporte
específico y retorno global2. Ver CORRECCION-HASH-AUSENTE.md. La optimización de resume se incorpora en 2.0.9, descrita a continuación.

## Objetivo y entradas

Crear un componente autocontenido 2.0.9 que consuma el árbol V3 de backup_cuentas,
sin modificar el respaldo ni los releases 1.x. Origen OSE 8.8.x V3; destino FOSS/OSE
10.x en Ubuntu, con build exacta registrada. Python 3.8+ y biblioteca estándar.
No se afirma compatibilidad de destino 8.8 ni validación operativa de ninguna build.

Entradas no confiables: atributos multilínea, índices, manifest, hashes sensibles,
configuración JSON privada, respuestas de Zimbra. Selección obligatoria por dominio,
archivo de cuentas o IDs de inventario. COS y nodo mailbox destino explícitos o
comprobados, sin restaurar configuración global ni alterar COS compartida.

## Descomposición y flujo

1. Validar argumentos/configuración y directorios privados, umask 077.
2. Verificar integridad local V3 y normalizar solo lista cerrada de atributos.
3. Preflight destino y COS una vez; inventario agregado por dominio con gaa.
4. Registrar manifiesto de corrida, selección, configuración y plan con SHA-256.
5. En restore, exigir checkpoint/ventana/aprobador y límite, sin preguntas input.
6. Bloqueo exclusivo por destino en raíz fija de trabajo; prechecks de espacio.
7. Crear cuenta locked con COS/nodo destino y contraseña aleatoria compatible.
8. Comprobar UUID; journal por etapas y por componente, sin secretos.
9. Atributos básicos, hash opt-in y comprobación privada, alias, firmas e identidades.
10. Listas estáticas nuevas, aliases de listas y miembros en segunda pasada.
11. Filtros opcionales y estado final respetando locked/closed/pending/maintenance.
12. Verificar por lecturas, reportar pendientes/fallos y generar auditoría COS.

Resume valida backup/configuración/build/host y propiedad por UUID. Una cuenta que
existe sin UUID vinculado inequívocamente al journal no se adopta ni sobrescribe.
Creación interrumpida con cuenta existente y propiedad no demostrable queda ambigua.
No se pretende resolver todos los casos con un skip genérico.

## Salidas y protección

Trabajo privado en /opt/backup_tools/trabajo/restore/cuentas; eventos en
/opt/backup_tools/logs/restore; reportes en /opt/backup_tools/informes/restore/cuentas.
JSON, CSV y Markdown por corrida; archivos 0600, directorios 0700, sin symlinks.
Logs y journal solo IDs, etapas, UUID, códigos y estados; no contraseñas, hashes,
contenido de firmas/filtros, direcciones de usuario ni respuestas crudas de procesos.
CSV con protección de fórmulas; errores redactados. Job JSON sin credenciales.
No retención automática ni borrados: el responsable define custodia/retención/cifrado.
Los hashes siguen solo en respaldo protegido y memoria, transporte por relay pipe.

## Fuentes y compatibilidad

Se extrae el lector/validador V3, política de contraseña y relay probados localmente
de 1.0.13, con procedencia y hash; no se depende de otro release instalado.
La aplicación V2 no expone confirmaciones ni importación masiva de atributos de V1.
Fuentes primarias consultadas el 2026-10-28:
https://github.com/Zimbra/adminguide/blob/develop/cmdlineutils.adoc
https://wiki.zimbra.com/wiki/Steps_to_get_all_signature_list_of_a_user_and_steps_to_delete_signature
https://zimbra.github.io/documentation/zimbra-10/config-guide.html
https://raw.githubusercontent.com/Zimbra/zm-mailbox/develop/store/src/java/com/zimbra/cs/account/ProvUtil.java
Los comandos concretos requieren prueba sobre build destino; el código de referencia
no demuestra por sí solo que el servidor acepte un atributo o extensión Sieve.

## Límites y aceptación

Cuenta existente ajena: skip sin cambios. Miembros/alias ajenos no se toman por fuerza.
Firmas: texto/HTML y referencias requieren mapa de IDs, no UUID origen directo.
Identidad de envío fuera de la cuenta/aliases autorizados queda pendiente.
Listas dinámicas, derechos delegados y cruces de dominio no autorizados se reportan;
no se anuncian como restaurados. Reglas Sieve se aplican solo con opt-in; no son shell.
El export humano que imita fronteras de atributos puede ser ambiguo: se declara la
limitación y se requieren fixtures representativos y validación de contenido final.
La integridad de hashes no demuestra autenticidad ni fortaleza de contraseña original.
Verify comprueba directorio/configuración; no sustituye pruebas de correo/autenticación.

Pruebas: argumentos inválidos, rutas inseguras, fallos de procesos, timeout, bloqueo,
espacio, cuenta existente, locked, hash sin exposición, multilinea, listas, conflictos,
fallos por etapa, reanudación y no duplicación. Mocks de Zimbra con fixtures ficticios;
validación Linux/Ubuntu/Zimbra y recuperación representativa quedan explícitas pendientes.

## Rollback

No ejecutar restores reales durante el desarrollo. Para una corrida autorizada se
requiere checkpoint consistente probado y considerar otros dominios/correo nuevo.
Primero conciliar objetos propios por UUID, sin borrado automático ni restauración
global del servidor compartido. Un rollback del programa no revierte datos Zimbra.
Cada release contiene guía completa, diseño, contrato, pruebas, validación y changelog.

## Extensión 2.0.9


Una dirección From o Reply-To válida que no pertenezca a la cuenta ni a sus alias
queda pendiente de autorización, aunque comparta dominio. No se crean alias ni se
conceden derechos sendAs automáticamente. Se procesa el resto de identidades válidas
y se continúa con otras cuentas. El plan muestra deferred; no consume el umbral de
stop-after-errors. Formatos inválidos, conflictos y fallos de Zimbra siguen siendo errores.

La cuenta queda identity_pending, con etapa identities y final pendientes. Se mantiene
locked para origen active/locked/lockout; conserva closed/pending/maintenance. Si falta
además hash, figura credential_pending y conserva ambas causas en sus respectivos
reportes. El resultado global es 2 mientras existan pendientes: no equivale a éxito.
Consultar identidades-pendientes.csv: id, ordinal de identidad, campo, código y acción;
no contiene nombres, direcciones ni contenido. Repetir resume no concede autorización.
La decisión sobre remitentes adicionales requiere un procedimiento separado; no editar
el respaldo ni el journal para eludirla. La identidad válida sí se importa.

Resume usa automáticamente el journal privado original, sin nuevos parámetros:

- complete coherente: no consulta ni modifica de nuevo esa cuenta.
- ready con todas las etapas: no repite sus componentes; la encola para estado final.
- parcial: comprueba UUID/COS/estado y ejecuta solo las etapas aún pendientes.
- skipped ajena: conserva la omisión, sin consultar ni adoptar la cuenta.

Antes de finalizar una ready comprueba de nuevo UUID, COS y estado de contención.
Antes de activar comprueba también el hash vigente frente al respaldo, en memoria y
sin publicarlo. Las listas conservan sus validaciones. Siguen ejecutándose integridad
del respaldo, validación de configuración/plan original, bloqueo y preflight del destino.
El ahorro afecta a las consultas repetidas de componentes, no a esas garantías ni a
las cuentas nuevas. Evitar cambios concurrentes durante la restauración.

Resume confía en las evidencias privadas de etapas completas: no detectará por sí
solo todas las modificaciones externas posteriores en alias, firmas o filtros. Al cerrar
la restauración ejecutar verify, que siempre consulta y comprueba todas las etapas,
sin escribir cuentas ni alterar el journal. No afirmar restauración completa sin revisarlo.

```bash
CLI=/opt/backup_tools/releases/1.0.0-rc3/libexec/restore-cuentas/2.0.9/restaurar_cuentas.py
RUN_ID=ID_DE_LA_CORRIDA_ORIGINAL
python3 "$CLI" resume --run-id "$RUN_ID" --work-root /opt/backup_tools/trabajo/restore/cuentas
python3 "$CLI" verify --run-id "$RUN_ID" --work-root /opt/backup_tools/trabajo/restore/cuentas
```

No se necesita un plan nuevo para reanudar una corrida compatible 2.0.2 a 2.0.9.
Se preservan plan, configuración, UUID y mapas. No ejecutar restore nuevo para adoptar
cuentas ya creadas. Rollback: detener sin borrar evidencias; no eliminar cuentas ni
revertir restricciones automáticamente. Volver a un motor anterior implica sus controles
y limitaciones, no revierte cambios del directorio. Ver DISENO-RESUME-EFICIENTE.md.


## Progreso en pantalla y archivo — 2.0.9

Se muestran inicio/fin de fases: validación, preflight, planificación, cuentas,
listas_contenedores, listas_miembros, finalizar_cuentas y generar_reportes, según
el subcomando y componentes seleccionados. El último contador de cuentas no indica
fin de ejecución: siguen listas y finalización. Los contadores indican objetos
visitados, incluidos omitidos y pendientes; no equivalen a cuentas restauradas.

En listas y finalización se presenta actual/total, ID interno y estado registrado.
Ejemplo ficticio de consola:

```text
Fase inicio: finalizar_cuentas
finalizar_cuentas 1/2 | ID 00000001 | ready
Esperando respuesta | fase=finalizar_cuentas | ID=00000001 | operación=ga | 15 s transcurridos
finalizar_cuentas 1/2 | ID 00000001 | complete
Fase fin: finalizar_cuentas
Fase inicio: generar_reportes
Fase fin: generar_reportes
Ejecución terminada | código=0
```

Cada operación Zimbra que tarde más de15 segundos emite proceso_espera y aviso de
consola; se repite cada15 segundos hasta que responde o llega al timeout original.
Es un aviso del cliente esperando respuesta, no una prueba de salud de Zimbra.
No hace consultas adicionales, no reintenta comandos y no extiende sus límites.
Una consulta de4 segundos normalmente solo produce los eventos inicio/fin.

El JSONL añade pipeline_phase, object_id/kind y current/total cuando hay objeto;
operation y operation_id correlacionan la operación con proceso_inicio, proceso_espera
y proceso_fin. operation_id es un contador local de esta ejecución, no un ID de cuenta
ni identificador global entre procesos. phase conserva la distinción consulta/batch
en eventos de transporte; pipeline_phase indica el propósito de la consulta.
Los eventos fase_inicio/fase_fin y progreso_objeto delimitan el recorrido; estados
ready/complete/credential_pending/identity_pending mantienen su significado V2.
Los timeouts e interrupciones registran proceso_fin con estado timeout/interrupted.

No se registran argumentos, correos, nombres, secretos ni respuestas Zimbra. El log
sigue privado bajo /opt/backup_tools/logs/restore; usar tail -f sobre la ruta que
imprime esta ejecución. El resultado definitivo sigue siendo el código de salida,
el manifiesto y los reportes; un heartbeat no significa operación exitosa.

No requiere parámetros nuevos. Mantiene resume eficiente y compatibilidad de
corridas2.0.2 a2.0.9. Instalar todos los módulos, incluido progreso.py, en carpeta
nueva. Una ejecución2.0.7 en curso no adquiere esta mejora al copiar archivos:
esperar su salida y usar2.0.9 en el siguiente resume/verify. No iniciar dos restores
simultáneos ni modificar el journal para actualizar la versión. Revisar
DISENO-PROGRESO.md para diseño y VALIDACION.md para alcance de las pruebas.


## Cierre con novedades y consolidado — 2.0.9

Una migración terminada puede conservar incidencias por cuenta. El manifiesto y
resumen incorporan resultado_operativo:

- completa: terminó el recorrido sin incidencias registradas.
- completa_con_novedades: terminó cuentas, listas y finalización; quedan fallos
  particulares tolerados, credenciales o identidades pendientes. No significa que
  cada cuenta esté restaurada ni habilitada. Los estados de cada objeto no cambian.
- incompleta: hubo detención operativa, límite de errores o fases sin completar.
- sin_clasificar: historial de versiones anteriores sin evidencia explícita de cierre.
  El subcomando report no inventa una clasificación nueva ni altera el journal.

Se conserva stop-after-errors y el carácter sistémico de errores de integridad,
propiedad, destino y permisos. Las incidencias particulares pueden continuar hasta
el umbral configurado. No se cambia silenciosamente la configuración de corridas
antiguas ni se activan cuentas pendientes para conseguir un resultado completo.

Códigos:0 sin novedades,2 con novedades O ejecución detenida por errores operativos;
consultar resultado_operativo para distinguirlos. Validación/sistémicos1 e interrupción130.
Verify conserva su resultado de verificación y no reclasifica la restauración previa
como perfecta si encuentra cambios. La etiqueta global no sustituye las pruebas de
correo ni la comprobación individual de credenciales.

Al final se imprime la tabla y se guardan consolidado-cuentas.csv y
consolidado-cuentas.md dentro del directorio de reportes de la corrida:

| Columna | Significado |
| --- | --- |
| id | ID interno del inventario |
| email | Dirección principal del respaldo validado |
| creacion | creada por esta corrida con UUID registrado, existente omitida, no creada o creación no confirmada |
| estado_cuenta | Último estado registrado; no_verificado si no hay evidencia o existe fallo de estado/propiedad |
| password_origen | origen_verificada, ausente_en_respaldo, no_modificada, no_solicitada, pendiente_o_no_verificada o discrepancia_detectada |
| resultado | Estado individual del journal; no se convierte un pendiente en complete |
| notas | Códigos de incidencias, sin texto crudo de Zimbra |

origen_verificada significa que el valor coincidió con el respaldo en la etapa hash,
tras aplicarlo si fue necesario. No distingue una escritura nueva de un valor ya
coincidente y no demuestra autenticación. Una cuenta existente omitida no afirma
recuperación de contraseña ni estado actual; no se consulta para adoptarla.
El estado es evidencia histórica, no lectura online del subcomando report. Verify
puede añadir discrepancias a las notas sin alterar el journal histórico.

Por autorización explícita del operador, los eventos de cuenta, consola y consolidado
incluyen ID y email. Los reportes especializados anteriores conservan su esquema.
No se publican hashes, contraseñas, argumentos completos ni contenido de firmas o
filtros. CSV con escape contra fórmulas y Markdown con escape de celdas. Archivos
privados0600 y directorios0700: contienen datos personales, compartirlos solo por
canales autorizados y no incorporarlos al repositorio.

```bash
CLI=/opt/backup_tools/releases/1.0.0-rc3/libexec/restore-cuentas/2.0.9/restaurar_cuentas.py
python3 "$CLI" report --run-id "$RUN_ID" --work-root /opt/backup_tools/trabajo/restore/cuentas
```

report vuelve a validar el respaldo para obtener emails del inventario; no consulta
ni modifica Zimbra. Requiere conservar el respaldo en la ruta original. Una ejecución
resume nueva puede clasificar el cierre al terminar, sin repetir etapas completas.
Instalar todos los módulos, incluidos consolidado.py y progreso.py, en directorio
nuevo; compatibilidad de resume2.0.2..9, sin editar job, plan ni journal originales.

