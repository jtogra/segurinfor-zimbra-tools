# Guía completa de uso — restauración de configuración y cuentas 1.0.13

Actualización: 2026-10-28. Candidato independiente. Fuente de referencia: motor
restaurar_configuracion_cuentas_zimbra10.py 1.0.13 de este mismo directorio.
Esta guía se entrega íntegra con cada versión, aunque se duplique.

## 1. Objetivo y límites
Recuperar configuración lógica y cuentas desde un árbol BackupCuentasZimbra V3,
con plan, checkpoint, confirmación, logs y conciliación. No recupera mensajes,
blobs ni índices. No acepta account-bundle-v1 de mensajes. No restaura privilegios
administrativos automáticamente ni sobrescribe cuentas existentes (skip).

No hay filtros por dominio, lista de cuentas ni grupos. Cada ámbito procesa su
inventario completo. --max-changes no selecciona una cuenta ni divide en lotes.
No hay comandos verify, reconcile, precheck o rollback: esas etapas son operativas.
No editar el respaldo ni el JSON del plan para inventar una selección parcial.

## 2. Entradas, salidas y compatibilidad
Entradas: árbol V3 completo extraído bajo custodia, índices, manifest, checksums,
atributos, topología/mapeo, decisión de contraseñas y destino autorizado.
El archivo comprimido debe haberse verificado y extraído de forma segura; el motor
no es un extractor ni descifrador. Hashes del manifest no prueban autenticidad.

Objetivo heredado: origen OSE 8.8.x V3 → destino FOSS/OSE 10.x, sobre Ubuntu.
Python 3.8+; el motor confirma 10.x y edición FOSS/OSE. No valida por sí solo toda
la matriz Ubuntu/build/patch ni equivalencia de atributos. No es restauración hacia
8.8 ni Network Edition. Registrar Ubuntu, arquitectura, build/patch exactos,
roles, servicios, DNS, topología, espacio e inodos antes de usarlo.
Origen comunicado: 8.8.15 P45/Ubuntu 20. No inferir de ahí la versión destino.

Salidas: planes JSON y SHA-256; objetos creados/omitidos/pendientes; journal JSONL
para conciliación y eventos JSONL de ejecución. Todo con acceso restringido.
Los planes contienen hostname y mapas: conservarlos privados, no publicarlos.

## 3. Estado de validación
1.0.7 completó inspect y ambos planes con el respaldo real comunicado de N
cuentas. No demuestra una restauración ni todos los subcomponentes recuperables.
1.0.13 conserva firmas/Sieve y eventos, y permite hasta tres intentos de confirmación. Validación local:
pruebas de regresión y confirmación descritas en VALIDACION.md; sin restore real en Zimbra. Consultar
VALIDACION.md conservado aquí. Validar el candidato en un destino de laboratorio
representativo antes de autorizar producción. No declararlo listo para producción.

## 4. Flujo y responsabilidades
1. Descubrir origen/destino y revisar autorización, datos y capacidad.
2. Instalar candidato paralelo; comprobar hash, versión y documentación.
3. inspect y diagnóstico de atributos: solo lectura.
4. Plan configuration; revisar cada create/modify/manual/skip.
5. Preparar dependencias: aplicar solo configuración revisada o prepararlas mediante
   un procedimiento independiente autorizado. Verificar dominio, COS y listas.
6. Generar plan accounts nuevo después de cualquier cambio de dependencias.
7. Resolver blocked y decidir hashes. Revisar permisos, atributos omitidos y filtros.
8. Checkpoint consistente y recuperable, ventana, aprobador y prueba de rollback.
9. Ejecutar plan aprobado con límites; observar eventos y journal.
10. Verificar cuentas, autenticación, firmas, filtros, alias, COS y correo; conciliar
    manual/partial/failed/blocked/skip. Recuperar checkpoint si se activa rollback.

El identificador --checkpoint-id es una declaración del operador: el código exige
un texto no vacío, pero no verifica en el hipervisor ni demuestra recuperabilidad.
No sustituye la evidencia y prueba de recuperación. Lo mismo aplica a ventana y
aprobador. Esta guía no autoriza ejecutar cambios en un servidor concreto.

## 5. Instalar y preparar rutas
El ZIP independiente no cambia el bundle rc3 ni su comando szt-restore-cuentas,
que sigue invocando 1.0.5. Extraer en una carpeta nueva privada, sin sobrescribir
releases. Ejemplo de carpeta final: /opt/backup_tools/candidatos/restore-cuentas-1.0.13.
Usar el ZIP cuya descripción diga guía completa. Verificar su checksum externo
con sha256sum -c NOMBRE_DEL_ZIP.zip.sha256 y los internos con sha256sum -c SHA256SUMS
estando dentro de la carpeta extraída. Confiar en el distribuidor/canal además del hash.
Todos los textos son UTF-8 sin BOM, LF, y el paquete comprueba esa condición.

