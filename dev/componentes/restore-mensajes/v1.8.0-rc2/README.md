# Restore-mensajes 1.8.0-rc2

## Objetivos

Restaurar mensajes de respaldos lógicos admitidos a cuentas Zimbra existentes con
un proceso repetible, auditable y dividido en fases. Validar el respaldo, comprobar
compatibilidad y capacidad, fijar un plan inmutable, exigir una comprobación previa
y confirmación vinculada al hash, importar y registrar cada resultado, verificar
consultas del buzón y conciliar el estado final.

La importación es aditiva mediante `zmmailbox postRestURL` con `resolve=skip`.
No crea cuentas ni restaura contraseñas, privilegios, contactos, calendarios,
tareas, firmas, filtros o etiquetas. No elimina deliberadamente correo destino.
Skip no garantiza ausencia de duplicados, especialmente al solapar full y N días.

## Alcance y requisitos

Candidato de laboratorio, no habilitado para producción. El código exige `lab`;
no basta editar una matriz para admitir producción ni corresponde etiquetar como
laboratorio un servidor productivo. Una ejecución exitosa no amplía el soporte.
Ubuntu, Python >=3.10, root para la CLI y órdenes Zimbra delegadas a `zimbra`.
Instalar el componente completo en una ruta nueva, verificando sus checksums;
no copiar únicamente el .py ni reemplazar el motor de una ejecución activa.

La matriz incluida admite orígenes FOSS 8.8.15 GA4179 Ubuntu20 P45/P46/P47 y
GA3869 Ubuntu18 P45; destino FOSS 10.1.20 GA4876 Ubuntu24, Ubuntu 24.04,
x86_64/amd64, nodo único mailbox. No inferir soporte para 10.1.21 por semejanza:
una matriz externa requiere revisión y coincidencia con el destino real, sin
eliminar la restricción de laboratorio. Zimbra 8.8 es heredado; aplicar aislamiento
y controles compensatorios acordes al sitio. No se documenta aquí una instalación
nueva de esa plataforma.

