# Validación de backup-cuentas 3.2.0

La suite local usa Bash, GNU tar y archivos ficticios. Cubre reanudación selectiva,
detección de cambios por UUID, corrupción, simulación de solo lectura, bloqueo,
hashes de contraseña y terminación entre checksum y archivo. La prueba GPG
heredada simula el contenedor; no verifica criptografía ni llaves operativas.

Pendiente en laboratorio real: origen Ubuntu y Zimbra OSE 8.8.x o 10.1.x con
versiones, patch y topología documentados. Medir consultas adicionales y ventana
de respaldo. Repetir con destinos de producción representativos, incluyendo
filesystem, bloqueo, capacidad, cifrado GPG real y extracción/restauración aislada.
Comparar inventarios, roles, metadatos, configuración, compatibilidad del lector
y tiempo de recuperación. Documentar evidencia y diferencias por combinación.

## Evidencia histórica de la base 3.1.2

# Validación de backup-cuentas 3.1.2

Fecha: 2026-10-28, Ecuador. Candidato para laboratorio, sin acceso a Zimbra real.

## Entorno y pruebas ejecutadas

Ubuntu WSL local, GNU tar 1.35, Python 3.12.3, ShellCheck 0.9.0. Las pruebas usan
funciones reales del motor con respuestas ficticias de zmprov y temporales privados
en /tmp. No consultan el servidor ni contienen contraseñas/hashes de usuarios reales.
Esta vez sí se usó WSL para probar permisos POSIX y extracción; no fue sesión SSH.

```bash
python3 -m unittest discover -s dev/componentes/backup-cuentas/v3.1.2/tests -v
```

Resultado como root en WSL: **12 pruebas correctas, ninguna omitida**. Adicionalmente
se ejecutaron 3 pruebas como usuario UID 1000: metadatos root sin cambiar propietario
del staging, publicación externa conservando propietario del productor y rama GPG
simulada. Las 3 fueron correctas. Una ejecución previa de la suite antes de ampliar
casos también comprobó el contexto sin privilegios; no sustituye estas evidencias.

Cobertura:

- UID/GID 0:0 y permisos privados de todos los miembros TAR.
- Hash ordinario0600 y directorio0700 tras extracción root real en Linux.
- Staging sigue perteneciendo al productor, sin chown/root/sudo en la captura.
- Bytes y SHA internos de todos los archivos son iguales al staging.
- Manifest version 3.1.2/schema 1.1 y declaración archive_file_attributes.
- Publicación/sidecar SHA externo y limpieza del staging de esa corrida.
- Fallo de TAR impide publicación; .part existente no se sobrescribe.
- Rutas fuera de la corrida y TAR noGNU rechazados.
- Rama GPG simulada conserva los mismos metadatos TAR. No prueba cifrado real.
- Sintaxis/ayuda de 3 entradas, opciones inválidas y gates 8.8/10.1/Network Edition.
- Lector restore-cuentas 2.0.3 acepta el conjunto extraído y hash SSHA512 ficticio
  con permisos root; esta integración requiere ese componente en el árbol fuente.

`bash -n` y ShellCheck `-x -P SCRIPTDIR` se aplicaron al motor, ambos launchers y
fixture. Las advertencias detectadas se corrigieron separando asignación/readonly
y retirando una variable de seguimiento sin lecturas. Dos exclusiones puntuales
documentadas: SC2016 para formato literal de dpkg-query y SC2094 porque SHA256SUMS
se excluye de la entrada del pipeline que lo escribe. No exclusiones globales.

ShellCheck se obtuvo del paquete Ubuntu firmado/verificado por APT, versión 0.9.0-1,
se extrajo como dependencia local de pruebas; no se instaló globalmente ni se
incluye en la entrega. No se requiere Python ni ShellCheck para ejecutar el motor.

ZIP verificado contra archivos fuente, CRC, hashes internos/externos, UTF-8/LF y
sin BOM. Scripts del paquete de software legibles/ejecutables 0755; no confundir con
los permisos privados 0600/0700 que el motor publica dentro del backup de datos.

## Matriz y límites

| Combinación | Resultado |
|---|---|
| Ubuntu WSL/GNU tar 1.35, fixture V3 | Metadatos, contenido y extracción probados |
| UID 1000 como productor, UID 0 como extractor | Contrato probado con datos ficticios |
| Lectura con restore-cuentas 2.0.3 | Integración local correcta |
| Origen Zimbra8.8.x OSE/FOSS | Gate probado con texto ficticio; captura real pendiente |
| Origen Zimbra10.1.x OSE/FOSS | Gate probado con texto ficticio; captura real pendiente |
| Otra rama, NetworkEdition, Carbonio | Fuera del alcance/rechazado por gates |
| GPG y claves reales | Pendiente; la rama de pruebas usa sustituto explícito |
| Filesystem NAS/root-squash/noPOSIX | No certificado; usar preparación POSIX compatible |
| Backup ya publicado3.1.1 | No se modifica; puede requerir preparación acotada previa |

## Prueba de aceptación antes de desplegar

1. Registrar build Zimbra/Ubuntu y rol, capacidad/inodos, versión de GNU tar y
   permisos de rutas del productor. Revisar GPG y custodia o autorizaciones sin GPG.
2. Instalar release completo, conservar anterior y ejecutar --dry-run como zimbra
   con wrapper de la rama exacta. No usar root para el productor.
3. Capturar un laboratorio autorizado; verificar salida0, manifest/conteos, logs,
   hashes/checksums externos, lectura de TAR y copia custodiada externa.
4. Como root, revisar tabla/rutas/enlaces y extraer en carpeta nueva 0700. Confirmar
   root:root 0600 en hashes, root:root 0700 en directorios e integridad SHA256SUMS.
5. inspect y plan con restaurador compatible; aplicar muestra autorizada, verificar
   hash en privado, estados, personalizaciones y autenticación/correo por separado.
6. Ensayar fallo de captura/espacio/interrupción y gestión de staging en laboratorio;
   no borrar evidencia real ni atribuir consistencia global al export lógico en línea.

No declarar producción ni recuperabilidad solo por pasar esta suite o un exit0.
Rollback: fuentes previas intactas; volver al motor previo para nuevas capturas,
sin reescribir backups, corridas restore ni objetos del servidor.