Variables de ejemplo para una sesión Bash; sustituir la ruta del respaldo:

```bash
CLI='/opt/backup_tools/candidatos/restore-cuentas-1.0.13/restaurar_configuracion_cuentas_zimbra10.py'
BACKUP_DIR='/ruta/absoluta/al/respaldo-V3-extraido'
PLAN_DIR='/opt/backup_tools/informes/restore/cuentas'
WORK_ROOT='/opt/backup_tools/trabajo/restore/cuentas'
LOG_DIR='/opt/backup_tools/logs/restore'
python3 "$CLI" --version
```

Debe imprimir 1.0.13. No ejecutar entradas fuente del bundle como si estuvieran
instaladas; este candidato se invoca directamente con Python. Configuración real,
logs, checkpoints y evidencia sensible permanecen fuera de Git.

Los directorios deben ser específicos, sin enlaces y privados. Root para plan y
restore; zmprov se ejecuta como zimbra mediante runuser. inspect solo necesita
lectura y escritura en su carpeta de eventos; si es usuario sin privilegios,
indicar --log-dir con su propia ruta absoluta privada. No usar chmod -R ni abrir
permisos para resolver un error; revisar propietario/ancestros de la ruta concreta.
El log exige directorio final 0700, propietario operador, y archivo 0600.
El motor puede crear carpetas faltantes; no debe usarse para corregir un árbol
existente no revisado. No modifica permisos de directorios de eventos existentes.

## 6. Inspección y diagnóstico de atributos

```bash
sudo python3 "$CLI" inspect --backup-dir "$BACKUP_DIR" --log-dir "$LOG_DIR"
```

Revisar inventario, estado de componentes, checksums y advertencias de
logs/optional_warnings.tsv del respaldo bajo custodia. No ignorar advertencias:
clasificar qué no se capturó, su impacto y recuperación alternativa. La inspección
no parsea en profundidad todos los attrs. Un plan puede fallar después de inspect.

Diagnóstico sin conectar al destino, con el mismo motor confiable:

```bash
python3 - "$CLI" "$BACKUP_DIR" <<'PY'
from pathlib import Path
import runpy
import sys
motor = Path(sys.argv[1])
backup = Path(sys.argv[2])
if not motor.is_absolute() or not motor.is_file() or motor.is_symlink():
    sys.exit("Ruta de motor no válida.")
if not backup.is_absolute() or not backup.is_dir() or backup.is_symlink():
    sys.exit("Ruta de respaldo no válida.")
api = runpy.run_path(str(motor))
if api["SCRIPT_VERSION"] != "1.0.13":
    sys.exit("Se requiere 1.0.13.")
base = backup / "zimbra/accounts"
if not base.is_dir() or base.is_symlink():
    sys.exit("No hay un árbol de cuentas válido.")
files = sorted(base.glob("*/account.attrs"))
if not files:
    sys.exit("Sin archivos account.attrs.")
errors = 0
for path in files:
    try:
        if path.parent.is_symlink():
            raise api["RestoreError"]("Carpeta de cuenta enlazada no admitida.")
        api["attrs_for_single_object"](path)
    except api["RestoreError"] as exc:
        errors += 1
        print("ARCHIVO:", path)
        print("ERROR:", exc)
    except (OSError, UnicodeError):
        errors += 1
        print("ARCHIVO:", path)
        print("ERROR: lectura/UTF-8; revisar bajo custodia.")
print("Revisados: {}; errores: {}".format(len(files), errors))
sys.exit(1 if errors else 0)
PY
```

El diagnóstico no imprime atributos. Debe coincidir con el inventario (N en la
corrida comunicada), y no sustituye inspect. Conservar el original; no borrar
líneas de firmas o filtros. 1.0.13 admite firmas texto/HTML y zimbraMailSieveScript
multilínea, con límite 1 MiB UTF-8 por valor. PEM/base64 se omiten como antes.
El export humano es ambiguo si un texto imita un atributo o # name: revisión manual.
No valida sintaxis Sieve ni compatibilidad de extensiones del destino.

## 7. Generar planes

```bash
sudo python3 "$CLI" plan --backup-dir "$BACKUP_DIR" --scope configuration --plan-dir "$PLAN_DIR" --log-dir "$LOG_DIR"
sudo python3 "$CLI" plan --backup-dir "$BACKUP_DIR" --scope accounts --plan-dir "$PLAN_DIR" --log-dir "$LOG_DIR"
```

