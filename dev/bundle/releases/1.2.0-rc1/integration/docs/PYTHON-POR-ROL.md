# Política Python

| Entrada | Mínimo |
|---|---|
| szt-backup-cuentas | 3.8 |
| szt-backup-buzones | 3.8 |
| szt-restore-cuentas | 3.10 |
| szt-restore-configuracion | 3.10 |
| szt-restore-buzones | 3.10 |

No modificar /usr/bin/python3, update-alternatives, repositorios ni pip global.
El builder/verificador de la estación moderna usa Python3.10+; no se ejecuta en
origen. Backup cuentas es Bash; el launcher es Python. Los helpers de mensajes
usan biblioteca estándar3.8. No se cargan motores modernos al resolver backups.
Intérpretes de prueba aislados oficiales no se distribuyen dentro del bundle.
Validación real3.8 en Windows no reemplaza prueba POSIX/Zimbra del origen.

Como zimbra, comprobar python3 --version antes de operar. Los ejemplos invocan
python3 tanto para launcher como para helpers heredados; conservar la misma
resolución de python3 en PATH, sin alternar un intérprete nombrado distinto.
