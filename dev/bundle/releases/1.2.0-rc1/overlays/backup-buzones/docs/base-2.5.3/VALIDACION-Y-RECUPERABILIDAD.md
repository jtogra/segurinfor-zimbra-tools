> Documento heredado de 2.3.0-rc1. Para ejecutar 2.5.0-rc1 use [GUIA-DE-EJECUCION-V2.5.md](GUIA-DE-EJECUCION-V2.5.md); los ejemplos de rutas de este documento pueden estar desactualizados.

# Validación y recuperabilidad — mensajes 2.3.0-rc1

## Objetivo

Distinguir captura, verificación, transporte y recuperación demostrada. Un bundle válido y un código cero no bastan para afirmar que el buzón puede reconstruirse.

## Verificación local no mutante

1. Recibir el `source_backup_id` indicado para la restauración; no inferir el respaldo más reciente.
2. Confirmar que coincide exactamente con `backup_id` en `MANIFEST.json`, `backup_id` en `RUN_CONFIG.tsv` y el `RUN_ID` del directorio.
3. Confirmar `RUN_STATE=complete` o clasificar explícitamente el parcial.
4. Comparar perfil, dominio, alcance temporal, componentes y exclusiones de `RUN_CONFIG.tsv` con la solicitud aprobada.
5. Validar `MANIFEST.json`, inventario y conteos.
6. Ejecutar `sha256sum -c --strict SHA256SUMS` desde la raíz del conjunto.
7. Verificar cada bundle y su manifest interno sin extraer rutas inseguras.
8. Confirmar que un vacío aceptado posee evidencia coherente y que los contradictorios siguen pendientes.
9. Revisar permisos, cifrado y ausencia de secretos en logs.

## Prueba de restauración

Por cada perfil exacto:

- usar destino aislado y cuenta ficticia/autorizada;
- validar backup, plan y política de colisiones antes de importar;
- restaurar mensajes y cada componente declarado;
- medir conteos, jerarquía, fechas/flags, Spam/Trash, adjuntos y duplicados;
- probar contactos, calendarios/recurrencias/zonas horarias, tareas y etiquetas;
- tratar firmas/filtros como auxiliares cuando el recovery set incluya configuración;
- repetir el mismo plan para evaluar idempotencia o duplicación;
- registrar RTO, diferencias, fallos y rollback.

El bundle describe los casos objetivo en la [guía de operación por fases](../../../../../docs/OPERACION-POR-FASES.md). La RC captura `full`, `last365` o `days` con N definido al iniciar el respaldo. Esto no demuestra la restauración arbitraria de los últimos N días **desde un backup completo ya creado**; esa variante requiere índice temporal o un conjunto derivado inmutable y verificable. Hasta validarlo, el plan debe marcarla `blocked`.

El restaurador RC existente rechaza tanto la nueva `tool_version` como el
alcance `days`. La captura de N días necesita una adaptación y una prueba de
restauración antes de declararse recuperable.

Cada prueba y restauración debe registrar el `source_backup_id` en el plan, GO, journal y reportes. Un conjunto derivado conserva además el ID del backup original; `derived_restore_set_id` no lo sustituye.

La restauración también debe resolver los perfiles exactos de origen y destino y una fila de [la matriz incluida](../../../../../docs/MATRIZ-COMPATIBILIDAD.md). Una prueba P45/Ubuntu 20 no autoriza P46, P47, Ubuntu 18 ni otro objeto; del mismo modo, la evidencia de Zimbra 10.1.20 GA4876/Ubuntu 24 no se hereda a otro build o procedencia.

## Alcances

| Alcance | Evidencia necesaria |
|---|---|
| Un dominio | Inventario exacto del dominio; ausencia de otros dominios; restore de muestra. |
| Todos los dominios | Inventario global aprobado, capacidad total, exclusiones técnicas y prueba representativa por dominio/estado. |
| `last365` | Corte UTC congelado y verificación de elementos dentro/fuera del rango. |
| `days` | N y corte UTC congelados; verificar mensajes justo antes y después del límite. |
| Componentes separados | Manifest y prueba independiente por componente; no inferir cobertura por presencia del TGZ de mensajes. |

## Estados declarables

- **Capturado:** existen artefactos; aún no se completó la verificación.
- **Verificado estructuralmente:** formatos, rutas, inventarios y hashes pasan.
- **Transportado y verificado:** copia externa íntegra/autenticada según el método.
- **Recuperación demostrada para alcance X:** restore controlado, verificación funcional, conciliación y RTO documentados.

Si no existe restore-test, el manifest y la documentación deben conservar `restore_test_status=not-tested`.