No modifican Zimbra, pero requieren root y consultan el destino. No guardar un plan
de cuentas como aprobación definitiva antes de resolver sus dependencias.
Configuración abarca global permitida, COS, dominios, recursos/listas y membresías
según inventario y políticas; no es copia íntegra de toda configuración del servidor.

Para respaldo multinodo, plan/menu requieren --mailhost-map /ruta/privada/mapa.tsv,
con origen<TAB>destino, una línea por servidor según contrato, sin encabezado.
No inventar destinos ni reutilizar UUID de COS de origen: verificar traducción por
nombre y topología. En nodo único el motor deriva el mapa; verificar el host elegido.
restore toma el mapa del plan, no acepta --mailhost-map.

menu --backup-dir "$BACKUP_DIR" --plan-dir "$PLAN_DIR" --log-dir "$LOG_DIR" permite
elegir ámbito y generar un plan, no restaurar. La forma abreviada --backup-dir
entra al menú. --help/-h y --version son informativos y no crean eventos.

## 8. Revisar resultados y dependencias
Resultados comunicados con 1.0.7:
configuration: create=3, manual=446, modify=1, skip=4.
accounts: blocked=2, create=293, manual=2, skip=4.
Las N cuentas son un conjunto de acciones create, skip y blocked. Las dos acciones manual son
adicionales de data-source, no otras dos cuentas. Confirmar en el JSON, no asumir
que todos los manual tienen igual impacto. Los 446 manual de configuración son
atributos/objetos no aplicados automáticamente: revisar requisito por requisito.

Asignar PLAN al archivo exacto emitido por la corrida que se revisará:

```bash
PLAN='/ruta/absoluta/al/restore-plan.json'
python3 - "$PLAN" <<'PY'
import json
import sys
from collections import Counter
from pathlib import Path
p = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
print("Ámbito:", p["scope"])
print("Hashes opt-in:", p.get("restore_password_hashes", False))
print("Resumen:", dict(Counter(a["action"] for a in p["actions"])))
print("Cambios contados:", sum(a["action"] in {"create", "modify", "apply"} for a in p["actions"]))
for a in p["actions"]:
    if a["action"] in {"blocked", "manual"}:
        print(a["kind"], a["id"], a["action"], a["reason"], sep=" | ")
PY
```

Los IDs/razones del JSON deben leerse bajo custodia; no publicar todo el archivo.
Resolver blocked: dominio inexistente o COS no traducible según reason. Identificar
cuenta mediante inventory/accounts-index.tsv solo localmente, sin publicar nombres.
Verificar dominio y COS reales. No editar el JSON para convertir blocked en skip.
El ejecutor no usa los blocked como una selección que excluye esas cuentas: recorre
el inventario y puede fallar al crearlas. Resolver dependencias antes de ejecutar.

Si se aplica configuración, revisar modificación global, exposición y efectos en
correo; obtener checkpoint antes de ese cambio. Revisar listas cuyos miembros aún
no existan y conciliar después de crear cuentas. Generar de nuevo el plan de cuentas
porque cambian las acciones y dependencias. No ejecutar ambos planes antiguos en
cadena: restore vuelve a comprobar destino y fingerprint de acciones.

## 9. Contraseñas y estado de cuenta: decisión obligatoria
Ruta A, sin --restore-password-hashes: crea cuentas con secreto aleatorio no
entregado y las deja locked, aun si el journal dice restored. Preparar un proceso
separado autorizado para reset seguro y habilitación; no usar contraseñas fijas.
No intentar autenticación ordinaria antes de provisionar acceso aprobado.

Ruta B, con hashes: generar un plan accounts nuevo con la opción explícita:

```bash
sudo python3 "$CLI" plan --backup-dir "$BACKUP_DIR" --scope accounts --plan-dir "$PLAN_DIR" --log-dir "$LOG_DIR" --restore-password-hashes
```

Debe existir material de hashes compatible. El motor acepta formatos acotados, no
cualquier hash. En restore repetir --restore-password-hashes y, si el respaldo los
contiene en texto claro como el comunicado, --accept-plaintext-password-hash-risk.
Ese opt-in no cifra el respaldo. Mantener datos cifrados bajo custodia fuera del
staging y staging restringido. La decisión cambia el plan y su número de acciones.
Sin errores y hash aplicado, la cuenta puede recuperar el estado de origen,
incluido active: puede empezar a recibir/aplicar reglas antes de verificación.
Realizar la primera prueba en laboratorio aislado; no prometer que todas quedan
bloqueadas al usar hashes. Revisar filtros que descartan/redirigen correo.

