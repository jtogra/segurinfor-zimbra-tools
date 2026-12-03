# Compatibilidad por rol

Backups Python3.8.x o superior; CPython3.8.10 real comprobado en laboratorio Windows
para sintaxis, importación, CLI y funciones con fixtures. POSIX se prueba por separado
con Ubuntu24.04/Python3.12; ensayo completo de Ubuntu20.04/Python3.8/Zimbra real pendiente.
Restore requiere Python3.10+; se prueban3.10/3.12 según VALIDACION.md. No se instala
Python ni se exige actualizar un origen heredado.

Matrices/formatos nativos siguen vigentes: no asumir compatibilidad entre builds.
Backup cuentas distingue series8.8/10.1; mensajes usa perfiles_zimbra.tsv. Restore
mensajes acepta solo perfiles exactos de config/restore/mailbox-compatibility-v1.json,
nodo/rol/OS registrados, laboratorio y flags explícitos. No etiquetar producción lab.
Restore cuentas necesita dominios/COS existentes, no restaura configuración global.
Restore configuración1.0.13: NO PROBADA, sin garantía operativa por estar en el ZIP.

3.2.0 produce configuraciónV3; lector2.0.10 conserva su esquema. 2.5.4 genera mensajes
account-bundle-v1; lector 1.8.0-rc2 usa las filas de la matriz declarada. Modo parcial recupera cuentas OK con
--recover-ok-accounts explícito; declara excluidas, bloquea corrupción de cuentas OK.
Los lectores de mensajes validan versiones previas de esquema compatible con su hash original. Conserva el motor de origen para reanudación operativa. Cuentas reanuda las versiones documentadas por 2.0.10. No confundir AST o --help con restore probado en servidor real.
