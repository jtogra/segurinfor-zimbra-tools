Fuente local: dev/componentes/restore-cuentas/v1.0.13/restaurar_configuracion_cuentas_zimbra10.py
SHA-256 original: 6fc9d456da0553fa06b660e816c22eabd60cbe9d87329d3a0adb748f526dc3e6
Se conservaron funciones de lectura/validación, política CSPRNG y EventLog; sin CLI/importación amplia de V1.

2.0.3: validador SSHA512 agregado localmente; no se incorpora codigo externo.
Compatibilidad de journal 2.0.2 acotada y documentada en CORRECCION-SSHA512.md.

2.0.4: generacion sin usuario y motivos de rechazo permitidos con retry acotado.
Sin codigo Java externo; referencia y limites en CORRECCION-PASSWORD-CREACION.md.

2.0.5: manejo contextual de SIG_ID_NONE segun constante oficial del cliente.
No se incorpora fuente JavaScript; ver CORRECCION-SIG-ID-NONE.md.

2.0.6: credencial ausente diferenciada de hash invalido y contencion segura.
Ver CORRECCION-HASH-AUSENTE.md; no se incorporan fuentes externas.

2.0.7: cambios locales de reanudación por journal e identidades pendientes. Conserva
el lector local y los módulos hermanos; sin dependencias nuevas ni código descargado.

2.0.8: módulo local progreso.py y contexto de eventos; observador con biblioteca
estándar threading, sin dependencias externas ni cambios del protocolo Zimbra.

2.0.9: consolidado.py local, clasificación de cierre y emails autorizados; sin
dependencias nuevas ni cambios de la política de escritura del directorio.