## 10. Checkpoint, laboratorio y aprobación
Preparar checkpoint consistente del destino según su arquitectura y producto de
backup/hipervisor, con alcance LDAP/configuración/cuentas/datos y dependencias.
No afirmar que un snapshot en caliente es consistente sin validarlo. Registrar
ID, hora UTC, alcance, responsable, prueba de recuperación, RPO/RTO y ubicación
protegida. No hay comando universal de snapshot incluido en este motor.

Verificar DNS, hora, servicios, puertos, espacio/inodos y acceso de rescate según
rol. Definir ventana, aprobador, responsable de rollback y criterios: errores,
cuentas parciales, pérdida de correo/acceso o fallo de validación. Mantener origen
conservado y evitar redirigir correo real antes de aprobar el cambio.

No existe piloto de una sola cuenta por --max-changes 1. Usar laboratorio aislado
con un inventario permitido coherente generado/validado por el productor o probar
el ámbito completo con snapshot. No fabricar un respaldo parcial editando índices.

--max-changes cuenta acciones create/modify/apply del plan, no todas las llamadas
zmprov ni alias/firmas/membresías de cada cuenta. Si el total excede el límite,
rechaza TODO antes de ejecutar; no procesa los primeros N. No es un límite duro de
mutaciones internas. Calcularlo desde el JSON y aprobarlo expresamente.
--stop-after-errors limita errores acumulados según fases; no es rollback automático.

## 11. Ejecutar restauración: plantilla condicionada
Usar solo después de resolver los puntos anteriores y autorizar la corrida.
Elegir scope configuration o accounts conforme al plan y preparar checkpoint para
el estado actual. No copiar el ejemplo con marcadores sin sustituirlos.

```bash
PLAN='/ruta/absoluta/al/plan-aprobado-de-1.0.13.json'
PLAN_SHA256='SHA256_REAL_APROBADO_DE_64_HEX'
CHECKPOINT_ID='IDENTIFICADOR_REAL_VERIFICADO'
APPROVER='APROBADOR_REAL'
WINDOW_ID='VENTANA_REAL'
MAX_CHANGES='TOTAL_REVISADO_DEL_PLAN'
JOURNAL='/opt/backup_tools/trabajo/restore/cuentas/journals/EJECUCION_NUEVA.jsonl'
sha256sum "$PLAN"
```

Comparar manualmente el hash real con el aprobado; no recalcularlo para aprobar
silenciosamente un archivo modificado. Preparar la carpeta privada del journal y
confirmar que el nombre nuevo no corresponde a otra corrida.
Ejemplo sin hashes, ámbito accounts:

```bash
sudo python3 "$CLI" restore --backup-dir "$BACKUP_DIR" --scope accounts \
  --approved-plan "$PLAN" --approved-plan-sha256 "$PLAN_SHA256" \
  --checkpoint-id "$CHECKPOINT_ID" --approver "$APPROVER" --window-id "$WINDOW_ID" \
  --work-root "$WORK_ROOT" --journal "$JOURNAL" --log-dir "$LOG_DIR" \
  --max-changes "$MAX_CHANGES" --stop-after-errors 1
```

Con hashes, el mismo comando debe usar el plan creado para hashes y añadir
--restore-password-hashes y --accept-plaintext-password-hash-risk cuando proceda.
Para configuración cambiar scope a configuration y usar SU plan/hash/límite/journal.

Antes de mutar, el motor comprueba versión/host destino, política skip, identidad
backup/manifest, ámbito, hashes, fingerprint de acciones y límite. Cambios de destino
pueden exigir replanificar. La comprobación no equivale a un bloqueo exclusivo:
coordinar que nadie haga cambios ni ejecute otro restore simultáneo.
Luego pide escribir exactamente RESTAURAR seguido de un espacio normal y el hash
aprobado. Hay hasta tres intentos en la misma corrida: una coincidencia basta y
los fallos anteriores no repiten la comprobación del inventario. Tras tres fallos
se cancela sin mutar Zimbra. EOF cancela inmediatamente; Ctrl+C interrumpe. No
hay timeout de input ni confirmación automática. No automatizar esa confirmación. No usar dos procesos de restore sobre el destino.

## 12. Logs, progreso y códigos de salida
Eventos: /opt/backup_tools/logs/restore/restore-cuentas-FECHA-RUNID.jsonl.
La ruta exacta aparece al iniciar. En otra sesión:

```bash
sudo tail -f /opt/backup_tools/logs/restore/NOMBRE_IMPRESO.jsonl
```

