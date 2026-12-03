# Diseño de integración — restore-configuracion

NO PROBADA: no se ha ensayado la restauración de configuración.

Problema: fases repetibles y rutas persistentes. Entradas: configuración privada,
backup o selección ficticia reemplazada por alcance autorizado. Salidas: artefactos,
planes/reportes/journal privados según motor. Secuencia: preparar -> validar ->
planificar donde exista -> ejecutar autorizado -> verificar -> registrar/conciliar.
Separación root/zimbra, argumentos citados, fuente de variables propia revisada,
sin eval ni shell construido. Temporales del motor privados y cleanup; evidencia
persistente no se borra automáticamente. No sobrescribir operaciones/releases.
Fallo incierto de restore exige conciliación/checkpoint externo, nunca reintento ciego.

# Política de contraseña de creación — 1.0.13 (2026-10-28)

Problema: INVALID_PASSWORD al crear; token_urlsafe(48) no garantiza puntuación ni
mínimos. Política observada del destino: longitud 10..64 y al menos una mayúscula,
minúscula, cifra y puntuación. No se conservó secreto fallido: no afirmar cuál faltó.
Entradas no confiables: política/UUID de COS consultada por gc, dominio/COS origen,
respuestas sanitizadas del motor. Salidas: contraseña temporal solo en memoria y
PIPE, etapa/código sin contenido, cuenta creada locked con COS destino explícita.
Flujo: resolver COS origen por nombre en destino o default del dominio si no hay
referencia explícita → consultar UUID y política → validar límites → generar con
secrets y mezcla SystemRandom → verificar localmente mínimos → ca con zimbraCOSId
UUID destino y locked → comprobar creación → continuar flujo existente.
Sin modificaciones de COS/dominio/global ni rebaja de restricciones. Contraseña
32 caracteres por objetivo (acotada a máximo permitido, mínimo exigido y conteos),
con al menos un carácter de cada clase, límites de trabajo 256 caracteres/contraseña.
MinAlpha y MinDigitsOrPuncs incluidos. Puntuación segura para parseLine: !@%+=_-.
Se rechazan patrones personalizados no vacíos AllowedChars/AllowedPunctuationChars:
no ejecutar regex externos ni inferir semántica Java con Python. Falla antes de ca
con código POLITICA_REGEX_REQUIERE_REVISION. Restricciones adicionales del servidor
siguen siendo autoridad final; no garantía completa frente a plugins/diccionarios.
Si el dominio no declara COS interna por defecto, usar COS default consultada del
destino; UUID de origen nunca se reutiliza directamente. Caché de política local a
la ejecución por selector COS; requiere ventana sin cambios concurrentes de políticas.
Sin nuevos temporales, secretos en argv ni logs; se conserva relay1.0.12 y sus límites.
Hash original es fase posterior separada: esta corrección no acredita que una
contraseña importada por hash cumpla política. Piloto sin hashes permanece locked.
Rollback de motor a 1.0.12 no revierte datos; cuenta parcial se concilia/checkpoint,
no se borra automáticamente. Validar primero piloto 00000001 con checkpoint real.

Fuentes primarias consultadas 2026-10-28:
https://zimbra.github.io/documentation/zimbra-10/config-guide.html
https://github.com/Zimbra/adminguide/blob/develop/cos.adoc
Reglas numéricas/regex COS documentadas; build exacta y prueba Zimbra pendientes.
