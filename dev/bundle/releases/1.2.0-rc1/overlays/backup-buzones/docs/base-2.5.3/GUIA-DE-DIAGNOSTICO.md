> Documento heredado de 2.3.0-rc1. Para ejecutar 2.5.0-rc1 use [GUIA-DE-EJECUCION-V2.5.md](GUIA-DE-EJECUCION-V2.5.md); los ejemplos de rutas de este documento pueden estar desactualizados.

# Guía de diagnóstico — mensajes 2.3.0-rc1

## Principio

Diagnostique primero con información de solo lectura. Preserve `RUN_ID`, `RUN_STATE`, `RUN_CONFIG.tsv`, manifest, catálogo y estados por cuenta. No edite marcadores ni recalcule hashes para hacer que un conjunto parezca correcto.

## Códigos y estados

| Resultado | Interpretación | Acción |
|---|---|---|
| Código `0` | Captura local completa y validación estructural del comando ejecutado. | Verificar manifest/hashes y programar restore-test. |
| Código `4` | Lote parcial con cuentas pendientes/fallidas. | Corregir la causa y reanudar el mismo ID con el mismo paquete. |
| Código `6` | Con `--accounts-file`: lo encontrado quedó completo, pero hay cuentas del archivo sin respaldar. | Revisar `informes/cuentas_no_encontradas.tsv`, corregir la lista y lanzar una ejecución nueva para esas cuentas. |
| Otro código no cero | Fallo global de precheck, dependencia, almacenamiento, journal o publicación. | Revisar fase y log; no reanudar hasta clasificarlo. |
| `interrupted` | Señal o detención controlada. | Confirmar que no hay proceso activo y revisar estado antes de reanudar. |
| `complete` | Todas las cuentas exigidas quedaron correctas localmente. | No equivale a transporte ni recuperación probada. |

## Diagnóstico por síntoma

| Síntoma | Comprobación | Respuesta segura |
|---|---|---|
| Perfil rechazado | `zmcontrol -v`, `/etc/os-release` y `perfiles_zimbra.tsv` | Si el servidor no está en la tabla, no se respalda; no edite la tabla para forzarlo sin laboratorio. |
| Dominio sin cuentas o inesperado | `RUN_CONFIG.tsv`, inventario congelado y exclusiones | Verifique dominio exacto y cuentas técnicas; no edite el inventario. |
| HTTP/TLS/token | Categoría de error y endpoint local sin exponer token | Corregir certificado/resolución/servicio; no desactivar TLS. |
| TGZ vacío o corrupto | Estado del componente y validación de formato | Mantener cuenta pendiente; no publicar como vacía salvo evidencia SOAP coherente. |
| Espacio o inodos | `df` sobre raíz exacta y margen | Liberar/ampliar fuera del job; no purgar recovery points automáticamente. |
| Cuenta individual fallida | Estado por ID y reporte de no respaldadas | Continuar según diseño y reanudar después; no revelar dirección en tickets. |
| Reanudación rechazada | Versión, perfil detectado y `RUN_ID` | Use exactamente el paquete que creó el ID. |
| Colisión remota | Destino/staging del mismo `RUN_ID` | Investigar y conciliar; nunca sobrescribir o fusionar. |

## Reanudación

La reanudación mantiene alcance, inventario, corte temporal, componentes, protección y perfil congelados. No agregue opciones incompatibles. Una cuenta `.ok` se vuelve a verificar y no se sobrescribe; una salida incierta debe conciliarse antes de repetir.

## Evidencia para soporte

Conserve versión del paquete, perfil, fase, timestamps UTC, código, conteos y categoría del error. Redacte cuentas, dominios reales, rutas sensibles y contenidos. Nunca adjunte tokens, claves, passphrases, mensajes, inventarios completos ni bundles productivos.

## Escalamiento

Si hay indicios de compromiso, manipulación de manifests/hashes o exposición de correo, deje de tratarlo como error operativo. Preserve originales, aisle la copia, documente reloj/hashes y active el procedimiento de incidente autorizado.
