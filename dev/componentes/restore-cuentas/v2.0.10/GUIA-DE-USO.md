# Corrección 2.0.10 del preámbulo JVM

El lector reconoce únicamente en la primera línea el aviso JVM de bloqueo de
`/tmp/hsperfdata_zimbra/PID` con `errno = 11`. El aviso se omite en memoria.
Los bytes y checksums del respaldo se conservan. Admite resume de 2.0.9, además
de las versiones previas documentadas. Ver CORRECCION-JVM-PERFDATA.md.

# Guía completa — restauración de cuentas 2.0.10

Fecha: 2026-10-29. Entrega candidata para laboratorio. Python 3.8+ y biblioteca
estándar. Archivos UTF-8, finales LF y sin BOM. Esta guía se incluye completa en
cada release, junto con diseño, contrato, conceptos, validación e historial acumulado.


## Cierre con novedades y consolidado — 2.0.10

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
CLI=/opt/backup_tools/releases/1.0.0-rc3/libexec/restore-cuentas/2.0.10/restaurar_cuentas.py
python3 "$CLI" report --run-id "$RUN_ID" --work-root /opt/backup_tools/trabajo/restore/cuentas
```

report vuelve a validar el respaldo para obtener emails del inventario; no consulta
ni modifica Zimbra. Requiere conservar el respaldo en la ruta original. Una ejecución
resume nueva puede clasificar el cierre al terminar, sin repetir etapas completas.
Instalar todos los módulos, incluidos consolidado.py y progreso.py, en directorio
nuevo; compatibilidad de resume2.0.2..9, sin editar job, plan ni journal originales.

## Progreso conservado de 2.0.8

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

No se registran argumentos, nombres personales, secretos ni respuestas Zimbra. Desde2.0.10 se incluyen correos de cuenta por autorización explícita. El log
sigue privado bajo /opt/backup_tools/logs/restore; usar tail -f sobre la ruta que
imprime esta ejecución. El resultado definitivo sigue siendo el código de salida,
el manifiesto y los reportes; un heartbeat no significa operación exitosa.

No requiere parámetros nuevos. Mantiene resume eficiente y compatibilidad de
corridas2.0.2 a2.0.10. Instalar todos los módulos, incluido progreso.py, en carpeta
nueva. Una ejecución2.0.7 en curso no adquiere esta mejora al copiar archivos:
esperar su salida y usar2.0.10 en el siguiente resume/verify. No iniciar dos restores
simultáneos ni modificar el journal para actualizar la versión. Revisar
DISENO-PROGRESO.md para diseño y VALIDACION.md para alcance de las pruebas.

## Cambios conservados de 2.0.7: identidades pendientes y resume eficiente

Una dirección From o Reply-To válida que no pertenezca a la cuenta ni a sus alias
queda pendiente de autorización, aunque comparta dominio. No se crean alias ni se
conceden derechos sendAs automáticamente. Se procesa el resto de identidades válidas
y se continúa con otras cuentas. El plan muestra deferred; no consume el umbral de
stop-after-errors. Formatos inválidos, conflictos y fallos de Zimbra siguen siendo errores.

La cuenta queda identity_pending, con etapa identities y final pendientes. Se mantiene
locked para origen active/locked/lockout; conserva closed/pending/maintenance. Si falta
además hash, figura credential_pending y conserva ambas causas en sus respectivos
reportes. El código es2 mientras existan novedades; resultado_operativo distingue cierre con novedades de detención.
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
CLI=/opt/backup_tools/releases/1.0.0-rc3/libexec/restore-cuentas/2.0.10/restaurar_cuentas.py
RUN_ID=ID_DE_LA_CORRIDA_ORIGINAL
python3 "$CLI" resume --run-id "$RUN_ID" --work-root /opt/backup_tools/trabajo/restore/cuentas
python3 "$CLI" verify --run-id "$RUN_ID" --work-root /opt/backup_tools/trabajo/restore/cuentas
```

No se necesita un plan nuevo para reanudar una corrida compatible 2.0.2 a 2.0.10.
Se preservan plan, configuración, UUID y mapas. No ejecutar restore nuevo para adoptar
cuentas ya creadas. Rollback: detener sin borrar evidencias; no eliminar cuentas ni
revertir restricciones automáticamente. Volver a un motor anterior implica sus controles
y limitaciones, no revierte cambios del directorio. Ver DISENO-RESUME-EFICIENTE.md.

