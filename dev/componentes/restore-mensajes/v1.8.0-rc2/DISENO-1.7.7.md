# Diseño de verificación de la fuente

En `1.7.6-rc1`, `restore` leía dos veces los artefactos del respaldo completo antes de alcanzar el primer buzón. En conjuntos grandes, este trabajo se sumaba a las lecturas de `plan`, `precheck` y `verify`.

1. `plan` valida el conjunto y guarda SHA-256 del manifiesto, inventario, configuración y catálogo. Cada acción conserva el digest esperado y la ruta del artefacto. El hash del plan vincula esos datos con el alcance y la capacidad aprobados.
2. `precheck` comprueba que el plan y los metadatos coinciden, que los archivos están disponibles y que los digests declarados siguen siendo los aprobados. Consulta destino, cuentas y capacidad. El precheck inicial comprueba la preparación para los artefactos cifrados y en el caso de compatibilidad legada explícita conserva su comprobación específica. Los campos `artifact_validation` y `validated_artifacts` distinguen estas evidencias.
3. `restore` y `resume` validan el reporte previo, revalidan metadatos y destino, y consultan el journal. Antes de preparar cada unidad pendiente, verifican el SHA-256 del artefacto contra el digest del plan. La extracción también comprueba el TGZ interno y conserva los temporales en directorios privados. Un cambio bloquea o registra un fallo antes de importar esa unidad.
4. `verify` compara metadatos y consulta el buzón destino. `inspect` sigue disponible para repetir la verificación completa de la fuente de forma explícita.

Se mantienen los hashes y formatos de los planes y prechecks anteriores. Durante la operación conservar la fuente privada y estable. La auditoría completa del respaldo, la compatibilidad de lectura y el resultado funcional en Zimbra son evidencias separadas. Para volver al motor anterior conservar su instalación y usarla con evidencia de las versiones que admite. La reversión de una importación requiere el checkpoint externo y la conciliación del correo posterior.
