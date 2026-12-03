# Corrección de estado lockout — restore-cuentas 2.0.1

2026-10-28. Problema: el lector 2.0.0 excluye el estado válido lockout y rechaza
cuentas capturadas correctamente. Entradas: account.attrs V3 verificado y política
de estado final del trabajo. Salidas: inspect acepta lockout; journal/informes
conservan origin_state=lockout; el estado final destino es locked, con o sin hash.

Flujo: verificar respaldo → reconocer estado → crear locked → aplicar etapas →
mapear lockout a locked → verificar. No copiar temporizadores/contadores de intentos
fallidos del origen: un lockout temporal podría caducar y habilitar acceso. Esta
normalización conservadora aplica también a final_state=source y no afecta cuentas
preexistentes, cuya política sigue siendo skip. No modifica el backup ni la COS.

Consultar: https://zimbra.github.io/documentation/zimbra-10/config-guide.html
Revisión 2026-10-28: lockout impide acceso hasta vencer duración; locked impide acceso
sin esa caducidad automática; ambos permiten entrega de correo.

Implementar en nueva carpeta 2.0.1 conservando fuentes/ZIP 2.0.0. Guía completa,
contrato, diseño, conceptos e historial acumulado acompañan cada entrega. No se
reanuda un journal 2.0.0 con el motor nuevo: el contrato exige misma versión.
Usar nueva inspección/plan. Las cuentas ya existentes siguen sin modificarse.

Aprobación recibida: corregir implementación local; no ejecutar servidor. Pruebas
con fixtures ficticios: reconocimiento, inspect con retorno 0, origen conservado y
locked final incluso con hashes/source; estados desconocidos siguen rechazados.
Verificar LF/sin BOM, paquete/checksums. Ubuntu/Zimbra real sigue pendiente.
Rollback de programa: volver al release previo conservado, sin borrar estados ni
objetos. No hay mutación remota durante el desarrollo ni rollback automático de datos.
