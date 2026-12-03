> Integración 1.2.0-rc1: los motores y sus defaults permanecen intactos. Las rutas releases de ejemplos históricos se sustituyen por versiones/1.2.0-rc1 al preparar una operación nueva. Usar la guía del bundle para instalación y scripts en español. No trasladar operaciones previas. Laboratorio; producción pendiente.

# Operación de backup-buzones en rc4

Candidata de laboratorio; no certifica restauración en un servidor real.

En deploy todos los comandos de motor usan el launcher público:
```bash
RELEASE=/opt/backup_tools/versiones/1.2.0-rc1
CLI="$RELEASE/bin/szt-backup-buzones"
python3 "$CLI" --version
python3 "$CLI" --help
```
Los ejemplos de fases de esta entrega son la referencia de integración. La guía
completa de motor incluida a continuación conserva notas históricas/rutas de
instalación independiente: sustituir sus CLI directas por el launcher anterior.
No ejecutar motores libexec directamente en el flujo de deploy.

# Guía de backup de mensajes 2.5.4 en rc4

Solo zimbra, Python3.8+, sin sudo. Detectar Ubuntu/Zimbra exactos y perfil de
perfiles_zimbra.tsv. Configurar endpoints HTTPS/CA y listas de cuentas privadas.
No desactivar TLS. GPG es la opción de ejemplo; la clave pública debe estar en el
keyring de zimbra, con custodia separada de la privada y prueba de descifrado.

El motor captura inventario y mensajes/contactos/calendarios/tareas/firmas/filtros/
etiquetas según --components, no el servidor completo. No captura una instantánea
transaccional global. Restore de mensajes solo importa mensajes, no todos esos objetos.

## Parámetros reales del motor
```text

Uso:
  backup_mensajes_zimbra.sh [opciones]

Detecta el perfil de Zimbra/Ubuntu en perfiles_zimbra.tsv. Si faltan el alcance
o la protección, los pregunta por menú; con --scope y --protection gpg no abre
menús. La herramienta debe ejecutarse como usuario zimbra.

Opciones:
  --backup-root RUTA             /opt/backup_tools/datos/buzones (defecto).
                                También acepta /opt/backupZimbra26 y /opt/backupZimbra.
  --technical-accounts-file RUTA Archivo con una cuenta técnica exacta por línea.
  --accounts-file RUTA           Respalda solo las cuentas de este archivo (una por
                                línea). Se comprueba que existan en Zimbra; las que
                                no existen van a informes/cuentas_no_encontradas.tsv.
  --resume ID                    Reanuda una ejecución incompleta existente.
  --scope last365|full|days      Alcance temporal de mensajes.
  --days N                       Requerido con --scope days (1 a 3650 días).
  --components all|LISTA        Componentes separados por coma. Predeterminado: all.
                                Admitidos: messages, contacts, calendars, tasks,
                                signatures, filters, tags.
  --domain DOMINIO               Limita una ejecución nueva a un dominio exacto.
  --protection gpg               Evita el menú. La captura nueva en claro requiere confirmación interactiva.
  --gpg-recipient ID             Destinatario ya disponible en el keyring de zimbra.
  --profile ID                   Exige un perfil concreto de perfiles_zimbra.tsv;
                                si no coincide con el detectado, se detiene.
  --accept-unverified-zimbra10   Requerido por el perfil 10.1 hasta validarlo en laboratorio.
  --accept-unverified-ubuntu18   Requerido por GA3869/P45/Ubuntu 18.04 hasta validarlo.
  --timeout SEGUNDOS             Límite por exportación; predeterminado: 7200.
  --help                         Muestra esta ayuda.

Reanudación:
  Use el ID mostrado tras una ejecución parcial. La reanudación conserva el
  alcance, fecha de corte, cifrado e inventario originales; valida SHA-256 y
  omite solo las cuentas ya correctas. No sobrescribe artefactos existentes.
  El servidor debe seguir detectando el mismo perfil que creó la ejecución.
  Admite corridas 2.5.0-rc1 a 2.5.3-rc1 y 2.5.4; conserva la versión registrada.
```

## Ejecución por fases
Editar config/variables.example.sh y ejecutar examples/fases/00-preparar.sh.
Revisar perfil, servicios, espacio/inodos, mountpoints y hora. Este script consulta
ayuda; no es dry-run del backup ni sustituye preflight funcional del motor.
10-backup.sh exige CONFIRM_EXECUTION=SI y clave GPG real; guarda el RUN_ID que el
motor informa. 20-resume.sh usa ese ID y conserva protección/alcance/inventario.
No crear una corrida nueva para continuar otra. 30-verificar-artefactos.sh verifica
SHA256SUMS del directorio RUN_DIR: es integridad externa, no restore-test.

El conjunto publica .runs/RUN_ID, RUN_CONFIG.tsv, inventario, estados por cuenta,
MANIFEST.json, SHA256SUMS e informes. RUN_STATE complete o partial distingue el
resultado; cuentas faltantes/errores se declaran en sus reportes. No editar estados,
catálogo ni manifest para forzar resume. Los logs no deben contener secretos.
Códigos: consultar diagnóstico del motor; 0 completo, 4 final parcial. Un error
puede conservar estado para reanudar; no borrar artefactos o locks como solución.

Validar legibilidad, checksums y alcance; después hacer restauración representativa
con checkpoint externo. Rollback de captura: el productor no modifica Zimbra;
conservar conjunto parcial y volver al motor previo solo donde su contrato de
resume lo permita. No hay retención/borrado automático ni garantía de recuperabilidad.

## Diagnóstico y seguridad
Backups cifrados requieren prueba separada de descifrado bajo custodia; no colocar
passphrases o claves privadas en variables. Evitar trazas set -x. No dar acceso
administrativo al operador de backup. Cuenta technical/localconfig se utiliza en
memoria por el motor con privilegios de zimbra; no copiar secretos a ejemplos.
