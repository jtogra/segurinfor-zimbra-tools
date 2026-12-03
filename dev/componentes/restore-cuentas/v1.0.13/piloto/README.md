# Prueba individual de restauración — cuenta 00000001

Problema: validaciones remotas de N cuentas demoran antes de probar la creación.
Objetivo: prueba explícita SOLO de 00000001 mediante motor confiable 1.0.13.
Entrada: árbol V3 completo (no modificar), motor local, destino, checkpoint y gate.
Flujo: verificar respaldo íntegro → seleccionar inventario de cuentas EN MEMORIA →
preflight → exigir ausencia de la cuenta → plan individual con selección vinculada →
mostrar ruta/hash/resumen → con --execute pedir confirmación y ejecutar ese ámbito.
No usa planes de N cuentas ni modifica sus archivos; plan nuevo privado. El plan
individual no debe ejecutarse directamente con el CLI general que carga N cuentas.
Las dependencias se consultan para esta cuenta y se reutiliza el resto de lógica de
1.0.13. Se mantiene comprobación completa de integridad LOCAL del respaldo; no hay
bypass del hash ni del destino. La selección es fija, no acepta otro ID o dominio.

Salidas: plan privado, journal NUEVO con nombre único bajo work-root de prueba,
eventos bajo /opt/backup_tools/logs/restore. La tabla de acciones solo expone ID.
Sin hashes por defecto: la cuenta se deja locked con secreto aleatorio no entregado.
Con --restore-password-hashes (y aceptación de riesgo si aplica) puede recuperar
active del origen; revisar antes de usar en entorno con correo real. Puede crear
alias, firmas, identidades y membresías de esa cuenta; no cambia COS/dominios/global
ni otras cuentas. No restaura mensajes. Cuenta preexistente: aborta, no modifica.
El nombre de COS ya existente no prueba equivalencia de políticas ni atributos.

Modo por defecto: plan sin cambios. --execute requiere checkpoint/aprobador/ventana
reales y luego confirmación manual hash con tres intentos. Límite hasta dos acciones
contadas (cuenta+hash), no dos llamadas internas; parada al primer error.
Mantener ventana coordinada: no hay bloqueo exclusivo frente a otros administradores.
No garantiza reparar partial; no borrar cuenta/journal para reintentar a ciegas.
Ante fallo preservar evidencias y comprobar cuenta antes de elegir conciliación o
rollback con checkpoint. No revierte cambios de servidor al retirar la herramienta.
Root en Ubuntu destino; Python 3.8+ y motor1.0.13/FOSS10.x. Candidato de laboratorio,
no probado en Zimbra real. Fuentes LF/sin BOM. No almacenar datos reales en Git.

```bash
python3 prueba_cuenta_00000001.py --engine /ruta/confiable/motor1.0.13.py --backup-dir /ruta/absoluta/respaldo
python3 prueba_cuenta_00000001.py --engine /ruta/confiable/motor1.0.13.py --backup-dir /ruta/absoluta/respaldo --execute --checkpoint-id ID_REAL --approver OPERADOR_REAL --window-id VENTANA_REAL
```

No restaura hashes sin añadir --restore-password-hashes; si proceden de texto claro
se requiere --accept-plaintext-password-hash-risk. El checkpoint debe ser coherente,
recuperable y verificado externamente: el motor solo exige ID no vacío.
No se usa el journal cuentas.jsonl de la corrida completa. Regenerar un plan completo
tras cambios si se continúa con el motor general, y revisar skip de la cuenta piloto.

Validación local: seis pruebas correctas de selección, preservación del inventario, plan sin restore, selección/hash vinculados, journal propio, cuenta existente y dependencias bloqueadas/alcance ajeno. Sintaxis y gramática 3.8 verificadas; Ubuntu/Zimbra no probados. El motor no fue modificado.

Actualización del piloto 1.0.2: requiere motor 1.0.13 con pipe recreado como zimbra. Ejecutar test-batch-input antes de --execute. No cambia selección, journal ni gates.

Piloto 1.0.2 requiere motor1.0.13: test-password-policy --cos default antes de --execute. Generación según política numérica, COS destino desde creación, sin cambiar políticas.