Muestra fases y cuenta N/total por ID en pantalla. JSONL incluye UTC, run_id, versión
motor, PID, fase, consulta permitida, duración y retorno; no args ni outputs.
cuenta_fin.status create/skip/blocked describe el PLAN, no un restore exitoso.
En restore, journal_estado refleja avances persistidos; consultar además el journal.
Eventos de espera distinguen menú y confirmación. Inicio de consulta sin fin puede
significar espera (timeout zmprov hasta 120 s), interrupción o fallo abrupto.
No concluir bloqueo por un silencio ni lanzar otra corrida sin revisar el proceso.

Archivo de eventos 0600, directorio 0700, sin symlinks; límite 16 MiB por corrida,
flush por evento y fsync al cerrar. Si falla la escritura, se detiene; preservar
log/journal y conciliar, porque una cuenta puede haber quedado parcial.
Sin retención/purga automática: definir capacidad, custodia y archivo de logs cerrados
con el responsable. No hay durabilidad absoluta ante corte eléctrico o SIGKILL.
El journal de reanudación no se mueve al directorio de eventos ni se elimina.

Códigos: 0 termina sin errores acumulados (no certifica integridad funcional ni
resuelve manual/omitidos); 1 error controlado; 2 restore incompleto; 130 interrupción
por teclado. argparse también usa 2 por argumentos incorrectos antes de operar:
interpretar el código junto con el mensaje, fase y journal.

## 13. Validación funcional y conciliación
Conservar exit code, planes/hashes, log, journal, checkpoint y decisiones manuales.
Contar cuentas creadas/omitidas/bloqueadas/parciales. No equiparar restored con active.
Comprobar COS traducida, estado esperado, cuota, atributos permitidos, alias,
identidades, firmas y pertenencia a listas. Revisar manual y atributos omitidos.
Las fuentes de datos externas no se restauran automáticamente; pueden requerir
configurar secretos por canal seguro y procedimiento independiente.

Límite actual de firmas: restore_signatures crea usando el primer atributo permitido;
si hay más, deja journal manual para completar. La firma clásica del archivo de
firmas no se aplica íntegramente por esa función; verificar tanto preferencias de
cuenta como firmas nombradas. Leerlas correctamente no prueba su restauración total.

Con cuentas autorizadas: probar autenticación según política, webmail y envío/
recepción interno/externo, entrega, cola, alias, firmas y filtros con mensajes
ficticios. Verificar carpetas destino de fileinto y extensiones Sieve compatibles.
No ejecutar scripts Sieve en el shell; sus reglas pueden descartar correo.
Validar membresías pendientes de listas después de crear cuentas mediante un
procedimiento revisado; no asumir que listas restauradas antes ya incluyen todo.
Los mensajes históricos requieren el motor de buzones y su propio runbook.

## 14. Interrupción, reejecución y rollback
El journal marca unidades restored; no garantiza reparación de unidades parciales.
Si se creó una cuenta y falló después, al reejecutar puede detectarse como existente
y omitirse: NO completa automáticamente todos los atributos/alias/firmas faltantes.
Tras modificar destino, el fingerprint del plan antiguo normalmente cambia y el
motor puede exigir un plan nuevo antes de considerar el journal. No prometer resume
transparente ni editar a mano estados para forzarlo.

Conservar evidencias, revisar cuenta por cuenta y preparar conciliación específica
con aprobación. No borrar cuentas ni journal para repetir. Si corresponde checkpoint,
restaurar mediante el procedimiento ya probado, validar servicios/datos/correo y
registrar impacto sobre cambios/correos posteriores al checkpoint. Volver a 1.0.7
solo revierte el programa, no el estado de Zimbra.

## 15. Referencia completa de opciones
Global: --version, --help/-h. Subcomandos de operación: inspect, plan, restore, menu.
Estos cuatro subcomandos: --backup-dir obligatorio; --log-dir predeterminado
/opt/backup_tools/logs/restore. --backup-dir requiere ruta absoluta del árbol V3.

plan: --scope configuration|accounts obligatorio; --plan-dir por defecto
/var/lib/zimbra-restore-v3/plans; --mailhost-map opcional salvo multinodo;
--restore-password-hashes opt-in. Recomendamos indicar PLAN_DIR del árbol aprobado.

menu: --plan-dir y --mailhost-map; el ámbito y hashes se eligen interactivamente.