## 1. Objetivo, alcance y límites

Consumir el respaldo lógico V3 de backup-cuentas y recuperar cuentas seleccionadas
sin importar cientos de atributos internos. El flujo es: integridad del respaldo →
selección → preflight de destino/COS → inventario agregado → plan → creación locked →
atributos básicos → hash opcional → alias/firmas/identidades → listas → estado final →
verificación e informes. Cada cuenta tiene etapas persistentes y UUID de propiedad.

Destino previsto: Zimbra OSE/FOSS 10.x sobre Ubuntu, nodo con mailbox; el programa
detecta y registra build, Ubuntu, arquitectura, kernel, host, mailhost y COS. Rechaza
destino 8.8 y Network Edition. Origen previsto: export lógico V3 de OSE 8.8.x;
backup-cuentas 3.1.1 es el contrato de referencia. Ninguna combinación de servidor
real está certificada por estas pruebas locales: consultar VALIDACION.md.

El programa no crea dominios ni COS ni restaura configuración global. Deben existir
el dominio seleccionado y la COS elegida. Recomendada una COS dedicada previamente
revisada, sin debilitar una COS compartida por otros dominios. Una política con
expresiones personalizadas que el generador no pueda garantizar se rechaza antes de
crear cuentas; audit-cos puede informar sobre ella. No se cambia automáticamente.

No recupera mensajes, blobs, índices, contraseñas de fuentes externas, privilegios
administrativos, ACL/delegaciones, configuración de servidores, listas dinámicas o
ciclos de listas anidadas. No importa atributos por prefijos amplios. Una firma o
filtro ambiguo queda pendiente; no se elimina silenciosamente una línea problemática.

## 2. Preparación e instalación

Ejecutar como root en el servidor destino. Las consultas/escrituras Zimbra cambian
al usuario zimbra mediante runuser. Requiere `/usr/sbin/runuser`, `/usr/bin/python3`,
`/opt/zimbra/bin/zmprov`, `zmcontrol` y `zmhostname` con sus rutas estándar.
Guardar juntos todos los módulos .py de la entrega; no copiar solamente la entrada.

Verificar el SHA-256 externo del ZIP antes de extraerlo en una carpeta nueva.
Dentro del paquete ejecutar `sha256sum -c SHA256SUMS`. Instalar el directorio de
release en una ruta nueva aprobada, por ejemplo:

```bash
CLI=/opt/backup_tools/releases/1.0.0-rc3/libexec/restore-cuentas/2.0.10/restaurar_cuentas.py
python3 "$CLI" --version
python3 "$CLI" --help
```

La ruta anterior es un ejemplo de instalación compatible con el árbol actual.
Esta entrega no modifica el bundle ni el enlace `bin/szt-restore-cuentas` vigente.
La composición del próximo bundle debe seleccionar explícitamente este componente
y copiar todos sus módulos, documentación y hashes. Conservar las versiones 1.x.

No convertir archivos con editores que agreguen CRLF o BOM. No instalar sobre la
carpeta de otra versión ni ejecutar las entradas fuente del bundle como instaladas.

Crear/verificar carpetas propias de restore, con propietario root y permisos 0700.
El programa crea las ausentes con esos permisos y rechaza carpetas existentes
inseguras; no cambia permisos de árboles ajenos. Revisar antes de ajustar permisos.

```bash
umask 077
install -d -m 0700 /opt/backup_tools/config/restore-cuentas-v2
install -d -m 0700 /opt/backup_tools/trabajo/restore/cuentas
install -d -m 0700 /opt/backup_tools/logs/restore
install -d -m 0700 /opt/backup_tools/informes/restore/cuentas
```

## 3. Configuración privada y selección

Copiar `job.example.json` a una ubicación privada fuera de Git; editar backup_dir,
cos y expected_host. Seleccionar exactamente UN criterio:

- `domain`: todas las cuentas de ese dominio presentes en el inventario del respaldo.
- `accounts_file`: archivo absoluto 0600, una dirección por línea, permite comentarios
  iniciados con # y líneas vacías; exige que todas existan en el respaldo.
- `account_ids`: lista de IDs de ocho dígitos, por ejemplo `["00000001"]`.

Dejar los otros dos criterios en null. No se restaura todo implícitamente. Para
inspect sin selector se inspecciona el inventario completo, sujeto al límite.
No editar índices del respaldo para filtrar cuentas: rompe su integridad.

