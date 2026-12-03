# Revisión Bash del bundle 1.2.0-rc1

La suite de integración comprobó sintaxis Bash en el payload temporal. Se
ejecutó ShellCheck 0.9.0 sobre los 56 scripts públicos en scripts/ con revisión
de archivos source, sin diagnósticos. El paquete de Ubuntu se extrajo en un
directorio temporal de Ubuntu WSL. Los motores Bash seleccionados mantienen
su propio historial y evidencia de lint.
