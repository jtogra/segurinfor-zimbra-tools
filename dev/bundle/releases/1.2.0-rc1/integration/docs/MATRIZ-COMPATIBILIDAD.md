# Mantenimiento de la matriz de mensajes

Crear una copia externa nueva de configuracion/matriz-mensajes.json, root:root 0600.
Registrar versiones completas origen/destino, Ubuntu, arquitectura, edición, rol,
topología, componentes, formato de respaldo y resultado del ensayo representativo.
No usar datos reales ni credenciales en Git. Añadir un ID único sin modificar filas
usadas por planes previos. Mantener schema_version=1 y default_decision=blocked.

Cada fila necesita source_profile_id y source_version_regex coherentes con el
inventario, target_version_regex, target_os_id/version_id, arquitecturas, topology,
role, allowed_components, collision_policy y estado/entorno. Usar expresiones
acotadas: el ejemplo admite Zimbra 10.x FOSS, sin fijar build/patch, en Ubuntu 24.04.
Probar positivos y negativos (Zimbra 9/11, NE, otro SO/arquitectura/rol/topología).
No vaciar los campos de SO para eludir restricciones. Ubuntu 24.04.x usa VERSION_ID=24.04.

Pasar la ruta absoluta por --compatibility en las fases que lo requieren; conservar
la copia, hash y asociación con el plan. No cambiar la matriz durante una operación.
Ejecutar inspect, plan y precheck, revisar los resultados, realizar restauración
controlada y verificar/conciliar. Registrar fecha, alcance, errores y recuperación.
El estado experimental-lab-only no habilita producción; una futura habilitación
necesita cambios de código y pruebas, no solo editar el JSON.