El JSON usa los nombres internos con guion bajo; la CLI los presenta con guiones.
Solo acepta claves conocidas y tipos correctos. CLI explícita sustituye al JSON;
los booleanos se desactivan editando el JSON. No guardar contraseñas ni hashes en
este archivo. Contiene alcance y autorización operativa; protegerlo con 0600.

`checkpoint_id`, `approver` y `window_id` son obligatorios para restore/resume.
Identifican un checkpoint realmente creado y revisado, responsable y ventana. El
programa registra esos valores pero no consulta el hipervisor ni valida que exista
un snapshot. El ejemplo tiene null para impedir ejecutar por accidente.

## 4. Inspeccionar y planificar

```bash
JOB=/opt/backup_tools/config/restore-cuentas-v2/laboratorio.json
python3 "$CLI" inspect --config "$JOB"
python3 "$CLI" plan --config "$JOB"
```

inspect es local: verifica MANIFEST, RUN_STATUS, índices, checksums y cobertura de
los archivos usados; informa cantidades por componente. No consulta Zimbra.
plan también consulta destino, COS y dominios; usa una consulta gaa por dominio
en vez de repetir las dependencias por cuenta. Consulta listas del alcance.
No crea ni modifica objetos. Cada plan genera una corrida con plan.json y reportes.
No equivale a garantizar que todas las escrituras futuras sean aceptadas por Zimbra.

Revisar plan.json, cobertura.csv y conflictos. Acciones: create, apply, skip, none,
blocked y deferred. deferred identifica una credencial de origen no capturada;
no autoriza habilitar esa cuenta. Las acciones son por cuenta/componente/lista, por lo que su suma no es el
número de cuentas. Firmas/identidades defectuosas se marcan blocked; restore puede
crear la cuenta básica y dejar la etapa afectada pendiente y la cuenta locked.

`restore --dry-run` equivale a plan. No exige identificadores operativos, ni aplica
hashes, atributos o estados. No reutiliza planes ni SHA de 1.x. En 2.0.10 no existen
`--approved-plan` ni confirmaciones RESTAURAR: restore genera y registra su propio
plan y vuelve a comprobar cada objeto antes de escribir. El plan previo sirve para
revisión; no es un plan firmado/aprobado que restore ejecute literalmente.

## 5. Primera prueba y ejecución desatendida

Preparar primero un JSON con `account_ids: ["00000001"]`, domain/accounts_file null,
components `accounts,aliases,signatures,identities`, COS explícita y final_state
locked. Usar una cuenta ausente en destino: una cuenta parcial de 1.x se omite por
seguridad; no se adopta automáticamente. No borrarla para forzar esta prueba.

Para ejecutar, establecer los tres identificadores operativos reales en el JSON.
El comando de mutación es explícito y no pide entradas durante la corrida:

```bash
python3 "$CLI" restore --config "$JOB"
```

Puede ejecutarse en tmux o mediante un servicio/programador supervisado. No precisa
stdin, --yes, --silent ni pegar una cadena después de las validaciones. La consola
muestra log, run_id, SHA del plan, acciones y progreso por ID. Guardar el run_id.
No iniciar dos ejecuciones V2 simultáneamente: comparten bloqueo exclusivo fijo
`/opt/backup_tools/trabajo/restore/cuentas/.restore-v2.lock`, aun con work_root distinto.
Este bloqueo no coordina scripts 1.x, administradores ni otras herramientas: evitar
trabajos concurrentes sobre los mismos objetos.

Después del piloto, usar una configuración nueva con domain o accounts_file para
la ola siguiente; revisar plan y ejecutar restore. No ampliar el alcance de una
corrida existente usando resume.

## 6. Contraseñas y estados

Siempre crea con contraseña temporal aleatoria por CSPRNG que satisface los mínimos
de la COS destino y con estado locked. La contraseña no es fija, no se imprime, no
se escribe en archivos ni se pasa en argumentos del proceso. Si no se importan
hashes, queda una contraseña desconocida y la cuenta activa de origen sigue locked.
El posterior establecimiento de credenciales corresponde a un proceso autorizado.

Esquemas admitidos: SSHA, SHA, SSHA256, SHA256 y, desde 2.0.3, SSHA512. Para SSHA512
se valida base64 canónico con digest de 64 bytes y sal no vacía. El valor original
se transmite intacto; no se convierte a otro algoritmo ni se recalcula sin conocer
la contraseña. Las representaciones LDIF codificadas u otros esquemas no se habilitan
implícitamente. No publicar archivos sensibles para diagnosticar su formato.

