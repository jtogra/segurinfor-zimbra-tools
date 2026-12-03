# Validación 1.0.13 — 2026-10-28

Windows/Python 3.14.3. Motor: 72 pruebas ejecutadas,
71 correctas y una omitida POSIX. Diez pruebas de política y dos de integración
adicionales a las 60 anteriores. Se generan secretos solo de prueba, sin imprimirlos.
Cobertura: política observada, categorías garantizadas, máximos/mínimos combinados,
valores inválidos/ausentes, regex personalizados rechazados, política imposible,
COS de destino explícita/default de dominio, UUID destino en creación y bloqueo de
mutaciones ante política no soportada. test-password-policy no lee backup ni restaura.
Se mantiene regresión de pipes, errores internos, firmas/filtros, eventos y confirmación.

```text
python3 -B -m unittest discover -s tests -v
```

Compilación/gramática 3.8 verificadas, no ejecución real con Python 3.8. Ubuntu,
Zimbra/tmux y permisos POSIX pendientes. No se garantiza equivalencia de regex Java
ni restricciones/plugins no consultados; se falla cerrado para patrones explícitos.
Sin prueba real de creación1.0.13; no declarar listo para producción. ZIP/CRC/hashes,
UTF-8 sin BOM y LF verificados. Piloto1.0.2 conserva selección/gates del anterior.
