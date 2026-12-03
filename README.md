# Segurinfor Zimbra Tools 1.2.0-rc1

Herramientas independientes en Bash y Python para respaldar y restaurar cuentas y mensajes de Zimbra OSE/FOSS en Ubuntu. Este prelanzamiento distribuye los motores fijados en la [composición](dev/bundle/releases/1.2.0-rc1.json).

| Función | Versión |
| --- | --- |
| Respaldo de cuentas y configuración | 3.2.0 |
| Respaldo de buzones | 2.5.4 |
| Restauración de cuentas | 2.0.10 |
| Restauración de mensajes | 1.8.0-rc2 |
| Restauración de configuración global | 1.0.13, estado NO PROBADA |

Las pruebas de integración del candidato se ejecutaron en Ubuntu WSL. El equipo mantenedor informa migraciones exitosas con el bundle completo. La evidencia operativa y los datos de clientes se conservan de forma privada. Consulte el informe incluido para conocer los controles reproducibles y los límites por perfil.

Descargue el instalable y su checksum desde Releases. Dentro del ZIP, consulte la guía de instalación, el informe de validación y la operación por fases. Los ejemplos usan datos ficticios. La restauración de mensajes está restringida a laboratorio por el motor.

Para reproducir el ZIP desde este árbol:

    python -B dev/bundle/build/release_bundle_110.py build --definition dev/bundle/releases/1.2.0-rc1.json
    python -B dev/bundle/build/release_bundle_110.py verify --definition dev/bundle/releases/1.2.0-rc1.json

Las fuentes del bundle llevan MPL-2.0 según sus cabeceras y avisos. Consulte [LICENSE](LICENSE) y [NOTICE](NOTICE). Zimbra es una marca de sus titulares.