Desde 2.0.4 el generador evita que la contraseña temporal contenga el localpart de
la cuenta, sin distinguir mayúsculas. Puede generar hasta 64 candidatos localmente
antes de fallar sin escribir; mantiene CSPRNG y todas las categorías/longitudes.
Consulta también zimbraFeatureAllowUsernameInPassword y zimbraPasswordBlockCommonEnabled.
No cambia esos controles ni replica el filtro de contraseñas comunes del servidor.

Si ca responde INVALID_PASSWORD con motivo reconocido de usuario incluido o
contraseña común, realiza hasta 3 intentos totales con secretos nuevos. Entre ellos
exige que ga confirme que la cuenta sigue ausente. Cuenta presente/ambigua o error
de consulta detiene la repetición. No reintenta por longitud, categorías, regex,
timeout ni causa desconocida. Eventos password_rechazada/creacion_password_rechazada
registran códigos fijos como PASSWORD_CONTIENE_USUARIO/PASSWORD_COMUN_RECHAZADA;
creacion_reintento registra número de intento. Nunca se registra el secreto ni la
respuesta cruda. El código de conflicto sigue siendo account.INVALID_PASSWORD;
consultar el motivo en el log. No modificar la COS para forzar la restauración.

Importar credenciales requiere `restore_password_hashes: true`; si el respaldo
declara hashes en claro también `accept_plaintext_password_hash_risk: true`. El hash
se toma del archivo sensible V3, se aplica por pipe y se compara mediante una lectura
privada en memoria antes de completar la etapa. No comprueba la contraseña original
ni demuestra que su fortaleza satisfaga las políticas actuales. No habilitar trazas.

Desde 2.0.10 se distingue ausencia de userPassword de formato inválido. Si el archivo
sensible existe, es íntegro/privado y tiene un objeto attrs válido pero sin ese
atributo o con valor vacío, registra HASH_ORIGEN_AUSENTE y continúa las demás
etapas/cuentas sin consumir stop-after-errors. El plan lo presenta como deferred.
La cuenta queda credential_pending, con hash y etapa final pendientes: nunca complete.
Active/locked/lockout quedan locked; closed/pending/maintenance conservan su estado
restrictivo al terminar la pasada. No se activa con el secreto temporal ni se
asigna una contraseña conocida. Otras cuentas con hash/etapas verificados pueden
finalizar según --final-state source cuando las listas estén correctas.

La corrida mantiene retorno 2 mientras existan esas credenciales pendientes. Revisar
credenciales-pendientes.csv, cuentas.csv y conflictos.csv. Posible autenticación
externa o cuenta técnica requiere análisis independiente; no se infiere del vacío.
Un password nuevo gestionado fuera del restaurador no equivale a recuperar el hash
del respaldo y no elimina automáticamente este pendiente. No editar backup/SHA ni
journal para simular que se recuperó. Fichero ausente/corrupto, valores duplicados,
LDIF opaco y hashes malformados siguen siendo errores. Una cuenta pendiente activada
externamente se detecta y se detiene sin sobrescribirla.

`final_state: locked` es el valor predeterminado: conserva active de origen bloqueada.
`final_state: source` permite habilitar una cuenta active de origen solo con hash
restaurado/verificado y todas sus etapas completas; requiere opt-in de hashes. Los
estados locked, closed, pending y maintenance del origen se conservan con cualquiera
de las dos opciones. No se desbloquea una cuenta locked por importar su hash.
El estado válido lockout del origen se reconoce y se registra como tal. En destino
se transforma en locked con ambas políticas, incluso con hash importado: así el
bloqueo no caduca automáticamente. No se copian contadores ni temporizadores de
intentos fallidos. Una habilitación posterior requiere una decisión administrativa
independiente. Los estados desconocidos siguen siendo errores de validación.
Un pendiente de listas impide la pasada final de habilitación de toda la selección;
los fallos de componentes mantienen locked la cuenta afectada. Corregir y resume.

## 7. Atributos y componentes

