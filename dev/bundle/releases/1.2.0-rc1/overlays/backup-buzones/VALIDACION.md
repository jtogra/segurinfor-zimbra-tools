# Validación de backup-buzones

Fecha: 2026-10-31.

Python3.8.10 real: 8 pruebas de compatibilidad y 6 casos de lógica de backup aprobados. Integración verifica productor2.5.4 frente al lector1.7.1-rc1. Sin captura de buzones reales.

Integración global:69 pruebas aprobadas sin omisiones en Ubuntu24.04.4 /
Python3.12.3, con fixtures ficticios. Sintaxis Bash y ShellCheck de ejemplos
sin diagnósticos. Evidencia global y límites en docs/VALIDACION.md del release.

No instalado ni ejecutado contra Zimbra real. Pendientes las pruebas operativas
con versiones/builds exactos de Ubuntu y Zimbra, capacidad, cifrado cuando
corresponda y recuperación desde checkpoint. Python3.8/3.10 se ejercitaron
realmente en Windows; sus rutas POSIX nativas siguen pendientes.

No constituye aceptación de producción. Mantener planes y journals por
operación y release; no borrar evidencia ni asumir que cambiar código revierte
datos. Usar la guía de recuperación del release y checkpoint probado.
