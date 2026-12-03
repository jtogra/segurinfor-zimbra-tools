> Referencia del motor original para desarrollo y diagnóstico. Conserva notas
> de instalación independiente y ejemplos históricos. Para deploy de rc4 usar
> GUIA-DE-USO.md y examples/fases, con CLI=$RELEASE/bin/szt-restore-configuracion. La política
> de permisos e instalación vigente del bundle prevalece sobre esas notas.

# Pipe de entrada propiedad de zimbra — 1.0.12 (2026-10-28)

Causa reproducida en servidor: Java FileInputStream al reabrir /dev/stdin recibió
Permission denied con pipe creado por root y ejecución via runuser. Esto explica
el fallo de transporte 1.0.11; no prueba retrospectivamente el fallo interactivo de
1.0.10 ni el éxito de creación tras corregir el transporte.
Objetivo: conservar modo -f sin archivos con secretos, creando el pipe final como
zimbra. Flujo: root envía payload por PIPE a /usr/bin/python3 -I -c RELAY_FIJO ejecutado
por runuser como zimbra → relay lee máximo 16 KiB → subprocess.run(input=payload)
crea nuevo pipe PROPIEDAD DE ZIMBRA → zmprov -l -f /dev/stdin. stdout/stderr del hijo
se heredan al proceso padre que los captura y sanitiza. No shell, eval, interpolación
ni archivos temporales; secretos solo en memoria y pipes, no argv ni logs.
Relay usa timeout 110 s, padre 120 s. El timeout interior termina y espera al proceso
zmprov directo mediante subprocess.run; no garantiza finalizar todos los nietos Java
si el launcher crea descendientes separados. Ante interrupción verificar procesos y
conciliar antes de repetir; no se afirma atomicidad. POSIX real pendiente.
Operaciones batch permitidas: ca, ma y gc (solo prueba de lectura). Payload de prueba
fijo: gc default zimbraId; exit. No crear cuentas ni modificar COS en test-batch-input.
Nuevo CLI informativo requiere root en destino y carpeta privada de logs, no backup.
Validar relay antes de repetir piloto: el éxito solo prueba transporte/lectura.
Se conservan verificación locked+UUID, errores sanitizados, tres intentos, gates,
logs/journal y guías. Añade dependencia explícita /usr/bin/python3 para el relay.
Códigos del relay sin detalles sensibles: 64 payload/tamaño inválido; 70 error de
inicio; 124 timeout; errores se interpretan de forma segura por el motor.
Rollback: volver al motor anterior conserva datos; cambios de Zimbra requieren
checkpoint. Sin reparación/borrado de cuentas, ni cambios globales. LF/sin BOM.
