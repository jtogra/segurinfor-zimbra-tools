# Validación de restore-mensajes 1.8.0-rc2

Validación local del candidato independiente con respaldos ficticios y llamadas Zimbra simuladas. La base `1.7.7-rc1` obtuvo 82 aprobadas y 25 omitidas en Windows. Los módulos de capacidad, reconciliación parcial, reintento y progreso del candidato coinciden byte a byte con la base.

| Control | Resultado |
| --- | --- |
| Suite del componente en Ubuntu 24.04.5 LTS bajo WSL, Python 3.12.3 | 111 casos aprobados, incluido el contrato con el productor 2.5.4 |
| Suite del componente en Windows, Python 3.14.3 | 111 casos, 85 aprobados y 26 omitidos por requerir Linux o permisos POSIX |
| Suite general del repositorio en Windows | 626 casos, 604 aprobados y 22 omitidos |
| Sintaxis y análisis Bash | `bash -n` en 15 archivos, incluidas dos plantillas. ShellCheck 0.9.0 aprobó 13 scripts |
| Python | 15 archivos del componente y el empaquetador compilados. Las suites importaron los módulos del motor |

## Evidencia por requisito

| ID | Comprobación local |
| --- | --- |
| RM-01 | Rechazo antes de leer artefactos y bloqueo por cambio de destino durante la planificación, con respaldo ficticio real en disco |
| RM-02 | Medición compacta más allá de los límites anteriores, planes heredados grandes, bloques y capacidad por unidad pendiente, espacio e inodos insuficientes |
| RM-03 | Revalidación de metadatos sin volver a calcular SHA-256 sobre TGZ en esa fase, rechazo de artefacto y sidecar sustituidos, y comprobaciones GPG simuladas |
| RM-04 | Ayuda de las once fases sin crear archivos desde un directorio vacío, `status` y `resume` por descriptor y rutas explícitas, y sintaxis y lint de los ejemplos |
| RM-05 | En Ubuntu, los seis motores anteriores emitieron un conjunto ficticio de descriptor, plan, precheck y journal. `1.8.0-rc2` leyó y validó estos archivos, revisó la evidencia del respaldo y conservó los bytes de origen. Los conjuntos abarcaron 1.7.2, 1.7.4, 1.7.5, 1.7.6, 1.7.7 y 1.8.0-rc1. La prueba de lectura cruzada se omite al ejecutar la suite desde el ZIP aislado si faltan esos motores |
| RM-06 | Flujos completos y de 365 días ya capturados en el respaldo, con selección por cuenta, checkpoints ficticios, pérdida de capacidad, locks y reanudación sin una segunda llamada de importación |
| RM-07 | El empaquetador comprueba el inventario y los bytes de fuente, candidato y ZIP, incluido el catálogo y la huella publicada en el archivo `.sha256` |

## Lecturas y tiempos en simulación

Se usaron siete corridas por versión en Ubuntu WSL, con una misma copia de los artefactos ficticios, un buzón seleccionado y el mismo adaptador simulado. El tiempo a la primera importación se mide desde la invocación de `restore` hasta la primera llamada simulada a `postRestURL`. Los bytes corresponden solo a llamadas a `sha256_file` sobre paquetes durante `restore`.

| Motor | Mediana de `plan` | Mediana hasta primera importación | Lecturas SHA-256 de TGZ | Bytes calculados |
| --- | ---: | ---: | ---: | ---: |
| 1.7.7-rc1 | 70,43 ms | 72,60 ms | 2 | 890 |
| 1.8.0-rc2 | 80,36 ms | 69,13 ms | 2 | 890 |

Las lecturas medidas coinciden. Los tiempos provienen de una muestra pequeña y de un destino simulado. Para medir RTO y rendimiento de migración hace falta un respaldo representativo y un destino real de laboratorio.

## Validación operativa pendiente

Confirmar el build y parche exactos de origen y destino, edición, procedencia y topología. Ejecutar con autorización en Zimbra de laboratorio un flujo completo, por días, cifrado y con interrupción controlada. Verificar capacidad e inodos observados, conteos y muestras restauradas, unidades inciertas, duplicados y recuperación mediante checkpoint. La candidata se entrega con evidencia de código y empaquetado local. La recuperabilidad en Zimbra y la adopción en un bundle posterior requieren estos ensayos.
