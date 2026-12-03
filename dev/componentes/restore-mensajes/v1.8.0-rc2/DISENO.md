# Diseño — recuperación de cuentas OK en conjuntos parciales

Fecha 2026-10-30. Nueva candidata 1.7.2-rc1, conserva 1.7.0-rc1 y bundle rc3.
Problema: 2.5.x exige conjunto completo; una cuenta failed/pending impide planificar
cuentas OK. Objetivo autorizado: cambiar software y probar con fixtures, no operar
un servidor. Entradas: metadatos globales, inventario, estados y artefactos originales.
Salidas: inventario de elegibilidad, plan solo de cuentas seleccionadas recuperables,
exclusiones declaradas por cuenta y motivos en inspect/plan/status/reconcile.

Modo explícito --recover-ok-accounts para inspect/plan, solo 2.5.x; estricto sigue
predeterminado. No combinar con mapped-only. No editar catálogo, manifest o estados.
Rechazar RUN_STATE running y metadatos incoherentes. Permitir partial/interrupted
solo con manifest/catalog válidos y conteos coherentes; sin manifest final no inferir.

Flujo: validar globales -> clasificar estados -> verificar íntegramente artefactos
de cuentas OK -> filtrar selector -> registrar excluidas -> capacidad solo incluidas
-> plan/hash -> reinspección estable en precheck/restore/resume -> conciliación.
Estados no OK se excluyen; OK sin marcador/artefacto, hashes incorrectos, estado
malformado o catálogo inseguro bloquean: no convertir corrupción en omisión silenciosa.
La política/exclusiones y huella de estados/markers se ligan al hash del plan.
Las cuentas OK fuera del selector constan como no seleccionadas, no como fallidas.
No afirmar que se restauró una excluida ni que todo el backup es completo.

Permisos y operación persistente de 1.7.0 se conservan. Evidence protegida 0600,
sin copiar diagnósticos crudos del backup. Sin cambios en fuente del backup, claves,
cron, producción o política skip. Rollback software: conservar release anterior;
datos: checkpoint externo. Planes anteriores permanecen con su motor exacto.

Pruebas: estricto bloquea parcial, recovery permite OK y declara failed/pending;
selección solo incompletas falla; corrupción OK/global bloquea; conteos incoherentes,
fuente en curso, reinspección con estado cambiado, capacidad y resume; documentación,
UTF-8/LF y ZIP. Validación real Ubuntu/Zimbra sigue pendiente.
