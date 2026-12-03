# Bundle 1.2.0-rc1 — guía de laboratorio

## Objetivo y estado

Integrar respaldo de cuentas/configuración 3.2.0, respaldo de mensajes 2.5.4,
restauración de cuentas 2.0.10, restauración de mensajes 1.8.0-rc2 y restauración
de configuración 1.0.13 (NO PROBADA). Se conservan íntegros los motores.
Candidato para validación en laboratorio. La restauración de mensajes conserva su restricción a laboratorio.

## Rutas y compatibilidad

La raíz permanece /opt/backup_tools. Código nuevo en versiones/1.2.0-rc1.
Las carpetas para scripts usan respaldo-cuentas, respaldo-mensajes/completo,
respaldo-mensajes/por-dias, restauracion-cuentas, restauracion-mensajes/completo
y restauracion-mensajes/por-dias. En actualización, la carpeta de scripts lleva el identificador de este candidato.

La traducción es gradual: datos/buzones, datos/configuracion, locks/backup,
locks/restore-buzones, trabajo/backup, trabajo/restore, logs/backup, logs/restore,
informes/backup, informes/restore, cuentas/backup, cuentas/restore y operaciones/restore
se conservan para respetar raíces autorizadas, defaults y persistencia de motores.
No crear bloqueos alternativos ni enlaces para traducirlos. No mover operaciones,
planes ni journals existentes. registros y bloqueos NO son rutas activas en esta RC.
Las opciones CLI, bin/lib/libexec, claves JSON y carpetas internas de respaldos
mantienen sus nombres técnicos. El objetivo de español total queda pendiente.

## Instalación nueva y actualización

Ubuntu, operador root, usuarios/grupo zimbra existentes, Python 3.10+ para instalación
y restauración; dependencias de cada motor según sus guías. No instalar dependencias
automáticamente ni inferir compatibilidad del origen a partir del destino.
Antes de instalar: registrar hostname, Ubuntu, arquitectura, versión completa de Zimbra,
topología, roles, servicios, espacio/inodos y comprobar que no hay operación activa.
Validar checksum externo mediante un canal confiable. Extraer el paquete en un directorio
privado nuevo; el instalador importa su lector y política local: revisar su integridad.

```bash
umask 077
# Ejemplo: ejecutar desde el directorio de la versión extraída y verificada.
python3 examples/instalacion/instalar_bundle.py /ruta/segurinfor-zimbra-tools-1.2.0-rc1.zip \
  --sha256 HUELLA_SHA256_CONFIABLE_DE_64_HEXADECIMALES
```

Si /opt/backup_tools no existe se crean directorios de la política y scripts.
Si existe se informa y exige escribir INSTALAR; cancelar no altera esa raíz.
Se agregan versiones/1.2.0-rc1 y scripts-nuevos-1.2.0-rc1; no se cambian carpetas anteriores,
configuración, scripts vigentes, permisos ni activación. versiones puede crearse
como contenedor del nuevo código. Un lock administrativo temporal persistente
en /run/lock serializa instaladores. Se verifica espacio e inodos antes de escribir.
Destinos existentes o padres inseguros detienen la instalación sin sobrescritura.
Staging parcial se conserva para diagnóstico; un fallo puede dejar la versión
instalada sin scripts, siempre sin activación. No reintentar borrando a ciegas.

## Permisos

Padres compartidos root:zimbra 0750; respaldos privados zimbra:zimbra 0700;
restauración root:root 0700. Política exhaustiva en lib/common/directory_policy.py.
Código y scripts de respaldo root:zimbra: directorios/ejecutables 0750, archivos 0640.
Scripts de restauración root:root 0700 y variables 0600. El grupo no escribe código.
informes y trabajo permiten atravesar a zimbra; los subdirectorios privados limitan
acceso. No reproducir respaldos 0777 del ejemplo. No corregir permisos previos.

## Operación por fases

