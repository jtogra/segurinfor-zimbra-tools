# Recuperación y rollback

Antes de restore: destino exacto, alcance, aprobador, ventana y checkpoint recuperable
real. Identificador no crea snapshot. Retener journal/reportes privados y controlar
espacio/inodos. Ante resultado incierto detener; no borrar journal para reintentar.

Rollback de contenido: runbook del snapshot/backup externo, responsable y ventana;
no hay eliminación selectiva automática de mensajes. Validar correo, autenticación,
cola, carpetas y adjuntos tras recuperación. No afirmar éxito solo por exit0.
Rollback de código conserva releases y config; operaciones siguen con su motor.
Rollback de permisos solo por journal del helper exacto, sin trabajos simultáneos.
No hay purga/retención/borrado automático. Usar originales protegidos para evidencia.
