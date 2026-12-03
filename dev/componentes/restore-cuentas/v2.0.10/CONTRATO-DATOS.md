# Contrato de datos y almacenamiento — 2.0.9

Entrada: árbol V3 íntegro de backup-cuentas, sin modificarlo para seleccionar.
Estados origen admitidos: active, locked, lockout, closed, pending y maintenance.
lockout se registra sin alterarlo en origen; su estado destino es locked, sin
copiar temporizadores/contadores. Aplica también a final_state=source con hashes.
El lector verifica manifest/schema admitido, RUN_STATUS, checksums, rutas y los
inventarios. Además exige cobertura SHA256 para cada archivo realmente consumido.
Un índice con rutas relativas escapando de raíz o enlaces se rechaza. Los datos
externos nunca se evalúan como código, shell ni pickle. Solo biblioteca estándar.

## Archivos usados

```text
BACKUP/
  MANIFEST.json
  RUN_STATUS.tsv
  SHA256SUMS
  inventory/
    accounts-index.tsv
    domains-index.tsv
    distribution-lists-index.tsv
    servers-index.tsv
    calendar-resources-index.tsv  # cuando existe en el respaldo
  zimbra/
    accounts/00000001/
      account.attrs
      signatures.attrs
      identities.attrs
      data-sources.attrs          # requerido por contrato V3; no importado
      memberships.txt             # requerido por contrato V3; no importado
    sensitive/password-hashes/00000001.attrs  # solo si opt-in
    distribution-lists/00000001.attrs
    distribution-lists/00000001.members
  status/accounts/00000001.ok
```

Inventarios: ID de ocho dígitos y nombre/dirección separados por tabulador. Los
ejemplos y fixtures usan exclusivamente datos ficticios example.invalid. Datos de
contacto reales, credenciales y backups no pertenecen al repositorio ni al ZIP.

COS del respaldo ayuda a documentar el origen; no se copia su UUID ni se exige
restaurar configuración. El motor usa nombre e ID de COS comprobados en destino.
Fuentes de datos, memberships y otros archivos capturados V3 pueden estar presentes,
pero esta versión no importa fuentes externas ni delegaciones.

## Export attrs y multilínea

Excepción contextual gdl desde 2.0.2: los archivos de listas y las respuestas gdl
pueden terminar en línea vacía, marcador literal members y direcciones, una por
línea. El lector específico separa ese bloque, valida sus direcciones y contrasta
su conjunto con .members en el backup y zimbraMailForwardingAddress si aparece.
Una consulta filtrada de destino puede incluir el pie sin el atributo de miembros;
se recupera ese conjunto como miembros. No duplica ni ignora los miembros.
Sin pie se acepta el formato previo; si aparecen atributos de miembros se contrastan
igualmente con .members. Rechaza pies repetidos, líneas desconocidas y discrepancias.
El lector genérico de cuentas/firmas/hashes conserva su validación estricta.

Se lee formato humano zmprov `atributo: valor`, bloques `# name`, continuaciones
de firmas texto/HTML y Sieve entrante/saliente, líneas vacías y comentarios dentro
del valor. No basta filtrar líneas con dos puntos ni dividir el texto en comandos.
Valores LDIF/PEM/opacos codificados que el lector no pueda reconstruir se rechazan
si se necesitan. No descartar silenciosamente la segunda línea de una firma.

La representación humana puede ser ambigua: una línea del contenido idéntica a una
cabecera de atributo o marcador de objeto no siempre es distinguible. Ante errores
se deja el componente pendiente. Para garantía completa futura, el respaldo debe
guardar campos multilínea en representación estructurada inequívoca. No editar el
backup original para que pase: adquirir una nueva exportación documentada.

signatures.attrs e identities.attrs se procesan aparte de account.attrs. Si fallan
por formato, la identidad básica aún puede crearse; la fase solicitada queda fallida.
Ausencia de archivos requeridos o cobertura SHA es fallo de integridad, no un simple
componente opcional ausente. Un archivo vacío es un componente capturado sin objetos.

## Flujo y propiedad