restore: --scope, --approved-plan, --approved-plan-sha256, --checkpoint-id,
--approver, --window-id obligatorios. --work-root por defecto
/var/lib/zimbra-restore-v3; --journal opcional; --max-changes por defecto 10000;
--stop-after-errors por defecto 3; --restore-password-hashes y
--accept-plaintext-password-hash-risk opt-in. Indicar rutas aprobadas del proyecto
para no mezclar /var/lib con /opt/backup_tools accidentalmente. Si no se indica
journal, se genera en WORK_ROOT/journals con backup ID, scope y fecha.

## 16. Documentación autocontenida y siguiente bundle
Cada release conserva esta guía completa, README, change.log acumulado, diseño,
validación, pruebas y documentación fundamental aplicable. No sustituir el contenido
por enlaces a versiones anteriores. README duplica esta guía deliberadamente.
El constructor copia recursivamente el componente seleccionado: al seleccionar
1.0.13 se incluirán estas guías bajo libexec/restore-cuentas/1.0.13/.
La definición actual de rc3 sigue fijada a 1.0.5; no cambia por aparecer una carpeta
más reciente. Elegir explícitamente releases, actualizar dispatch/composición y
validar paquete/documentación cuando se prepare el bundle nuevo. No seleccionar
silenciosamente el último release ni modificar ZIP existentes como fuente.


## 17. Confirmación al reconectar tmux (nuevo en 1.0.13)
La reconexión por sí sola no invalida la confirmación. Input no tiene timeout.
Si hay texto pendiente, Ctrl+U suele limpiar la línea en el modo habitual del
terminal; escribir RESTAURAR, un espacio y pegar solo el hash. Si no coincide,
el programa muestra los intentos restantes y vuelve a preguntar, hasta tres.
Los logs incluyen espera_operador y confirmacion_aceptada/rechazada/cancelada,
current/total, nunca el texto recibido. Se permiten separadores horizontales acotados entre palabra/hash y envolturas
pareadas de pegado; no se eliminan caracteres insertados dentro del hash. Un acierto inicia restore:
no se exigen tres aprobaciones correctas. Después puede desconectarse de tmux
conservando el proceso y sus logs, según configuración de su terminal/servidor.
No se incorpora --resume ni modo desatendido; no se acelera la comprobación inicial.
No reemplazar el motor de un proceso activo: iniciar la versión nueva para usarla.


## 18. Prueba de terminal y corrección de confirmación (1.0.13)
El rechazo visualmente idéntico no permite identificar los bytes originales del
incidente. No se ha demostrado un fallo de tmux; no hay timeout de input.
Ahora se conserva el requisito RESTAURAR + hash completo, con tres intentos.
Se permiten espacios normales múltiples, tab, NBSP y narrow NBSP solo entre
palabra y hash; hexadecimal insensible a mayúsculas. Se retiran únicamente marcas
pareadas exactas de pegado bracketed paste al principio/final. Se rechazan controles
arbitrarios, caracteres invisibles dentro del hash y comandos/texto anexos.
Los rechazos indican reason_code: control_terminal, formato_o_caracter_no_admitido
o hash_distinto. El log no guarda la respuesta. No se ofrece --yes ni modo automático.

Probar ANTES del restore, desde la misma sesión tmux y con el hash aprobado:

```bash
CLI='/opt/backup_tools/candidatos/restore-cuentas-1.0.13/restaurar_configuracion_cuentas_zimbra10.py'
PLAN_SHA256='SHA256_REAL_DE_64_HEX'
python3 "$CLI" --version
python3 "$CLI" test-confirmation --approved-plan-sha256 "$PLAN_SHA256" --log-dir /opt/backup_tools/logs/restore
```

Este comando crea solo eventos y pide confirmación: no lee el respaldo, no consulta
Zimbra y nunca ejecuta restore. Una respuesta aceptada termina la prueba y no se
reutiliza como autorización de la restauración posterior. No requiere root si se
usa --log-dir con un directorio privado propio. EOF cancela, Ctrl+C interrumpe.
Los tres intentos no vuelven a consultar las N cuentas, pero reiniciar el proceso
sí repite las validaciones de restore. Conservar plan/hash/journal de la corrida
correspondiente; no editar datos ni journal para superar controles.

Las consultas y procesos de preflight ahora usan stdin cerrado (DEVNULL), para que
no lean teclas reservadas al operador. Órdenes con input explícito (como hashes)
conservan su PIPE. Se corrigió un riesgo de consumo de entrada, pero no se afirma
que fuera la causa comprobada del incidente. La prueba real en Ubuntu/tmux queda
pendiente; las pruebas locales incluyen el comando autónomo en un proceso Python.


