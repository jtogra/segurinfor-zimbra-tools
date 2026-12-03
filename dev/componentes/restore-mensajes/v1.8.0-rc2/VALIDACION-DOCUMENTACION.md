# Validación documental — 2026-11-12

## Alcance

Revisión de README.md, GUIA-DE-USO.md, ejemplos en examples/fases/, diseño e historial
para 1.7.4-rc1, más estándar general añadido al AGENTS.md raíz. No cambia motor,
matriz, compatibilidad, versión, composición o paquetes generados. No se accedió a
servidores ni se ejecutaron importaciones, fixes mutantes o recuperación externa.

## Comprobaciones realizadas

- Contraste de fases/opciones y errores con build_parser, match_compatibility,
  build_plan, verify_plan, reconcile_plan, restore_operation, restore_retry y
  restore_progress. Especial atención a flags de laboratorio, verify que anexa
  estados, reconcile que puede devolver 0 con pendientes y excepción de planes 1.7.2.
- Comprobación de opciones estáticas presentes en scripts de las seis fases contra
  argparse del motor; parseo de plan full y last-n-days con N=8 sin ejecutar Zimbra.
- Revisión de referencias coherentes PLAN/PRECHECK/JOURNAL/WORK_ROOT por operación,
  plantilla sin PII, confirmación manual y exclusión de limpieza automática.
- Enlaces relativos de README/guía y archivos referenciados presentes.
- UTF-8 sin BOM y LF en documentación nueva/modificada, ejemplos e instrucciones raíz.

## Comprobaciones no ejecutadas

bash -n se intentó con Git Bash, pero Windows bloqueó la creación del objeto MSYS
con NtCreateDirectoryObject 0xC0000022. WSL tampoco está accesible (E_ACCESSDENIED).
ShellCheck no está instalado en el entorno. No se solicitó elevación ni se alteró
el sistema para superar estas restricciones. La revisión estática de opciones y
texto NO sustituye análisis de sintaxis Bash, ShellCheck o ensayo operativo.

Antes de utilizar los ejemplos, completar en Ubuntu de laboratorio desde
examples/fases/ (sin ejecutar importaciones durante estos controles):

```bash
for script in *.sh comun.bash variables_restauracion.example.txt; do
  bash -n "$script" || exit 1
done
shellcheck -s bash -x ./*.sh ./comun.bash ./variables_restauracion.example.txt
```

Después, ensayar con fixtures/motor simulado: configuración ausente/no confiable,
propietario/permisos/rutas inválidos, dependencias ausentes, versión incorrecta,
full/N días, salida preexistente, falta de espacio, interrupción y reejecución.
La rama mutante del flujo, locks y permisos reales requieren laboratorio Ubuntu
con las versiones declaradas; quedan no verificados por esta revisión documental.
No se declara listo para producción ni validación integral de contenido/duplicados.

## Entrega y rollback

Cambios en fuentes del componente, no en deploy/. No se construyó un bundle ni se
sobrescribieron ZIP/checksums publicados. La próxima compilación debe incluir estos
documentos/ejemplos y comprobar contenido, inventario y hashes en el ZIP según AGENTS.
La puerta documental general queda como instrucción obligatoria de revisión;
no se modificaron los constructores para afirmar un bloqueo automatizado nuevo.
Rollback documental: revertir únicamente estos cambios tras revisarlos, preservando
modificaciones previas del usuario y evidencia operativa; no tocar journals reales.
