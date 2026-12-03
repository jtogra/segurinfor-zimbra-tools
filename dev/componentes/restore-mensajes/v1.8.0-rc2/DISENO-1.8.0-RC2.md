# Diseño de la integración 1.8.0-rc2

Se conserva `v1.7.7-rc1` como línea base. De `v1.8.0-rc1` se incorporan la ayuda, los ejemplos y la documentación. Las pruebas de `1.7.7-rc1` conservan los casos de rechazo temprano, capacidad, lectura de metadatos e integridad por unidad.

`restore_operation.main` resuelve `--help` antes de cargar el descriptor o instalar hooks. `status_parser` comparte la definición con la consulta por rutas. `add_restore_arguments` y `add_recovery_arguments` alimentan los parsers del motor y de `resume`. Un descriptor resuelve rutas a partir de su propia raíz y el plan debe pertenecer a la misma operación.

Los nuevos planes conservan el esquema, la huella canónica y el formato de journal. La lista de versiones admitidas abarca los dos candidatos previos y las generaciones ya admitidas por 1.7.7. `load_and_validate_plan`, `load_precheck` y `load_operation` siguen aplicando sus controles respectivos de identidad. `inspect_plan_backup` vuelve a contrastar metadatos y `extract_messages_bundle` verifica la huella de la unidad aprobada antes de importarla. El avance confirmado permanece en el journal privado.

Los ejemplos full y por días fijan el ejecutable instalado. El diagnóstico `75-fix-diagnostico.sh` emite una consulta con `--dry-run`. La ejecución conserva el gating de laboratorio, aprobación ligada al plan y política `skip`. El alcance de los ensayos consta en [validación](VALIDACION-1.8.0-RC2.md).
