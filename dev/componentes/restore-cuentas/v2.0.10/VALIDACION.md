# Validación 2.0.10

2026-11-11 UTC. Python 3.14.0 en Windows, sin servidor Zimbra real.
Suite final de 141 pruebas, 140 correctas y 1 omitida por requisito POSIX.
Compilación de módulos y entrada --version correctas. Las 7 pruebas nuevas cubren
el aviso exacto, variantes rechazadas, posición, contenido de firma, datos inválidos,
lectura Source con checksums y continuación del motor desde estado fallido.
Un primer intento de pruebas nuevas falló por temporales fuera de las rutas de
escritura del entorno. Se ubicaron los temporales de prueba dentro de tests/.
Una ejecución posterior presentó un fallo aislado de la prueba heredada
 test_resume_after_attribute_failure_continues_owned_accounts (retorno 1 frente a 2).
La reproducción aislada devolvió 2 y la repetición completa terminó correctamente.
No se ha identificado la causa del fallo transitorio. WSL devolvió acceso denegado,
por lo que las pruebas POSIX/Linux de esta versión permanecen pendientes.
El paquete autocontenido incluye documentación, tests y checksums internos. Se
verificaron bytes LF/UTF-8 sin BOM e igualdad de archivos empaquetados con la fuente.
El bundle rc5 sigue fijando 2.0.9. Para este incidente se usa el CLI 2.0.10 separado.

La siguiente sección conserva la evidencia histórica de 2.0.9.

# Validación y matriz de compatibilidad — 2.0.9

Fecha: 2026-10-29. Candidato de laboratorio. No ejecutado contra servidor Zimbra.
La autorización recibida cubre implementación y pruebas locales, no restauración
remota ni cambios en el servidor. Se usó Ubuntu WSL en un temporal privado para
probar permisos/bloqueo POSIX con fixtures; no se abrió SSH ni se consultó Zimbra.

## Pruebas ejecutadas

Entornos: Windows/Python3.14 y Ubuntu WSL/Python3.12.3; fixtures ficticios y adaptador
Zimbra en memoria. La copia de pruebas WSL usa carpetas0700/archivos0600 para no
heredar los modos sintéticos de la unidad Windows. No relaja controles de producción.
Suite integrada en dev/tests y autocontenida en tests/ de este release.

```text
python -m unittest discover -s dev/componentes/restore-cuentas/v2.0.9/tests
Windows: base heredada de102 pruebas,101 correctas y1 omitida POSIX.
Ubuntu WSL/Python3.12.3 en temporal privado: Ubuntu WSL/Python3.12.3:134 pruebas correctas, ninguna omitida; suite final8.727s.
Compilación y CLI --version correctos. Fuente UTF8/LF sin BOM; guías completas idénticas.
Las duraciones de pruebas no representan tiempos de restore real.
```