| Grupo | Campos o comportamiento |
|---|---|
| Identidad básica | Dirección del inventario; givenName, sn, displayName |
| Control de creación | zimbraCOSId y zimbraMailHost del destino; zimbraAccountStatus locked |
| Estado final | zimbraAccountStatus según reglas anteriores |
| Credencial opcional | userPassword desde hash sensible, nunca desde account.attrs |
| Cuota opcional | zimbraMailQuota con restore_account_quotas; por defecto hereda COS |
| Alias | zimbraMailAlias mediante aaa, solo libres y en dominios seleccionados |
| Firmas | zimbraSignatureName; texto zimbraPrefMailSignature y HTML zimbraPrefMailSignatureHTML |
| Referencias de firma | zimbraPrefDefaultSignatureId, zimbraPrefForwardReplySignatureId traducidos a UUID nuevo |
| Identidades | Nombre; zimbraPrefFromDisplay, zimbraPrefFromAddress, zimbraPrefReplyToEnabled, zimbraPrefReplyToAddress, zimbraPrefReplyToDisplay y referencias de firma |
| Filtros opcionales | zimbraMailSieveScript, zimbraMailOutgoingSieveScript |
| Listas estáticas | Dirección, displayName, description, zimbraMailStatus, alias y miembros de .members |

Los UUID internos del origen no se reutilizan como UUID de cuentas, firmas o listas
destino. Las referencias entre firmas/identidades se traducen. From/reply-to deben
ser dirección principal o alias de la propia cuenta. La identidad DEFAULT puede
actualizarse en una cuenta creada por esta corrida; otras identidades ya existentes
diferentes quedan en conflicto. No se recuperan derechos sendAs/sendOnBehalfOf.

Excepción de preferencias desde 2.0.5: `11111111-1111-1111-1111-111111111111` es el
marcador oficial SIG_ID_NONE (sin firma). Se conserva literalmente en preferencias
de firma predeterminada y respuestas/reenvíos, tanto de cuenta como de identidad.
No se busca ni crea un objeto con ese ID ni se añade un mapa ficticio para él.
Ejemplo: firma real para mensajes nuevos y replyNONE significa que las respuestas
deben seguir sin firma. No se sustituye por la firma predeterminada ni se borra una
firma real. Otros IDs sin correspondencia siguen fallando; el ID reservado como
objeto de firma real se rechaza. No modificar backups ni cuentas manualmente.

components predeterminado: `accounts,aliases,signatures,identities,lists`. accounts
es obligatorio. identities incorpora aliases y signatures como dependencias.
Para solo lo básico elegir `accounts`; hashes y cuotas se configuran aparte.
Para incluir filtros elegir `accounts,aliases,signatures,identities,lists,filters`.
Los filtros pueden descartar o reenviar mensajes: revisar sus acciones antes de
incluirlos. Se preservan saltos, líneas vacías, comentarios y contenido texto/HTML
sin split por líneas ni shell. Las ambigüedades del export humano V3 no se adivinan;
se informa el pendiente y se conserva el original. Consultar CONTRATO-DATOS.md.

Desde 2.0.2 se interpreta el pie members que imprime gdl después de sus atributos,
tanto en el respaldo como en las consultas de destino. No es un atributo defectuoso:
es una sección separada de direcciones. Se contrasta con .members y con los atributos
zimbraMailForwardingAddress cuando están presentes. Si difieren se detiene la lectura
con LISTA_MEMBERS_ARCHIVO_DIFIERE o LISTA_MEMBERS_ATRIBUTOS_DIFIEREN, sin editar el backup.

Las listas del dominio completo incluyen las de ese dominio; por grupo de cuentas
solo se seleccionan listas cuyo .members intersecta el grupo. Una lista fuera de
los dominios seleccionados, dinámica, anidada o con zimbraACE requiere revisión.
Las listas anidadas reconocibles en el inventario se bloquean antes de crear contenedores.
Miembros fuera de la selección se rechazan salvo `allow_external_list_members: true`;
esa opción permite direcciones externas, no autoriza editar sus cuentas. Las listas
preexistentes nunca se modifican; se comprueba si contienen los miembros/alias
esperados. Si les faltan, la restauración queda incompleta. No se importan sus ACL.

## 8. Cuentas existentes y resume

`existing_policy: skip` es la única política. Una cuenta preexistente se deja sin
cambios, incluidos estado, contraseña y personalizaciones. Las cuentas parciales
creadas por 1.x son preexistentes para 2.0.10. No existe overwrite, force ni adopción.

