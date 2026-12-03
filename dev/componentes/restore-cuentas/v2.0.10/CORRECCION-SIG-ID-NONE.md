# Restaurador2.0.5 — preferencia explícita sin firma

2026-10-29, Ecuador. Problema: 2.0.4 exige mapear a objeto de firma el UUID reservado
11111111-1111-1111-1111-111111111111. Zimbra lo define como ZmIdentity.SIG_ID_NONE,
no como firma faltante. Entradas: preferencias y firmas V3 verificadas, mapa UUID
de journal y cuentas propias. Salida: referencia real traducida o marcador NONE
conservado literalmente, con lectura posterior. No fabricar/eliminar firmas.

Flujo: validar respaldo → comprobar propiedad/UUID → verificar firmas existentes
o crearlas si faltan → traducir referencias reales → conservar NONE en preferencias
de cuenta/identidad → verificar → completar etapa → continuar corrida original.
Si un objeto de firma declara ese ID reservado, rechazarlo; no interpretar el
marcador como contenido. Otros IDs desconocidos siguen fallando. No vaciar ni
reasignar una referencia huérfana sin evidencia. No cambia estado ni credenciales.

Admitir resume de2.0.2/2.0.3/2.0.4/2.0.5 con todas las comprobaciones existentes,
sin alterar plan, backup, job ni UUID guardados. Preservar la firma ya creada por
la corrida y mapear como antes; NONE no genera entrada ficticia en el mapa.
Sin cambios mutantes sobre cuentas ajenas o servidores durante desarrollo.
Rollback de código conserva versiones anteriores; no borrar datos ni journals.

Pruebas: firma real más replyNONE, defaultNONE más replyreal, ambasNONE sin firmas,
identidadesNONE, desconocidos rechazados y sentinel prohibido como objeto, mapeo
journal previo reutilizado, verify y resume2.0.4 sin recreaciones. Fixtures dejan de
usar el UUID reservado como ID ficticio de firma real. LF/sinBOM, guías completas
e historial acumulado; integración Zimbra real pendiente.

Fuente primaria oficial consultada2026-10-29, constante SIG_ID_NONE:
https://raw.githubusercontent.com/Zimbra/zm-web-client/develop/WebRoot/js/zimbraMail/mail/model/ZmIdentity.js
Revisada por lectura HTTP; no se ejecutó ni incorporó fuente JavaScript externa.
