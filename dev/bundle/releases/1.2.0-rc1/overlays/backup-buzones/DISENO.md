# Diseño de integración — backup-buzones

Candidata de laboratorio; no certifica restauración en un servidor real.

Problema: fases repetibles y rutas persistentes. Entradas: configuración privada,
backup o selección ficticia reemplazada por alcance autorizado. Salidas: artefactos,
planes/reportes/journal privados según motor. Secuencia: preparar -> validar ->
planificar donde exista -> ejecutar autorizado -> verificar -> registrar/conciliar.
Separación root/zimbra, argumentos citados, fuente de variables propia revisada,
sin eval ni shell construido. Temporales del motor privados y cleanup; evidencia
persistente no se borra automáticamente. No sobrescribir operaciones/releases.
Fallo incierto de restore exige conciliación/checkpoint externo, nunca reintento ciego.

Contrato detallado de captura, consistencia, seguridad y recuperación en GUIA-DE-USO.md.