resume admite journals de corridas restore 2.0.2, 2.0.3, 2.0.4, 2.0.5, 2.0.6, 2.0.7, 2.0.8, 2.0.9 y 2.0.10, cuya configuración,
respaldo, selección, plan, host/build y COS deben seguir coincidiendo. Verifica UUID
antes de tocar cada objeto propio. Omite etapas completas según el journal privado;
verify realiza la revisión exhaustiva de cambios externos sin sobrescribirlos. Si ca creó pero no devolvió un UUID verificable, registra creación
ambigua y exige conciliación, evitando apropiarse de una cuenta ajena.

No reanuda corridas 1.x, 2.0.0 ni 2.0.1. Compatibilidad desde 2.0.2/2.0.3/2.0.4/2.0.5/2.0.6/2.0.7/2.0.8
acotada al contrato V2 con credenciales/identidades pendientes y reanudación eficiente; no relaja schema,
huellas ni propiedad. Una ausencia no marca el hash hecho ni cambia el plan previo.
Conserva version de creación del manifiesto y registra last_engine_version=2.0.10;
los eventos indican el motor actual. No editar version/plan/journal para reanudar.
Una inspección no crea cuentas. Una corrida 2.0.2 que falló en HASH_NO_SOPORTADO se
retoma con resume 2.0.10, sin plan nuevo ni flags de política adicionales. No iniciar
un nuevo restore, pues omitiría los objetos parciales de otra corrida.

```bash
RUN_ID='copiar_aqui_los_24_hexadecimales_de_la_corrida_restore'
python3 "$CLI" verify --run-id "$RUN_ID"
python3 "$CLI" resume --run-id "$RUN_ID"
python3 "$CLI" report --run-id "$RUN_ID"
```

El marcador RUN_ID no es un ID válido: sustituirlo. Si se utilizó otro work_root,
agregar el mismo `--work-root /ruta/absoluta/privada` a esos comandos. No acepta
--config ni cambios de alcance/política al reanudar. No usar run_id de plan. Un
nuevo restore crea otra corrida y omite las cuentas que ya existan, por lo que no
sustituye a resume para terminar etapas. No editar ni truncar journal.jsonl.

verify consulta sin modificar Zimbra ni el journal; escribe logs, resultado de
verificación y reportes. Comprueba credencial si era parte del trabajo, atributos,
personalizaciones, listas y estado final de objetos propios. report es local:
regenera tablas del estado registrado, sin consultas de servidor. No ejecutar
report mientras resume escribe la misma corrida. No equivale a verificar destino.

## 9. Parámetros

| Parámetro CLI | Predeterminado y propósito |
|---|---|
| --config | JSON privado; opcional si se expresa el trabajo completo por CLI |
| --backup-dir | Raíz V3 absoluta requerida salvo audit-cos y recuperación de corrida |
| --domain / --accounts-file / --account-id | Un solo criterio; --account-id repetible de ocho dígitos |
| --cos | COS destino existente, obligatoria para plan/restore/audit-cos |
| --mailhost | Nodo mailbox; predeterminado zmhostname validado con gs |
| --expected-host | Host esperado, control adicional recomendado |
| --components | accounts,aliases,signatures,identities,lists |
| --restore-password-hashes | Desactivado; importar y verificar hash |
| --accept-plaintext-password-hash-risk | Desactivado; requisito adicional si hashes en claro |
| --restore-account-quotas | Desactivado; importar cuotas de cuenta |
| --allow-external-list-members | Desactivado; permitir miembros fuera de selección |
| --existing-policy | Solo skip |
| --final-state | locked; alternativa source con hash verificado |
| --max-accounts | 1000; límite de selección completa, máximo 10000 |
| --max-lists | 100; máximo 10000 |
| --stop-after-errors | 3; umbral de cuentas fallidas; errores sistémicos detienen inmediatamente |
| --command-timeout | 120 segundos por proceso, rango 10..600 |
| --checkpoint-id / --approver / --window-id | Obligatorios para aplicar; sin preguntas interactivas |
| --work-root | /opt/backup_tools/trabajo/restore/cuentas |
| --log-dir | /opt/backup_tools/logs/restore |
| --report-dir | /opt/backup_tools/informes/restore/cuentas |
| --run-id | Corrida restore 2.0.2 a 2.0.10, para resume/verify/report |
| --dry-run | En restore genera plan sin cambios; no se admite en resume |
| --version / --help | Versión y ayuda |

