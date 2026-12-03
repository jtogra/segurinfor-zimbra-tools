# Instalación de restore-configuracion

NO PROBADA: no se ha ensayado la restauración de configuración.

1. Verificar ZIP/checksum e instalar 1.2.0-rc1 en paralelo siguiendo INSTALACION.md de la raíz.
2. Auditar con szt-permisos; no aplicar correcciones globales sin revisar el plan.
3. Python 3.10+, Bash/útiles Linux según motor,
   instalación Zimbra existente y versión/build exactos admitidos. No instalar Python.
4. Como root, preparar config/restore-configuracion/1.2.0-rc1 y scripts del componente nuevos.
   Copiar config/variables.example.sh a variables.sh sin sobrescribir configuraciones.
   Restauración: carpeta 0700, archivo0600 root. Backup: carpeta root:zimbra0750,
   archivo root:zimbra0640 o zimbra0600, nunca escritura de terceros.
5. Copiar examples/fases completo al directorio operativo versionado propuesto en
   la guía global. Propiedad root, lectura del operador; ejecutar con bash.
6. Editar valores ficticios, verificar --version y --help desde la entrada pública.
7. Pruebas de restore solo con checkpoint real, ventana, aprobador y cuenta piloto.

Rollback de código: ejecutar release anterior para operaciones nuevas; terminar
operaciones existentes con su motor original. Esto no revierte datos ni permisos.
Recuperación de contenido desde checkpoint externo; conservar journal y evidencia.
No instalar cron, cambiar current, borrar respaldos ni corregir datos automáticamente.