El paquete incluye además una copia de la matriz del bundle `1.1.0-rc2` para ensayos con los perfiles de esa composición. Consulta la [selección de matriz para planificación](GUIA-DE-USO.md#fase-2--planificación). La matriz predeterminada permanece fija.

Formatos fuente admitidos: 2.0.0 legacy schema2; 2.2.0-rc1/2.2.1-rc1,
2.3.0-rc1/2.4.0-rc1 y 2.5.0 a 2.5.3-rc1, 2.5.4 account-bundle-v1.
2.5.x requiere conjunto completo salvo recuperación parcial explícita.
La coincidencia exacta y las excepciones se explican en la guía.

## Fases y acciones

| Fase | Acciones | Efecto y evidencia |
| --- | --- | --- |
| 1. inspect | Lee manifest, configuración, inventario, catálogo, estados, checksums y estructura de artefactos; estima tamaños recuperables. | No importa correo. Informe de integridad, cobertura y capacidad fuente. |
| 2. plan | Valida perfil destino, matriz, configuración, alcance y selección antes de verificar artefactos; vuelve a verificar destino y matriz y calcula disco e inodos por FS. | Plan JSON inmutable con SHA-256 y diagnóstico de capacidad. Un plan escrito puede estar bloqueado. |
| 3. precheck | Comprueba el hash del plan, metadatos y digests declarados, destino, cuentas, rutas y espacio. Prueba los artefactos cifrados cuando corresponde y registra checkpoint, aprobador y ventana. | Informe previo con tipo de validación y número de artefactos comprobados. |
| 4. restore | Exige `RESTAURAR <hash>`, revalida destino y capacidad, toma locks y comprueba cada artefacto contra la huella del plan al prepararlo para Zimbra. | Modifica buzones y journal. Omite unidades ya restored/verified; frena ante incertidumbre o fallos. |
| 5. verify | Comprueba metadatos y perfil, y consulta mensajes y carpetas de las unidades restauradas. | Anexa verified o failed al journal. La consulta valida acceso y búsqueda. |
| 6. reconcile | Contrasta acciones del plan con journal y enumera estados y exclusiones. | Informe de cierre; no consulta exhaustivamente el contenido de buzones. |

Auxiliares: `status` consulta estado; `resume` continúa el mismo plan/journal;
`fix` prepara un reintento controlado de una importación incierta; `rollback-plan`
documenta recuperación externa. `init` crea opcionalmente un descriptor `operation.json`.
La guía principal usa parámetros explícitos como los empleados por el operador.

La medición de capacidad en `plan` guarda resúmenes por cuenta y tamaño de bloque. El plan admite una selección grande con el límite de cambios aprobado y conserva el control de espacio e inodos en `precheck` y `resume`. Consulte [capacidad](CAPACIDAD.md) para el diagnóstico de cambios en el almacenamiento.

## Flujo repetible

Una operación = un respaldo/selección, un motor, una matriz, un plan y un journal.
Crear directorios nuevos para full y para N días, aunque las cuentas sean iguales.
Conservar un archivo de variables revisado por operación y un script Bash pequeño
por fase. No se necesita un programa Python intermediario.

[Guía de uso por fases](GUIA-DE-USO.md): variables, scripts completos, comandos,
variantes, recuperación, verificación y rollback. Los archivos copiables están en
[examples/fases](examples/fases/variables_restauracion.example.txt).

Antes de restaurar: descubrimiento del nodo, checkpoint recuperable, capacidad,
ventana, revisión del plan y del precheck. Después: verify, reconcile, muestras
funcionales y salud del servicio. Conservar evidencia privada fuera de Git.

## Errores y acciones recomendadas

| Caso o síntoma | Causa probable | Acción recomendada |
| --- | --- | --- |
| No existe una fila de compatibilidad exacta y admisible | Perfil/regex/build/Ubuntu/arquitectura/rol/topología no coinciden, o falta la opción experimental. | Comparar `zmcontrol -v`, OS y perfil fuente reales con la matriz usada. Para filas experimentales de un laboratorio autorizado, plan requiere `--experimental-migration-lab`. No crear una fila por N días ni ampliar regex sin evidencia. |
| Registro de compatibilidad mal formado | Campo requerido ausente o regex inválida. | Revisar el JSON y la sintaxis de cada expresión; no cambiar valores del plan a mano. |
| La RC solo admite ejecución mutante en laboratorio | Entorno o fila distintos de lab. | Detener uso productivo; requiere una evolución validada del motor. Cambiar etiquetas no certifica compatibilidad. |
| Respaldo sin autenticidad verificada | Checksums disponibles sin firma autenticada. | Verificar procedencia por canal confiable. Solo laboratorio: aceptación explícita `--accept-unsigned-backup-lab`. SHA-256 no equivale a firma. |
| No puede derivar últimos N días de forma segura | N distinto al capturado o intento de filtrar un full. | Usar el N exacto de metadatos y `last-n-days`; para full omitir `--days`. El reloj actual no redefine el intervalo. |
| Conjunto incompleto, checksum/estructura/estado inválido | Copia parcial, corrupción o captura detenida. | Conservar originales, comparar hashes y completar copia desde origen verificado. No reparar metadatos para que pasen. Recuperación parcial solo en los modos explícitos descritos abajo. |
| Cuenta inexistente, selección inválida o exceso de max-changes | Destino no preparado o selector/límite incorrectos. | Revisar cuentas existentes y selección. Si cambia alcance, crear operación/plan nuevos; no crear cuentas implícitamente con este motor. |
| Capacidad insuficiente o indeterminada | Bytes/inodos escasos, volumen desconocido, GPG fallido o layout DB no reconocido. | Revisar cada FS, /tmp, trabajo, volúmenes Zimbra y cuotas. Resolver causa sin borrar evidencia. No reducir margen bajo 30%; cambios de topología requieren nuevo plan. |
| Directorio privado requerido / permisos incorrectos | Rutas relativas, enlaces, propietario incorrecto o acceso de terceros. | Revisar rutas absolutas y aplicar permisos solo a directorios de la operación, con mínimo privilegio; no chmod recursivo sobre datos Zimbra. |
| La salida ya existe | Se intenta sobrescribir plan/informe. | Conservar evidencia. Para repetir un informe usar nombre nuevo; no regenerar un plan de una operación iniciada. |
| Hash, perfil, matriz o respaldo cambiaron / precheck incompatible | Se mezclaron archivos, motor o versiones, o cambió el destino. | Restablecer referencias correctas y comprobar integridad; no editar JSON/hash. Si el cambio es legítimo, diseñar nueva operación tras conciliar cualquier importación previa. |
| Lock ocupado | Otra ejecución usa operación/cuenta/journal. | Identificar el proceso y esperar/investigar. No eliminar locks ni arrancar una segunda importación a ciegas. |
| running/failed, timeout, Ctrl+C o desconexión | Importación incompleta o resultado incierto; mailboxd podría seguir trabajando. | Consultar status/reconcile y procesos/logs. No reimportar sin investigación; usar resume/fix conforme a la guía de recuperación. |
| verify falla | Fallo de consulta/servicio/permisos o acceso al buzón. | Revisar servicios, stderr, journal y exit_codes; fallo de consulta no demuestra que no se importó. No aplicar fix de importación por un fallo de verify. |
| reconcile deja pending/running/failed/blocked | Operación no cerrada o resultado incierto. | Investigar cada unidad; el código cero de reconcile solo indica que generó el informe. No declarar cierre integral. |
| Sin avance visible o aviso de estancamiento | Trabajo interno sin eventos observables o recurso bloqueado. | Consultar CPU, disco, espacio, procesos, servicios y logs. Heartbeat no prueba avance de Zimbra; no cancelar/reintentar automáticamente. |

`0`: comando completado, revisar informe y cobertura. `2`: bloqueo/error o
incompletitud en restore/resume; también fallos de verify. `130`: interrupción
Ctrl+C en restore/resume; resultado posiblemente incierto. argparse usa 2 para
argumentos inválidos. Ni status ni reconcile con 0 certifican éxito de importación.

El progreso current/total es posición en la etapa; 100% de SHA-256 solo corresponde
al archivo actual. Contadores de importación y verificación no se suman como cuentas
únicas. Un origen vacío válido puede terminar verified/source-empty-noop.
Timeout de importación: 7200 s por llamada, no por operación completa.

## Cierre, riesgos y documentación

Aceptar cierre solo con estados resueltos, cobertura/exclusiones conocidas,
muestras de carpetas, fechas, mensajes y adjuntos, y pruebas funcionales de correo,
servicios y colas. verify no certifica integridad exhaustiva ni deduplicación.
Rollback requiere recuperación externa; rollback-plan no borra mensajes ni restaura
snapshots. Considerar el correo nuevo antes de revertir un checkpoint global.

Reportes, journal y respaldo pueden contener datos personales: directorios 0700,
archivos 0600, cifrado y retención aprobados, sin publicarlos ni incorporarlos a Git.
No hay limpieza/rotación automática de evidencia ni instalación/reanudación automática.

Documentación incluida: [capacidad](CAPACIDAD.md), [compatibilidad](COMPATIBILIDAD.md),
[progreso](PROGRESO.md), [recuperación parcial](RECUPERACION-PARCIAL.md),
[recuperación de ejecución](RECUPERACION-DE-EJECUCION.md), [diseño de la integración](DISENO-1.8.0-RC2.md),
[diseño de verificación](DISENO-1.7.7.md), [diseño de capacidad](DISENO-1.7.6.md), [validación 1.7.7](VALIDACION-1.7.7.md), [validación documental](VALIDACION-DOCUMENTACION.md)
y [historial acumulado](change.log).

La [validación de 1.8.0-rc2](VALIDACION-1.8.0-RC2.md) distingue la lectura de
archivos históricos de la validación de una reanudación real.
Conserva el motor asociado a cualquier operación en ejecución. Para operaciones nuevas,
instala este candidato de forma independiente. El bundle mantiene su composición y
la validación local cubre únicamente datos ficticios.
