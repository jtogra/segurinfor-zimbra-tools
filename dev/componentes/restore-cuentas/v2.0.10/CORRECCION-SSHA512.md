# Corrección SSHA512 y resume compatible — 2.0.3

Problema: el validador 2.0.2 excluye SSHA512 usado en respaldos Zimbra. Entrada:
userPassword sensible V3 verificado, nunca contraseña original. Salida: aceptación
del esquema SSHA512, transmisión intacta por pipe y verificación privada posterior.
No convertir, recalcular ni reemplazar credenciales por una contraseña conocida.

Cambio mínimo: ampliar la lista permitida SSHA/SHA/SSHA256/SHA256 con SSHA512.
Mantener límites y alfabeto seguro para batch; para SSHA512 comprobar base64
canónico y longitud decodificada mayor de 64 bytes (digest SHA512 y sal no vacía).
Esquemas anteriores conservan su contrato. No incorporar otros esquemas sin evidencia.

Reanudación: permitir únicamente manifiestos 2.0.2 y 2.0.3 con schema actual,
run_id y hash de job intactos. Verificar respaldo, plan, selección, destino y UUID
como antes; no editar manifiestos o journals del operador. Mantener version de
creación original y registrar last_engine_version=2.0.3 y eventos del motor actual.
No permitir adoptar 1.x, 2.0.0 o 2.0.1. Misma configuración original, sin nuevos flags.

Fases: integridad → cargar trabajo compatible → preflight → verificar propiedad
por UUID → omitir etapas completas tras comprobación → aplicar hash pendiente →
componentes/listas → estado final original. Preservar bloqueo en fallos y journal.
Sin nueva corrida ni repetición de ca. No se debilitan permisos ni se cambian COS.

Pruebas locales con fixtures ficticios: SSHA512 de longitud total 105, lectura y
apply por pipe sin argv/log, base64/sal inválidos rechazados, compatibilidad de
resume 2.0.2 tras fallo del hash y rechazo de otras versiones o datos alterados.
Conservar documentación completa e historial y artefactos anteriores; LF/sin BOM.
No se ejecutan cambios remotos. Rollback del código conserva fuentes anteriores;
no volver al lector 2.0.2 para continuar SSHA512 ni borrar objetos/journal.

Fuente primaria revisada 2026-10-28 (hora Ecuador): guía Zimbra 8.8.11, sección
Internal Authentication Mechanism, que documenta userPassword como SSHA512:
https://zimbra.github.io/adminguide/8.8.11/adminguide-8.8.11.pdf
Verificación de login real y compatibilidad de build destino siguen pendientes;
comparar hash almacenado no demuestra contraseña original ni fortaleza de política.
