# Validación 1.7.4-rc1 — 2026-11-11

Entorno ejecutado: Windows, Python 3.14.3. No se conectó a servidor alguno.
`python -B -m unittest discover -q` en tests/: 99 pruebas, 74 ejecutadas OK,
25 omitidas por requerir Linux, permisos POSIX o productor no distribuido.
Compilación en memoria de todos los Python: OK.

27 pruebas nuevas de recuperación: hashes originales plan/precheck 1.7.2;
dry-run sin cambios; copia exacta y append de journal; idempotencia de fix;
confirmación/inactividad obligatorias; unidades terminadas/ajenas rechazadas;
fallo de verify no reimportable; artefacto/respaldo cambiado; corrupción/truncado;
pending no autorizado; running correcto en reconcile; bloqueo por defecto;
diferir inciertas; ejecución por destino; versión no admitida; fallo de lock;
cliente activo; interrupción de validación; hashes/precheck ajenos rechazados; parser real de resume con selectores nuevos.

Las pruebas de recuperación usan archivos y cadenas SHA-256 reales con adaptadores
de Zimbra, permisos POSIX y locks simulados. Las pruebas heredadas cubren formatos,
TGZ, traversal, integridad, capacidad/inodos, progreso y timeout.
No equivalen a demostrar locks reales ni deduplicación contra mailboxd.

Pendiente antes de promoción: suite completa en Ubuntu exacto con flock real,
prueba SIGINT/SIGKILL y reinicio, clientes huérfanos, actividad REST del servidor,
filesystem lleno, permisos propietarios y extracción/desencriptado representativo.
Validar en laboratorio el mismo TGZ dos veces y tras corte durante importación,
con correo nuevo, en build/patch exacto Zimbra 10.1 y si aplica 8.8. No asumir
que Zimbra 10 sin build es compatible con cualquier entrada de la matriz.

El modo lab y requisito de checkpoint heredados no se retiran. La aceptación
de planes anteriores no convierte una RC en producto certificado para producción.
No se implementó supervisión systemd ni rollback lógico de mensajes.
La corrección de reconcile refleja estados, no verifica contenido histórico.

Repetir pruebas desde el paquete extraído en Ubuntu:
`python3 -B -m unittest discover -s tests -q`.
Antes de importar: revisar RECUPERACION-DE-EJECUCION.md y matriz vigente.
