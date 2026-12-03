> Referencia del motor original para desarrollo y diagnóstico. Conserva notas
> de instalación independiente y ejemplos históricos. Para deploy de rc4 usar
> GUIA-DE-USO.md y examples/fases, con CLI=$RELEASE/bin/szt-restore-configuracion. La política
> de permisos e instalación vigente del bundle prevalece sobre esas notas.

# Confirmación y aislamiento de stdin — 1.0.10 (2026-10-28)

Problema: rechazo repetido de una entrada visualmente igual; no hay bytes originales
para atribuir la causa a tmux. Se reproduce comparación estricta ante espacios
Unicode y envolturas de pegado. También se detectó stdin heredado por consultas:
riesgo de que un hijo consuma teclas destinadas a la confirmación. No se afirma
que eso explique el incidente. Objetivo: confirmación diagnosticable, tres intentos,
prueba autónoma sin Zimbra y aislamiento de entrada de procesos hijos.
Entradas: respuesta de terminal no confiable y hash previamente validado (o hash
explícito en test-confirmation). Salidas: decisión y motivo categórico de rechazo,
sin registrar respuesta ni hash. Fases: validar hash → tres intentos → quitar solo
envoltura pareada exacta de bracketed paste → reconocer RESTAURAR y separadores
horizontales permitidos → validar hash ASCII completo coincidente → continuar.
Se permiten espacio, tab, NBSP y narrow NBSP entre palabra/hash; el hexadecimal
es insensible a mayúsculas. No eliminar caracteres invisibles dentro del hash,
no aceptar controles arbitrarios, comandos anexos ni prefijos incorrectos.
Consultas sin input_text usan DEVNULL; órdenes con datos sensibles siguen por PIPE.
Preflight también usa DEVNULL. No leer /dev/tty ni consumir entrada anticipadamente.
Sin modo --yes, sin bypass del plan/checkpoint, sin restore por test-confirmation.
Prueba autónoma: solo log y pregunta; nunca valida backup ni consulta Zimbra.
EOF cancela, Ctrl+C conserva interrupción; tres fallos detienen sin mutaciones.
Logs conservan motivo categórico, no contenido. Sin temporales nuevos. Pruebas con
mocks y proceso real para test-confirmation; terminal Linux/tmux pendiente.
Rollback: motor 1.0.9 conservado, no revierte datos ya restaurados. Documentación
previa se conserva; guía completa actualizada. LF/sin BOM en todo el paquete.