[Consulta la secuencia vigente de los cuatro motores](docs/OPERACION-POR-FASES.md).

Revisar las guías de docs/guias y copiar las variables de ejemplo a una ruta nueva
privada antes de editarlas. Los archivos de variables son código Bash local revisado;
jamás cargar archivos de un respaldo con source. No contienen secretos. Para backup
usar configuración root:zimbra 0640 en directorio 0750; restauración root:root 0600
en directorio 0700. Los scripts de cuentas/backup usan CONFIG_FILE, los de mensajes
de restauración reciben la ruta absoluta como primer argumento. Comprobar cada plantilla.

Una configuración por operación compartida por sus fases. Selección, fecha de corte,
plan, hash, journal y respaldo deben ser coherentes. Los ejemplos completos y por-dias
son alternativos: crear una operación nueva para cada uno. El motor fija el corte
y lo conserva al reanudar; no reconstruirlo calculando de nuevo últimos N días.
Plantillas de respaldo por días usan 30; restauración por días usa 8: deben ajustarse
al intervalo realmente respaldado. No asumir que son el mismo respaldo.

1. Descubrir y validar rutas, versión y dependencias; ejecutar inspect/preflight aplicables.
2. Crear el plan y revisar alcance y exclusiones; no automatizar confirmación/GO.
3. Precheck cuando lo ofrezca el motor, con checkpoint y ventana reales.
4. Ejecutar respaldo o restauración con el usuario requerido.
5. Verify/verificación de artefactos y report/reconcile según componente.
6. Revisar estados y diferencias; salida cero o progreso 100% no demuestran recuperación integral.

En actualización scripts-nuevos-1.2.0-rc1 NO reemplaza scripts. Revisar y ajustar sus variables
usando las rutas existentes, comprobar --version y --help de la CLI instalada antes
de activar manualmente una operación. No crear configuración operativa desde plantillas
sin revisión. El instalador no cambia el release elegido por scripts antiguos.

## Fallos y recuperación

| Síntoma | Diagnóstico y acción |
|---|---|
| Checksum/ZIP inválido | Detener; obtener paquete y huella confiables. |
| Destino existente | Conservarlo; revisar instalación previa y usar otro release si corresponde. |
| Padre/enlace inseguro | Detener; revisar propietario y permisos, sin chmod recursivo automático. |
| Falta ruta/configuración en actualización | Preparar por separado con autorización; el instalador no la crea. |
| Espacio/inodos insuficientes | Corregir capacidad; conservar evidencia, no limpiar datos automáticamente. |
| Lock ocupado | Identificar proceso y operación; no eliminar locks. |
| Timeout/interrupción | Conservar journal y respaldo; usar status/reconcile/resume del mismo motor. |
| Estado de importación incierto | Verificar/conciliar antes de repetir; no reimportar para forzar cierre. |
| Bloqueo de producción | Esperado en esta RC; no declarar environment=lab en un servidor productivo. |

No hay rollback automático de datos importados. El rollback de código consiste en
seguir usando los scripts y versión anteriores, sin operaciones activas y conservando
su configuración. Para cambios de datos se requiere checkpoint externo probado;
restaurarlo puede perder correo recibido después. rollback-plan es una propuesta,
no prueba que se haya revertido nada. No borrar evidencia ni staging sin revisión.

## Cierre y límites

Matriz externa de ejemplo configuracion/matriz-mensajes.json: destino Ubuntu 24.04.x,
Zimbra OSE 10.x FOSS sin fijar patch/build. Las filas siguen siendo experimentales
y el bloqueo de producción permanece. El default interno del motor conserva la
matriz histórica estricta; las nuevas plantillas señalan la matriz externa.
No se amplían ediciones, roles, topologías ni orígenes automáticamente.
Consultar docs/MATRIZ-COMPATIBILIDAD.md para mantener combinaciones.
Pruebas locales y pendientes en docs/VALIDACION.md; no equivale a certificación operativa.