## 19. Creación verificada y errores internos (nuevo en 1.0.13)
El dominio y la COS default de la primera cuenta fueron comprobados por el operador;
no se requiere restaurar configuración global para resolver esas dependencias.
El error original de creación no se conservó: esta versión no atribuye su causa a
contraseña, dominio ni COS sin evidencia. No modificar COS compartidas como prueba.

Las órdenes de creación/hash pasan por zmprov -l -f /dev/stdin y terminan con exit,
sin secretos en argv ni archivos temporales. Se evita edición/historial interactivo.
Se detecta ERROR en stdout/stderr aunque el proceso devuelva 0, además de usage,
comando desconocido y retorno no cero. Se publica código catalogado, no mensaje
crudo. Una respuesta con código no catalogado se identifica como
ZIMBRA_ERROR_NO_CATALOGADO, sin imprimir el texto potencialmente sensible.

Tras crear se ejecuta una lectura de estado/ID y se exige cuenta locked con UUID
verificable ANTES de sac, atributos o hash. Si falla, no se ejecutan esos pasos,
no se borra la cuenta y se preservan eventos/journal. Una respuesta vacía no prueba
creación exitosa. No hay reintentos automáticos de creación ni reparación de parciales.
El hash también debe superar interpretación de respuesta antes de marcarse aplicado.
Las consultas de existencia solo interpretan NO_SUCH_* esperado como ausencia;
fallos LDAP/conexión/permisos abortan en vez de convertirse en propuestas create.

Los logs incluyen etapa_cuenta, zimbra_error y cuenta_error con phase/object_id/
zimbra_code; journal failed incluye etapa y código. Consola muestra ID/etapa/código,
no cuenta, contraseña, hash ni stdout/stderr. Etapas: crear_cuenta,
verificar_creacion, asignar_cos, atributos_cuenta, hash_contrasena,
firmas_identidades_alias_membresias y estado_final. Revisar la última etapa del ID.
No se anuncia cuenta_inicio para la siguiente cuenta si ya se alcanzó el límite
--stop-after-errors. Código final 2 sigue significando restore incompleto.

Antes de reintentar en el laboratorio: conservar logs/journal anteriores, confirmar
por consulta que la cuenta fallida no exista o conciliar su estado si existe,
verificar checkpoint/ventana, apuntar CLI al nuevo motor y comprobar --version y
test-confirmation. Un plan anterior puede aceptarse si hash/política/destino/acciones
siguen coincidiendo; no editarlo ni recalcular su aprobación para saltar un cambio.
El inventario se valida de nuevo antes de restore. No cambiar parámetros globales
ni borrar objetos/journal para forzar la repetición. No ejecutar dos restores juntos.

Si vuelve a fallar, conservar la salida ID/etapa/código y últimas líneas del log.
Un código desconocido requerirá diagnóstico controlado adicional, no volcar secretos.
La prueba real de transporte /dev/stdin y postcondiciones debe hacerse en laboratorio;
la estación local solo simuló respuestas. El candidato no garantiza aún recuperación
completa del respaldo ni equivalencia de extensiones/atributos de la build real.


## 20. Pipe reabierto por Java: corrección 1.0.13
En el servidor se reprodujo java.io.FileNotFoundException /dev/stdin Permission
denied al pasar un pipe creado por root a zmprov ejecutado como zimbra. La versión
1.0.11 no debe usarse para repetir la creación por ese transporte. La sección 19
sobre batch se conserva como antecedente; 1.0.13 añade el relay descrito aquí.

Ahora root envía el payload a un pequeño relay Python fijo, ejecutado como zimbra;
ese relay crea un NUEVO pipe como zimbra y ejecuta zmprov -l -f /dev/stdin. No usa
shell, archivo de contraseñas ni datos sensibles en argv. Requiere /usr/bin/python3
accesible por zimbra. Python se ejecuta con -I para aislar variables de importación.
El relay permite hasta 16 KiB de entrada, timeout interior 110 s, exterior 120 s;
rechazos registran relay.PAYLOAD_INVALID/START_FAILED/TIMEOUT sin contenido.
Ante timeout o interrupción verificar procesos y estado antes de reintentar;
no hay atomicidad ni rollback automático ni garantía de matar todos los nietos.

PRIMERO validar transporte con una lectura, sin backup ni cambios:

```bash
CLI='/opt/backup_tools/releases/1.0.0-rc3/libexec/restore-cuentas/1.0.13/restaurar_configuracion_cuentas_zimbra10.py'
python3 "$CLI" --version
python3 "$CLI" test-batch-input --log-dir /opt/backup_tools/logs/restore
```

