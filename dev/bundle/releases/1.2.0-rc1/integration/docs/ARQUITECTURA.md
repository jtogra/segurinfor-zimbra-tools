# Arquitectura y flujo

Operador -> bin/szt-* -> common.runtime -> motor allowlist libexec -> datos/evidencia.
COMPOSITION.json es la única selección de versiones/tipo de motor/mínimo Python.
No eval, traducción silenciosa de flags, descarga de código ni importación de restores
al ejecutar backups. Configuración limita el motor1.x al scope configuration.

Código del origen conserva Bash y módulos Python3.8; destino usa Python3.10/3.12.
Config V3 -> cuentas2.0.10 con dominios/COS ya existentes. Configuración1.0.13 puede
planificar ese alcance pero es NO PROBADA. Mensajes 2.5.4 alimenta a restore-mensajes 1.8.0-rc2, solo mensajes;
no equivale a recuperar todos los objetos ni sistema completo. Cuenta/journal/source
se ligan al plan según contrato nativo; no intercambiar mecanismos de los motores.

Cifrado en backup GPG, transporte protegido y evidencia privada. Temporales propios,
publicación sin sobrescritura y bloqueos locales. No garantía transaccional global.
Ver DISENO de cada paquete y PROVENANCE.json para origen de bytes/hashes.
