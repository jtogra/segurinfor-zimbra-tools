# Corrección de sección members de gdl — restore-cuentas 2.0.2

2026-10-29 UTC. Problema: zmprov gdl imprime atributos y después una línea vacía,
el marcador literal members y direcciones sin prefijo de atributo. El lector 2.0.1
rechaza esa salida válida, tanto en el backup como potencialmente al consultar
destino. No es corrupción ni justifica editar el respaldo original.

Entradas no confiables: .attrs/.members V3 con SHA verificado y respuestas gdl.
Salidas: atributos separados de miembros, conjuntos validados y errores por
discrepancias o cola inválida, sin imprimir direcciones ni contenido en logs.

Flujo: solo contexto lista → detectar una sección members precedida por línea
vacía → interpretar prefijo con lector estricto → validar toda dirección de la
cola → contrastar con zimbraMailForwardingAddress si aparece y con .members para
el backup → conservar miembros sin duplicación. Sin marcador sigue aceptando el
formato previo. En consultas gdl filtradas puede no estar el atributo de miembros;
el pie válido proporciona ese conjunto sin tratarlo como comandos.

No ignorar líneas desconocidas en cuentas/firmas/hashes ni recortar una cola con
datos no válidos. Una segunda sección, cola con atributos/comandos, divergencias
o marcador mal ubicado detienen la lectura. Integridad y checksums se mantienen.
Campos/opciones, privilegios, reglas locked/lockout, skip y seguridad no cambian.

Implementación independiente bajo v2.0.2; versiones y ZIP previos conservados.
No se reanudan journals de otra versión; para el fallo de preparación mostrado no
se llegó al apply. Si hubo corridas mutantes previas, conciliar sus UUID antes de
iniciar otra. Rollback del programa vuelve al release previo sin borrar objetos
ni evidencia. No se ejecuta código de servidor durante el desarrollo.

Pruebas: gdl completo/filtrado/vacío, CRLF, duplicados normalizados, ausencia de
pie, error de cola, marcador repetido, discrepancia atributo/pie/.members, cuenta
genérica sigue estricta, plan/restore/verify con fixture representativo y hash del
backup intacto. Documentación completa e historial incluidos; LF/sin BOM.

Referencia primaria revisada 2026-10-29 UTC: método dumpGroup de ProvUtil.java,
https://raw.githubusercontent.com/Zimbra/zm-mailbox/develop/store/src/java/com/zimbra/cs/account/ProvUtil.java
Se revisó formato de salida, sin incorporar fuente Java al componente. Integración
contra la build concreta de Ubuntu/Zimbra permanece pendiente.
