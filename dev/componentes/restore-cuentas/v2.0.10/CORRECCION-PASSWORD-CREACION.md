# Restaurador 2.0.4 — contraseña temporal y causas de rechazo

2026-10-29, Ecuador. COS observada: no permite usuario dentro de contraseña y
bloquea contraseñas comunes. El fallo de ca no demuestra cuál regla lo causó:
2.0.3 registra INVALID_PASSWORD pero pierde el motivo. No debilitar la COS.

Entradas: dirección validada, política COS consultada, salida Zimbra no confiable,
journal íntegro de corrida2.0.2/2.0.3. Salidas: secreto CSPRNG que no contiene el
localpart (comparación insensible a mayúsculas), motivo fijo permitido en eventos,
hasta3 intentos de creación únicamente ante rechazo por usuario/contraseña común.

Fases: comprobar propiedad → generar y validar categorías/longitud → rechazar
localmente coincidencia de usuario (hasta64 generaciones sin escribir) → ca por
pipe → clasificar solo línea ERROR INVALID_PASSWORD mediante frases conocidas →
si usuario/común, comprobar ausencia con ga antes de otro ca → hasta3 intentos →
UUID y postcondiciones de creación existentes → hash/componentes/estado final.

Nunca repetir tras timeout, error de conexión, código desconocido, rechazo de
longitud/categorías/regex ni cuenta presente/ambigua. No adoptar ni borrar objetos.
El filtro de contraseñas comunes del servidor es autoritativo; no se replica ni
se desactiva. Registro solo de códigos fijos y número de intento, sin respuesta,
secretos, nombres, patrones ni valores. Las credenciales originales no cambian.

Campo de trabajo/plan/schema sin cambios; admitir resume de2.0.2/2.0.3/2.0.4 con
las comprobaciones existentes de SHA, configuración, destino y UUID. Preservar
version original y registrar last_engine_version. Guía completa e historial por
release; LF/sinBOM. Fuente/paquetes previos conservados. No ejecutar servidor.

Pruebas: username corto/mixto y límite determinista de generador; clasificación
redactada; retry limitado y solo tras ausencia; cuenta presente y consulta fallida
detienen; sin reintento de otros errores; valores nunca en logs/argv/journal;
resume compatible. No se afirma probado contra Zimbra real. Rollback conserva
código anterior y evidencias, sin borrar ni recrear cuentas parciales.

Referencia primaria revisada2026-10-29: checkPasswordStrength/checkPasswordHasUsername
e isAsciiPunc de LdapProvisioning.java:
https://raw.githubusercontent.com/Zimbra/zm-mailbox/develop/store/src/java/com/zimbra/cs/account/ldap/LdapProvisioning.java
La documentación de develop orienta el comportamiento; la build destino debe
validarse en laboratorio. No se incorpora código Java externo al componente.