Este comando consulta únicamente gc default zimbraId por el NUEVO pipe y exige
un UUID de respuesta. Debe imprimir PIPE CORRECTO; no crea/restaura/modifica cuentas,
COS ni dominios. Si falla, conservar eventos/código y no volver a ejecutar restore.
Las rutas de ejemplo suponen que se instaló el candidato en esa carpeta; el comando
szt-restore-cuentas de rc3 no cambia automáticamente su motor.

Solo después, actualizar el script del piloto con la copia incluida en piloto/:
es la versión 1.0.1 de la herramienta individual y exige motor 1.0.13. La versión
anterior del piloto exige 1.0.11 y no debe reutilizarse sin actualizar el archivo.
Mantener checkpoint/ventana válidos y confirmar ausencia de cuenta antes de intentar
crear. Se conserva por defecto locked y sin hashes, selección fija 00000001,
plan individual y journal NUEVO separados. No repetir validaciones de N cuentas.
La carpeta piloto/ incluye la guía completa de esa herramienta y su script.

Sin pruebas Zimbra locales; el usuario debe validar test-batch-input en destino.
El error /dev/stdin explica 1.0.11 pero no demuestra retrospectivamente la causa
del falso éxito interactivo de 1.0.10. Aún hay que validar creación/atributos reales.


## 21. Contraseña temporal compatible con la COS (1.0.13)
El piloto devolvió account.INVALID_PASSWORD después de corregir el transporte.
El generador anterior de 64 caracteres no garantizaba categorías. La política
comunicada exige longitud 10..64, mayúscula/minúscula/número/puntuación >=1 y
MinDigitsOrPuncs=1. No se conoce el secreto previo ni qué condición falló entonces.

Ahora se consulta la COS efectiva del DESTINO y su UUID. Si hay COS explícita del
respaldo, se resuelve por nombre en destino. Si no hay, se consulta la default del
dominio; si no está declarada, se consulta default. No se usa el UUID origen como
si fuese el del destino. Se incluye zimbraCOSId destino en ca, con estado locked,
antes de asignaciones posteriores, sin alterar COS/dominio/global.

El generador garantiza al menos una mayúscula, minúscula, cifra y puntuación; respeta
los mínimos numéricos de COS, MinAlpha y MinDigitsOrPuncs y límites de longitud.
Objetivo de longitud 32, ajustado al máximo permitido y al mínimo/conteos requeridos;
límite operativo 256. Usa secrets/SystemRandom, sin contraseñas fijas ni reintentos
hasta que una aleatoria casualmente funcione. Puntuación segura para parseLine:
!@%+=_-. No contiene espacios, comillas o escapes. Se verifica localmente antes de ca.
La política observada permite producir 32 caracteres cumpliendo todas las clases.
No se imprimen ni registran contraseñas, contenido de políticas regex ni hashes.

Patrones no vacíos AllowedChars/AllowedPunctuationChars requieren revisión:
POLITICA_REGEX_REQUIERE_REVISION, sin crear cuenta. No ejecutar regex externos ni
traducir arbitrariamente reglas Java. Límites ambiguos, ausentes o incompatibles
fallan antes de crear, con código controlado. No hay bypass ni debilitamiento de
política; restricciones adicionales del servidor siguen siendo autoridad final.
La caché de políticas se limita a una corrida; coordinar ventana sin cambios de COS.

Primero probar política SIN crear cuentas ni leer el respaldo:

```bash
CLI='/opt/backup_tools/releases/1.0.0-rc3/libexec/restore-cuentas/1.0.13/restaurar_configuracion_cuentas_zimbra10.py'
python3 "$CLI" --version
python3 "$CLI" test-password-policy --cos default --log-dir /opt/backup_tools/logs/restore
```

Debe indicar POLÍTICA COMPATIBLE. Ese resultado comprueba la política numérica
soportada y el generador local, no prueba todavía que ca será aceptado por Zimbra.
Se conserva test-batch-input y test-confirmation como pruebas independientes.
Actualizar el piloto desde piloto/prueba_cuenta_00000001.py (herramienta 1.0.2).
Exige motor1.0.13. Mantener checkpoint real y cuenta ausente; --execute y confirmación
manual crean SOLO 00000001. Sin hashes por defecto, permanece locked. Conservar logs
y journal nuevos. No aplicar configuración global ni modificar default compartida.

Errores de política aparecen en etapa politica_contrasena; los de creación siguen
en crear_cuenta. Si INVALID_PASSWORD persiste no desactivar política: revisar
restricciones adicionales de la build. El hash original se restaura después y
no demuestra que su contraseña cumpla la nueva política; mantener esa decisión separada.
No imprime la contraseña para diagnóstico. No hay prueba real Ubuntu/Zimbra local.