No hay --max-changes. max-accounts rechaza una selección excesiva; no procesa las
primeras N ni permite truncar el plan silenciosamente. Para lotes usar archivo o IDs.
stop-after-errors cuenta fallos de cuenta, no cada comando; listas se reportan por
objeto. Excepción acotada desde 2.0.4: hasta 3 ca por rechazo de usuario/contraseña común,
solo con ausencia verificada entre intentos. Los otros comandos no se repiten
automáticamente. Tras fallos restantes usar resume después de revisar el motivo.

## 10. Archivos y reportes

| Ubicación | Contenido |
|---|---|
| work_root/runs/RUN_ID/run-manifest.json | Alcance, destino, versiones, autorización, referencias y huellas |
| work_root/runs/RUN_ID/plan.json | Acciones normalizadas sin contenido de cuenta |
| work_root/runs/RUN_ID/journal.jsonl | Etapas, UUID, mapas de firma, estados y códigos de error |
| log_dir/restore-cuentas-FECHA-ID.jsonl | Eventos UTC, etapa, operación, ID, duración y retorno |
| report_dir/RUN_ID/resumen.md | Resultado, omitidos, pendientes y límites |
| cuentas.csv | ID, estado, COS, UUID y código |
| etapas.csv | Etapas históricas completed/pending del journal |
| listas.csv | ID/UUID, estado y conteos esperados/reales de miembros |
| conflictos.csv | Códigos de conflicto/fallo, incluidos detectados por verify |
| identidades-pendientes.csv | Identidades diferidas por ordinal/campo/código, sin direcciones |
| credenciales-pendientes.csv | ID, estado y acción de revisión por userPassword ausente; sin direcciones ni secretos |
| cobertura.csv | Cantidad de alias, firmas, identidades, filtros por ID |
| seguridad-cos.md | Hallazgos y recomendaciones sin aplicar cambios |
| run-manifest.json en reportes | Copia informativa; la autoritativa permanece en trabajo |

El plan y los reportes especializados conservan sus esquemas; el nuevo consolidado
y los eventos de cuenta incluyen email autorizado. Nunca incluyen hashes, claves,
firmas, filtros ni respuestas crudas.
El manifiesto sí contiene metadatos privados del trabajo, como dominio, host, rutas y
responsable. Proteger todo con 0700/0600; no adjuntar estos archivos sin sanitizar.
La consola muestra IDs. Las firmas/filtros se pasan como datos completos a zmprov,
por lo que procesos del sistema con privilegios podrían inspeccionar argumentos;
contraseñas/hashes usan pipe y quedan fuera de argv. No activar shell tracing.

Límites: reserva mínima 64 MiB antes de escrituras/mutaciones; JSON hasta 32 MiB,
config y selección 1 MiB, attrs/componentes/miembros 8 MiB, journal 64 MiB, log de
eventos 16 MiB. Respuesta de proceso se comprueba contra 32 MiB después de captura;
no es un límite duro de memoria. Argumentos individuales 100000 bytes, batch sensible
16000 bytes. Relay interior tiene timeout exterior menos 5 segundos.
No elimina evidencia ni aplica retención automáticamente. Definir retención y
almacenamiento cifrado externo para respaldos/evidencias según el proyecto.

## 11. Auditoría y códigos de salida

```bash
python3 "$CLI" audit-cos --cos migracion-laboratorio \
  --log-dir /opt/backup_tools/logs/restore \
  --report-dir /opt/backup_tools/informes/restore/cuentas
```

Solo lectura. Informa longitud mínima menor de 12, reglas personalizadas, bloqueo
por intentos no confirmado, COS posiblemente compartida y limitación de evaluar
contraseñas importadas. Es una revisión acotada, no certifica seguridad completa.

Códigos: 0 proceso completo sin novedades o plan sin bloqueos/deferred; 2 novedades o alcance incompleto,
pendientes o deriva; 1 fallo de entrada, integridad, dependencia o error sistémico;
130 interrupción por teclado; argparse devuelve 2 ante argumentos inválidos. Un
resultado 0 con cuentas skip no significa que estas se hayan restaurado. Ver
resumen/cuentas/listas y ejecutar verify, autenticación y pruebas de correo aparte.

## 12. Fallos y recuperación

- DIRECTORIO_REQUIERE_0700/ARCHIVO_REQUIERE_0600: revisar propietario/permisos de esa
  ruta; no cambiar permisos recursivamente sobre otros componentes.
