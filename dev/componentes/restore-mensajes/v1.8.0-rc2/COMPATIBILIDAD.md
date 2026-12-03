> Actualización 1.7.4-rc1: ver RECUPERACION-DE-EJECUCION.md para fix,
> resume --defer-uncertain y resume --account. La excepción de compatibilidad
> admite planes/prechecks clásicos 1.7.2-rc1 intactos. Tras fix el journal requiere
> este motor. Las instrucciones generales anteriores se mantienen salvo esa
> excepción explícita. No amplía soporte productivo ni certifica duplicados.

# Compatibilidad y procedencia

La candidata parte de 1.7.7-rc1 e integra la interfaz de 1.8.0-rc1. Los planes
nuevos usan `schema=zimbra-mailbox-restore-plan-v1` y `tool_version=1.8.0-rc2`.
Los lectores reconocen el mismo esquema de 1.7.2-rc1, 1.7.4-rc1, 1.7.5-rc1,
1.7.6-rc1, 1.7.7-rc1 y 1.8.0-rc1 con el hash original. La lectura de estado
verifica la pertenencia del journal al plan. Consulta la evidencia por operación en
[validación](VALIDACION-1.8.0-RC2.md) y conserva el motor de origen para reanudaciones reales.
La matriz config/restore/mailbox-compatibility-v1.json conserva sus perfiles;
solo cambia la etiqueta release, no amplía sistemas/builds/roles.

Ubuntu Linux con Python >=3.10. Solo laboratorio, nodo único mailbox y edición FOSS
según regex exactas. Destino registrado: 10.1.20.GA.4876 UBUNTU24_64 FOSS, Ubuntu
24.04, x86_64/amd64. Orígenes registrados: 8.8.15 GA4179 UBUNTU20_64 P45/P46/P47
y 8.8.15 GA3869 UBUNTU18_64 P45. Migración cruzada experimental, requiere flag.
Zimbra 8.8 es heredado; esta herramienta no resuelve soporte ni exposición del
origen. Mantenerlo aislado según alcance y migrar con checkpoint verificable.

Formatos backup: 2.0.0 legacy REST TGZ schema2, 2.2.0-rc1/2.2.1-rc1,
2.3.0-rc1/2.4.0-rc1 y 2.5.0/1/2/3-rc1, 2.5.4 account-bundle-v1.
2.5.x exige schema3, RUN_STATE complete y cuentas completas. Copia parcial
física exige --mapped-only junto a mapa y metadatos globales originales.
2.0.0 usa sidecars; otros requieren catálogo según contrato original.
SHA-256 demuestra integridad respecto de metadatos, no procedencia autenticada.
La excepción unsigned es explícita y solo de laboratorio. No se importa configuración,
contraseñas, privilegios, contactos, calendarios, tareas, filtros, firmas ni etiquetas.

Fuentes primarias consultadas 2026-10-30 para descubrimiento de volúmenes:
- https://zimbra.github.io/documentation/zimbra-10/adminguide.html
- https://zimbra.github.io/adminguide/8.8.15/adminguide-8.8.15.pdf
- https://wiki.zimbra.com/wiki/How_to_move_data_between_volumes_without_HSM

El parser estricto de zmvolume -l exige Volume id/type/path. La salida de builds
reales, DB, GPG y restauración integral permanecen pendientes de laboratorio.