La misma suite puede ejecutarse desde la carpeta del release:

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall -q .
```

Integración al árbol vigente: `python -m unittest dev.tests.test_restore_accounts_209`
lanza esa suite en un proceso aislado para no mezclar módulos de versiones distintas.
El resumen del integrador muestra una prueba; la suite interna contiene las regresiones conservadas y las nuevas descritas abajo.
Doce regresiones conservadas 2.0.6: ausencia/vacío con código específico, hash inválido/
LDIF/duplicados no diferidos, continuación con límite1, contención y otras cuentas
activas solo con credenciales verificadas, plan deferred y skip ajeno, coherencia de
etapa hash, reporte privado de pendientes, resume/verify sin duplicados ni escrituras
indebidas, archivo sensible ausente fatal, activación externa detectada y estados
closed/pending/maintenance conservados. Incluye resume de un fallo2.0.5 con plan y
UUID originales intactos. Resultado2 persiste mientras no se recupere credencial.
Nueve regresiones conservadas 2.0.5: defaultreal/replyNONE, defaultNONE/replyreal,
ambasNONE sin objetos, identidadNONE, referencia huérfana rechazada, reservado
prohibido como objeto origen/destino, mapa previo reutilizado y resume2.0.4 que
conserva cuenta/UUID/plan/firmas sin duplicar, con verify correcto.
Nueve regresiones conservadas 2.0.4: exclusión de usuario incluso corto/mixto y presupuesto
64, clasificación limitada a ERROR con frases permitidas, ausencia confirmada antes
de repetir ca, límite3, cuenta presente y consulta fallida detienen, otros motivos
no se reintentan, eventos redactados y resume de 2.0.3 sin recrear objetos/cambiar plan.
Ocho regresiones conservadas de 2.0.3: SSHA512 con longitud 105 leído sin conversión,
base64/sal inválidos rechazados, restore/verify manteniendo locked de origen, hash
solo por pipe y escritura no iniciada ante formato inválido, resume de fixture 2.0.2
fallido por hash sin recrear cuentas ni cambiar plan, compatibilidad limitada por
versión/schema y job modificado rechazado. No se usan hashes ni respaldos reales.
Ocho regresiones nuevas cubren pie members completo/filtrado/vacío, CRLF, formato
previo, duplicados sin duplicar membresías, marcador/cola inválidos, diferencias
entre atributos/pie/.members, lector de cuentas estricto, plan/restore/verify con
fixture gdl realista y backup intacto, y opt-in de miembros externos conservado.

Se comprueban: integridad/checksums y schema desconocido, selección explícita,
reconocimiento lockout por el lector e inspect con retorno 0, conversión lockout a
locked incluso con hashes y final_state=source, conservación del estado original en
journal/reporte y rechazo de estados desconocidos,
configuración privada y tipos, límites, inspección sin servidor, planes/dry-run sin
mutaciones, restore sin input, credenciales opt-in, conservación locked, cuentas
existentes intactas, lista cerrada de atributos y exclusión de privilegios incluso
cuando están en origen, cuotas opt-in, firmas texto/HTML multilínea, Sieve, traducción
de IDs, identidad DEFAULT, alias en conflicto/fuera de dominio, listas existentes y
ACL pendientes, creación ambigua y UUID cambiado, fallo de hash/atributos y resume,
UUID guardado antes de una lectura fallida después de crear, etapas completas con
deriva, verify sin escrituras de Zimbra/journal, conflictos de estado final y listas,
regeneración de cobertura, journal ausente/corrupto, cambio de plan/config/destino,
errores internos con retorno 0, ausencia distinta de error de conexión, timeout y
terminación de proceso, datos sensibles fuera de reportes/journal y CSV sin fórmulas.

Compilación/importación local y análisis AST con gramática Python 3.8. No se halló
configuración de linter Python en el árbol vigente consultado; no se afirma ejecución
de Ruff/Flake8. No hay Bash nuevo en esta entrega. Ayuda/versión CLI comprobadas.
Empaquetado: UTF-8/LF/sin BOM, documentación completa duplicada README/GUIA, CRC ZIP,
igualdad de contenido fuente/ZIP y checksums internos/externos. El SHA de ZIP identifica
el candidato entregado; no sustituye una firma digital.

## Compatibilidad

| Entrada/destino | Estado |
|---|---|
| Fixture V3 schema 1.1, contrato backup-cuentas 3.1.1 | Probado localmente |
| Respaldo real OSE 8.8.x V3 | Lector derivado de 1.x; aceptación V2 en laboratorio pendiente |
| Destino Ubuntu + FOSS/OSE 10.x con mailbox | Detectado/registrado por preflight; integración real pendiente |
| Destino OSE 8.8.x | Rechazado por esta versión |
| Destino Network Edition/Carbonio | Fuera del alcance, no compatible |
| Python 3.8..3.13 en Ubuntu | Gramática compatible; ejecución real no verificada |
| Python 3.14 Windows | Solo lógica, pruebas simuladas y empaquetado; no destino operativo |
| Permisos POSIX/flock | Pruebas locales WSL correctas; no son integración Zimbra |
| Relay como usuario zimbra real | Prueba contra build destino pendiente |
| Multinodo con mailhost explícito | Diseño acotado; no probado en topología real |
| Plan/journal 1.x, 2.0.0, 2.0.1 | No compatibles; no se adoptan cuentas de esas corridas |
| Journal restore 2.0.2, 2.0.3, 2.0.4, 2.0.5 y 2.0.9 | Resume simulado correcto; conserva huellas y UUID |

## Piloto obligatorio antes de ampliar

1. Usar laboratorio aislado con build exacta y checkpoint recuperable. Registrar
   hostname, Ubuntu/kernel/arquitectura, versión completa Zimbra, rol/mailbox, hora,
   espacio e inodos. Inventariar dominios ajenos para comparación sin cambiarlos.
2. Verificar ZIP/SHA, instalar todos los módulos en carpeta nueva. Preparar JSON
   privado con una cuenta ficticia ausente, COS existente y final_state locked.
3. inspect y plan. Verificar nombres/atributos en evidencia protegida, sin pegarlos
   en Git. Confirmar componentes capturados y que el plan no ejecutó cambios.
4. restore con identificadores operativos reales y sin stdin. Comprobar cuenta
   locked, COS/mailhost correctos y atributos exactos. Si hay hashes, importarlos
   únicamente con ambos opt-in aplicables y verificar que no aparecen en argv/logs.
5. Comprobar firmas texto/HTML multilínea, IDs nuevos y enlaces de identidad;
   revisar Sieve si fue seleccionado. Probar caracteres, saltos y tamaños reales.
6. Interrumpir una corrida de prueba después de crear y luego resume. Verificar
   ausencia de duplicados y que UUID/COS distintos provocan detención. Probar lock
   con una segunda ejecución y timeouts sobre dependencias simuladas/controladas.
7. Crear una cuenta preexistente y otra locked en el origen ficticio. Confirmar
   que la preexistente queda intacta y la locked nunca se habilita, incluso con hash.
8. Probar listas estáticas/membresías/alias y conflictos; comprobar pendientes de
   derechos/dinámicas/anidadas. Evitar listas productivas o envíos no autorizados.
9. verify y revisión de CSV/JSON. Hacer prueba separada autorizada de autenticación,
   envío/recepción y visualización de firma/identidades en webmail; verificar que
   otros dominios/servicios no cambiaron. La prueba de correo no pertenece a verify.
10. Ensayar recuperación del checkpoint o conciliación por objeto propio según
    DISENO/GUIA, considerando que un snapshot global afecta otros dominios.

No marcar listo para producción solo con esta suite o un retorno 0. Conservar
evidencia sanitizada de las pruebas reales y completar la matriz por build/Ubuntu.

Con fuentes en /mnt/d de WSL, usar python3 dev/tests/run_restore_accounts_209_linux.py
para ejecutar en un temporal Linux privado sin heredar modos Windows. El integrador
normal presupone ancestros seguros en un filesystem Linux, o el entorno Windows
con su prueba POSIX omitida. No se modifica el source ni permisos de servidores.

## Regresiones 2.0.9

Quince casos adicionales: omisión de consultas y escrituras de cuentas completas,
ready sin consultas durante captura, parciales sin repetir componentes, verify que
sigue detectando deriva, guardas UUID/estado/hash antes de activar, activación correcta
con hash coincidente, identidad ajena diferida y válida importada, continuación de
otras cuentas, pendientes de credencial/identidad simultáneas, reporte sin PII, plan
deferred, direcciones inválidas como fallo, comparación sin mayúsculas y compatibilidad
resume2.0.6 preservando UUID/plan y sin duplicar creación. Resultado incompleto2 mientras
existan pendientes; ningún derecho de envío adicional concedido.

Prueba real pendiente: reanudar la corrida de laboratorio y medir tiempos por fase.
Resume rápido confía en etapas del journal; ejecutar verify exhaustivo al terminar.
La suite comprueba reducción de llamadas, no promete una duración en el servidor.

## Regresiones de progreso 2.0.9

Se conservan117 pruebas previas y se agregan8: contexto/operación sin argumentos,
limpieza de contexto al cambiar de fase, espera periódica con hilo detenido,
propagación de fallo del log, conservación de excepción original, mensaje de espera
sin afirmar salud del servidor, fases visibles después de la última cuenta y resume
compatible2.0.7 sin repetir consultas ni cambiar plan. Se mantienen tests de timeout,
interrupciones, secretos por pipe, hashes, permisos y datos multilínea.
No se abrió sesión SSH ni se consultó Zimbra. Ubuntu WSL con fixtures en temporal
privado; comprobar en laboratorio la salida con operaciones lentas reales.

## Consolidado y cierre2.0.9

Nueve casos nuevos de consolidado: clasificación con novedades/detenida/limpia,
creación y contraseña verificada sin valor secreto, doble novedad, cuenta existente
sin credencial/estado atribuidos, creación no confirmada, email en contexto de
cuenta y no lista, escape de celdas y discrepancia de verify sin alterar journal.
Se amplían pruebas CLI existentes: cierre incompleto al detener, completo tras
éxito y completo con novedades por hash ausente, incluyendo email ficticio en CSV.
No se han probado cuentas reales ni autenticación contra servidor Zimbra.