- account.INVALID_PASSWORD: revisar política COS destino y generador; no relajar
  la COS default compartida. Política personalizada exige revisión explícita.
- service.INVALID_REQUEST: código conservado por etapa, sin respuesta cruda. Revisar
  el atributo/componente en laboratorio; no volver a importar todos los atributos.
- ATRIBUTOS_ORIGEN_NO_INTERPRETABLES de una versión anterior con línea members en
  listas: instalar el release completo 2.0.10 y repetir plan. No borrar ese pie.
- HASH_NO_SOPORTADO en 2.0.2 con esquema SSHA512 confirmado: instalar 2.0.10 completo
  y usar resume con el run_id original. Mantener backup y hash originales intactos.
  No pegar hashes en consola, cambiar manifiestos ni debilitar validadores/permisos.
- HASH_ORIGEN_AUSENTE: no hay credencial exportada para importar. Mantener cuenta
  restringida, continuar otras y revisar el mecanismo de autenticación por separado.
  Repetir resume no recupera un hash inexistente y verify devuelve 2 mientras persista.
- REFERENCIA_FIRMA_SIN_MAPEO con el UUID reservado 11111111-1111-1111-1111-111111111111:
  instalar 2.0.10 completo y resume de la misma corrida. Es sin firma, no un objeto
  perdido. Para otro ID desconocido, conservar el pendiente y revisar evidencia.
- MIEMBRO_FUERA_SELECCION: una lista contiene direcciones no seleccionadas, incluidos
  miembros externos. Para conservarlos, incluir --allow-external-list-members en
  plan y restore tras revisar el alcance; no concede permisos sobre sus cuentas.
- TIMEOUT_ZIMBRA/servicio inaccesible: se termina el grupo de procesos; preservar
  journal, verificar estado y usar resume. Timeout no prueba ausencia de cambios.
- UUID_PROPIEDAD_CAMBIO/COS_CUENTA_CAMBIO: detener y conciliar cambios externos.
- CREACION_AMBIGUA: no adoptar/borrar automáticamente. Conciliar con checkpoint,
  evidencia de creación y estado de directorio; no falsificar un journal.
- JOURNAL_AUSENTE/CORRUPTO, respaldo/plan modificado o build distinta: no reanudar
  sobre evidencia alterada. Recuperar la evidencia íntegra y revisar el cambio.
- Falta de espacio: detener y ampliar/liberar espacio mediante procedimiento
  independiente; no borrar evidencia de restore para forzar la continuación.

Rollback: no incluye borrado automático. Conservar cuentas creadas locked y sus
UUID; suspender el trabajo y conciliar objetos nuevos con el journal antes de
cualquier reversión manual autorizada. Una cuenta preexistente no debe eliminarse.
El checkpoint debe disponer de procedimiento probado; restaurar un snapshot global
en servidor compartido también revierte otros dominios, por lo que requiere su
propia ventana y evaluación de impacto. Restaurar solo el programa 1.x no revierte
los objetos ya creados por 2.0.10. Consultar DISENO.md y VALIDACION.md.

## 13. Aceptación y fuentes

Antes de ampliar del piloto: verify sin pendientes, hash/estado correctos, firma
texto/HTML y referencias de identidad visibles, alias correcto, miembros/alias de
listas correctos, filtros revisados si seleccionados. Probar autenticación autorizada
y envío/recepción en laboratorio y confirmar que dominios ajenos no cambiaron.
No declarar producción basándose solo en exit 0 o en las pruebas simuladas.

Fuentes primarias consultadas el 2026-10-28, sujetas a la build concreta del destino:

- https://github.com/Zimbra/adminguide/blob/develop/cmdlineutils.adoc
- https://raw.githubusercontent.com/Zimbra/zm-mailbox/develop/store/src/java/com/zimbra/cs/account/ProvUtil.java
- https://wiki.zimbra.com/wiki/Steps_to_get_all_signature_list_of_a_user_and_steps_to_delete_signature
- https://zimbra.github.io/documentation/zimbra-10/config-guide.html

Las ramas develop documentan el contrato revisado, no certifican la build instalada.
Fuentes locales: backup-cuentas 3.1.1, restore-mensajes 1.6.1 y procedencia del lector
en PROCEDENCIA.md. CONCEPTOS-CUENTAS-USUARIOS-ZIMBRA.md acompaña esta entrega.
