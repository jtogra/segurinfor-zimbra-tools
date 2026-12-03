> Revisión vigente en [VALIDACION-1.8.0-RC2.md](VALIDACION-1.8.0-RC2.md).
>
> Antecedente 1.7.4-rc1: ver RECUPERACION-DE-EJECUCION.md para fix,
> resume --defer-uncertain y resume --account. La excepción de compatibilidad
> admite planes/prechecks clásicos 1.7.2-rc1 intactos. Tras fix el journal requiere
> este motor. Las instrucciones generales anteriores se mantienen salvo esa
> excepción explícita. No amplía soporte productivo ni certifica duplicados.

# Validación — 1.7.2-rc1

Fecha 2026-10-30. Ubuntu 24.04.4 LTS, Python 3.12.3, WSL2; Zimbra simulado.
Sin restauraciones ni cambios de servidor real. Se conservaron 1.7.0-rc1 y rc3.

Desde tests/ de este release:

```bash
python3 -B -m unittest test_restore_170 test_partial_recovery -q
```

Resultado: 61 pruebas en 54.722s, OK, una omitida: contrato con el productor de
backup, cuya fuente no se distribuye. Los 48 casos base cubren capacidad,
operación, journal, bloqueo, confirmación, pipeline, resume y formatos.
Los 13 nuevos cubren modo estricto, selección OK, exclusiones, failed/pending,
falta de artefacto incompleto, corrupción OK, marcador ausente, backup running,
conteos incoherentes, selección sin OK, conflicto mapped-only, cambio de snapshot
y ciclo restore/reconcile/resume sin repetir importaciones.

Fixtures ficticios, temporales privados, comandos Zimbra simulados. El runner
dev/tests/restore/test_restore_171.py ejecuta casos nuevos en proceso aislado para
no mezclar módulos entre releases. Compilación Python y UTF-8/LF sin BOM; el
empaquetador verifica CRC, manifest interno, igualdad con fuentes y checksum externo.
Caches excluidos. No se instaló ninguna dependencia adicional ni linter.

Pendiente: builds exactos Ubuntu/Zimbra de matriz, backup real sanitizado,
GPG real, cuotas/capacidad física, índices/staging reales, corte de postRestURL,
fidelidad de mensajes/carpetas/adjuntos y recuperación probada del checkpoint.
No producción ni rollback automático de mensajes.