Source normaliza en memoria → Runner planifica IDs/metadatos → Zimbra ejecuta
operaciones permitidas → lectura posterior verifica → State fsync persiste etapas →
reports publica archivos atómicos LF/0600. No hay copia temporal de hashes ni cuerpos
de firmas/filtros. El relay fijo como zimbra crea su propio pipe para zmprov batch;
evita el /dev/stdin root no legible que afectó versiones anteriores.

Journal almacena intención antes de crear y UUID obtenido de ca antes de la siguiente
lectura. Si no se obtiene UUID verificable y la cuenta existe, no la adopta. El
resume exige igualdad de UUID/COS, identidad de destino, backup y plan normalizado.
Las etapas completas se verifican de nuevo; deriva externa no se sobrescribe.
La integridad SHA detecta alteraciones accidentales; no es firma digital ni sustituye
la confianza en el operador root y en los directorios privados.

Desde 2.0.3 se admite SSHA512 en userPassword sin transformación, con base64 canónico,
digest de 64 bytes y sal no vacía. Se conserva al menos un esquema anterior admitido
y no se aceptan algoritmos desconocidos por simple coincidencia de un prefijo.
Puede retomar manifiestos 2.0.2/2.0.3/2.0.4/2.0.5/2.0.6/2.0.7 preservando version original y el plan íntegro;
last_engine_version registra el ejecutor nuevo. No es migración de schema ni
autoriza cambios de trabajo, respaldo, destino o UUID. No admite 2.0.0/2.0.1.

Desde2.0.4 evita coincidencia del usuario en el secreto temporal y clasifica solo la
línea ERROR INVALID_PASSWORD mediante lista de frases conocidas hacia códigos
fijos. No guarda valores de excepción ni respuestas. Hasta3 ca solo tras rechazo
usuario/común y ausencia confirmada entre intentos. UUID se reclama una sola vez
tras éxito verificable; resultados ambiguos no se adoptan. No hay contraseñas fijas.

Desde 2.0.5 reconoce ZmIdentity.SIG_ID_NONE, UUID 11111111-1111-1111-1111-111111111111,
solo como valor reservado de preferencias. Conserva el valor literal para cuenta
e identidad, separando sin firma de referencia ausente/huérfana. No lo incluye
como clave de una firma real ni acepta ese UUID como objeto de origen/destino.
Las preferencias normales siguen exigiendo un mapa verificado. El journal y los
UUID ya persistidos se reutilizan sin modificar el backup ni la selección.

2.0.9 distingue ausencia/vacío de userPassword en un objeto verificado frente a
hash inválido. Plan deferred; journal credential_missing=true y credential_pending,
sin hash/final en done. Reporte separado y resultado2. Conservar contención locked
para active/locked/lockout y restricciones closed/pending/maintenance, sin permitir
active por metadatos de journal. Cuenta ajena existente sigue skip sin cambios.
No introducir valor sustituto ni afirmar recuperación. Fichero ausente, cobertura
SHA faltante, valor duplicado o formato no soportado siguen siendo errores.

run-manifest schema: restore-cuentas-v2-run-1. plan schema:
restore-cuentas-v2-plan-1. La huella del plan usa JSON canónico normalizado del objeto,
no los bytes de la representación con indentación; `sha256sum plan.json` puede dar
otro valor. V2 no solicita pegar ese SHA. El SHA externo del ZIP sí es de sus bytes.

Configuración y selección quedan ligadas a cada corrida. No es compatible importar
planes ni journals 1.x. No cambiar un JSON/journal para convertir una corrida de plan
en restore. Nueva autorización/alcance requiere nuevo restore, y sus cuentas ya
existentes serán omitidas por la política única skip.

Persistente: estado bajo trabajo, eventos bajo logs/restore e informes bajo informes.
Temporal: publicación atómica mkstemp dentro de carpeta privada, eliminada solo por
esa operación; secretos viajan en memoria/pipe. Permisos 0700/0600, umask077; raíces
existentes inseguras o symlinks rechazados. No se garantiza borrado de memoria Python
ni se cifra por sí mismo el filesystem: usar almacenamiento protegido y cifrado.

Consumo acotado por tamaños/límites descritos en GUIA-DE-USO.md. No hay borrado ni
rotación automática de backups/evidencia. Antes de nuevas mutaciones se revisa espacio
de work_root; controlar también los volúmenes de logs, reportes y mailbox.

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

