# Cuentas de usuario en Zimbra

Guía de conceptos para comprender el respaldo y la restauración de cuentas. Preparada para el proyecto de migración Zimbra OSE sobre Ubuntu. Fecha de revisión 28 de octubre de 2026.

Una restauración recupera objetos y relaciones, no solamente direcciones de correo. Crear una cuenta no implica haber recuperado sus mensajes, firmas, filtros o pertenencia a listas. Esta guía explica esas diferencias con ejemplos ficticios y relaciona los términos con los errores que investigamos.

### Dominio cuenta buzón y COS

| Concepto | Significado y ejemplo |
| --- | --- |
| Dominio | Parte situada después de @. En ana@empresa.example, empresa.example es el dominio de correo. |
| Cuenta | Identidad administrada con dirección principal, credenciales, estado y atributos. Es el objeto que crea ca. |
| Buzón | Contenido y estructura de correo asociados a la cuenta: mensajes y carpetas, entre otros datos. Su recuperación pertenece al motor de buzones. |
| COS | Class of Service o clase de servicio. Conjunto de valores predeterminados, funciones y políticas asignadas a cuentas, por ejemplo cuota y requisitos de contraseña. |
| Atributo | Campo de configuración. Por ejemplo, zimbraAccountStatus representa el estado y zimbraMailQuota representa una cuota. |
| UUID o ID | Identificador de un objeto. Su nombre puede coincidir entre servidores mientras sus UUID son diferentes. No se deben copiar referencias de origen sin traducirlas. |

La COS es un objeto global de Zimbra. Crear una COS llamada migracion no la restringe automáticamente a un dominio: el aislamiento depende de qué cuentas la tengan asignada. Por eso una modificación de default puede afectar a varios dominios. [1]

### Herencia de configuración

Una cuenta puede recibir valores de su COS y tener valores particulares que los sustituyan cuando el atributo lo permite. La ausencia de un atributo en un export no siempre significa que la función esté desactivada: puede existir un valor heredado. Una política de creación debe resolverse en el destino, no deducirse únicamente del respaldo.

## Comandos de administración y abreviaturas

zmprov es la utilidad de Zimbra para consultar y administrar objetos. Las abreviaturas son nombres de operaciones; sac no significa control de acceso ni es una contraseña. La sintaxis exacta y los atributos válidos dependen de la versión instalada. [2]

| Operación | Nombre y efecto |
| --- | --- |
| ca | createAccount. Crea una cuenta con una contraseña inicial y atributos permitidos. Es una operación de escritura. |
| ma | modifyAccount. Modifica atributos de una cuenta existente. Puede cambiar estado, preferencias u otros campos admitidos; requiere seleccionar cuidadosamente qué modificar. |
| sac | setAccountCOS. Asigna una COS a una cuenta por nombre o identificador. No crea la cuenta ni crea la COS. |
| ga | getAccount. Consulta la cuenta; puede limitarse a determinados atributos. |
| gc | getCos. Consulta una COS y sus atributos. No equivale a aplicar esa COS. |
| gd | getDomain. Consulta un dominio y sus atributos. |
| aaa | addAccountAlias. Agrega una dirección alternativa a una cuenta. No crea otro buzón. |
| cdl y gdl | createDistributionList y getDistributionList. Crean o consultan una lista de distribución. |
| adlm | addDistributionListMember. Agrega un miembro a una lista. Crear la lista y cargar sus miembros son etapas distintas. |

### Qué significa la opción l

En zmprov -l, la letra l solicita el modo LDAP. LDAP es el directorio donde se mantienen muchos objetos de configuración. No es una opción de logging ni una garantía de que el comando sea de solo lectura: gc consulta, pero ca y ma modifican. [2]

### Contexto root y contexto zimbra

Root prepara rutas, permisos y ejecución. Las operaciones administrativas de Zimbra se ejecutan normalmente como usuario zimbra. runuser cambia ese contexto. Un comando que funciona como root puede tener diferencias de permisos al ejecutarse como zimbra; eso fue decisivo en el caso de /dev/stdin.

Estos son conceptos, no una secuencia para ejecutar en producción. Las abreviaturas de escritura deben utilizarse dentro de un procedimiento con alcance, respaldo y recuperación definidos.

## Contraseñas hashes y consentimiento explícito

### Contraseña temporal y contraseña original

La contraseña temporal permite crear la cuenta antes de recuperar su credencial. Debe ser aleatoria y diferente para cada cuenta. Aunque después se sustituya, Zimbra puede exigir que cumpla la política efectiva durante la creación. Una cuenta bloqueada tampoco queda exenta automáticamente de esa comprobación.

Nuestro generador anterior producía una cadena de 64 caracteres sin garantizar todas las categorías. El destino exigía al menos una mayúscula, una minúscula, un número y puntuación. El error INVALID_PASSWORD confirmó rechazo, pero no demuestra qué requisito incumplía aquella contraseña, porque no conservamos el secreto.

### Qué es un hash de contraseña

Es una representación derivada de la contraseña mediante un procedimiento de verificación. No es la contraseña visible ni un texto cifrado que el administrador pueda descifrar. Con un formato compatible, recuperar el hash puede permitir seguir usando la contraseña original. El hash sigue siendo información sensible. [3]

No podemos determinar la longitud o composición de la contraseña original observando únicamente su hash. Que Zimbra acepte importarlo no demuestra que la contraseña cumpla una política nueva. Si hace falta garantizar conformidad, puede requerirse restablecimiento mediante un proceso separado.

### Qué significa opt in

Opt-in significa que una función permanece desactivada hasta que el operador la solicita expresamente. No es un comando propio de Zimbra. En este proyecto, --restore-password-hashes solicita recuperar hashes; omitir la opción deja esa fase fuera del trabajo.

--accept-plaintext-password-hash-risk declara que el operador acepta trabajar con hashes guardados sin cifrado en ese respaldo. No cifra el archivo, no protege la transferencia por sí misma y no equivale a aprobar cualquier modificación del servidor.

### Estado locked y cuentas existentes

locked es un estado de cuenta bloqueada. No significa que la cuenta se haya borrado ni que el buzón esté vacío. En nuestra estrategia, una cuenta bloqueada en origen conserva ese estado aunque se importe el hash. Una cuenta existente ajena a la corrida se omite y no recibe otra contraseña. El estado final active solo se considera bajo la política explícita del trabajo.

## Firmas identidades alias y listas

| Elemento | Qué representa |
| --- | --- |
| Firma | Texto o HTML que se inserta al redactar mensajes. Puede contener varias líneas y existir más de una firma nombrada. |
| Identidad o persona | Conjunto de preferencias para enviar correo desde una misma cuenta: nombre visible, dirección de respuesta y firma, entre otras. No es necesariamente otro usuario ni otro buzón. |
| Alias | Dirección adicional que entrega en un objeto existente. Por ejemplo, compras@empresa.example puede ser alias de ana@empresa.example. |
| Lista de distribución | Dirección que distribuye correo a sus miembros. No debe confundirse con un alias que apunta a una única cuenta. |
| Membresía | Relación de pertenencia a una lista. Una cuenta puede existir sin haberse recuperado sus membresías. |

El permiso de enviar con una dirección y la existencia de un alias son cuestiones relacionadas, pero no idénticas. No se debe asumir que recuperar un alias autoriza automáticamente cualquier identidad de envío. [4]

### Por qué hay que traducir identificadores

Una preferencia de cuenta puede referirse a la firma predeterminada por su ID. Al crear esa firma en destino puede obtener un ID nuevo. Primero se crea la firma, después se registra la correspondencia entre IDs y finalmente se actualiza la referencia de la cuenta o identidad. Copiar el UUID antiguo puede dejar una preferencia apuntando a un objeto inexistente.

### Orden de recuperación

Primero se crean las cuentas y los contenedores de las listas; después se agregan alias y miembros según dependencias. Las firmas e identidades se enlazan con sus IDs nuevos. Las listas existentes no se reemplazan: cualquier adición de miembros debe estar dentro del alcance autorizado.

Las listas pueden tener miembros externos, listas anidadas o reglas dinámicas. Recuperar los miembros estáticos no acredita haber recuperado delegaciones, restricciones de envío o grupos dinámicos. Estos casos necesitan cobertura y pruebas propias.

## Filtros Sieve y atributos multilínea

Los filtros Sieve evalúan condiciones sobre el correo y ejecutan acciones; no son comandos de Bash. En el proyecto encontramos reglas en zimbraMailSieveScript. [5]

```sieve
require ["fileinto"];

# Ejemplo ficticio de clasificación
if header :contains "Subject" "Factura" {
    fileinto "Facturas";
    stop;
}
```

Este ejemplo clasifica por asunto y detiene las reglas posteriores. Requiere soporte de la extensión y una carpeta válida. No es una orden para pegar en el shell.

| Término Sieve | Significado |
| --- | --- |
| require | Declara extensiones requeridas. No instala ni habilita capacidades en el servidor. |
| if y header | Evalúan una condición; en el ejemplo se comprueba una cabecera del mensaje. |
| fileinto | Guarda el mensaje en el buzón o carpeta indicada según la implementación. |
| keep | Conserva el mensaje en el destino de entrega habitual. |
| discard | Descarta silenciosamente el mensaje. No significa moverlo automáticamente a la papelera. |
| redirect | Redirige el mensaje a otra dirección; merece revisión por su efecto sobre la entrega y la información. |
| stop | Termina la evaluación del script. Por sí solo no es una orden de borrado. |

### Qué significa multilínea

Un atributo puede ocupar varias líneas físicas. Una firma con cargo y teléfono, o una regla Sieve con comentarios y llaves, sigue siendo un único valor lógico. El lector debe conservar espacios, líneas vacías y comillas, y detectar dónde comienza el atributo siguiente. Telef: puede ser texto de firma, no un campo LDAP nuevo.

Si el formato humano es ambiguo, el programa debe pedir revisión mediante un pendiente identificado; no borrar líneas, inventar atributos ni anunciar éxito. La aplicación debe utilizar un transporte adecuado: pegar un valor multilínea en un comando de una sola línea sin codificarlo no es seguro.

## Respaldo planificación y reanudación

| Concepto | Uso en el proyecto |
| --- | --- |
| Inventario | Lista de objetos del respaldo y su selección. Un ID como 00000001 identifica una entrada del conjunto, no es necesariamente el UUID LDAP. |
| Manifest o manifiesto | Descripción del conjunto: versión, alcance, conteos y protección. Ayuda a saber qué debía capturarse. |
| SHA 256 o checksum | Huella de los bytes de un archivo. Cambia si se alteran espacios o finales de línea. No cifra el archivo ni demuestra su autenticidad sin una referencia confiable. |
| Plan y dry run | Describe las acciones propuestas; un dry-run no debe aplicar cambios al destino. Un plan exitoso no demuestra que todos los atributos serán aceptados al ejecutar. |
| Preflight | Comprobaciones previas de destino, dependencias, permisos, espacio y alcance. Su resultado no congela el servidor frente a otros administradores. |
| Journal | Registro persistente de etapas y objetos de una corrida, empleado para conciliación y posible reanudación. No es el respaldo. |
| Log de eventos | Bitácora de actividad, tiempos, errores y progreso. Ayuda a explicar qué pasó, pero no sustituye el journal ni una verificación funcional. |
| Checkpoint y rollback | Punto recuperable previo y procedimiento para volver a un estado acordado. Un identificador escrito en un argumento no prueba que ese respaldo exista ni funcione. |

### Resume idempotencia y modo desatendido

Resume es continuar etapas pendientes sin repetir las completas. Idempotencia significa que repetir una operación prevista no duplica ni altera indebidamente el resultado. Encontrar una cuenta existente y omitirla no equivale a completar una restauración parcial.

Desatendido significa que el proceso no espera respuestas de teclado. Los controles y la autorización se fijan antes de arrancar. En la propuesta V2 se contempla resume por etapa y ejecución sin preguntas; no deben confundirse con funciones ya disponibles en el CLI 1.0.13.

En 1.x, --max-changes limita las acciones create, modify y apply contadas del plan completo: no selecciona las primeras N cuentas ni limita todas las llamadas internas. --stop-after-errors detiene según errores acumulados; no revierte automáticamente lo que ya se modificó.

## Transporte errores y fuentes de consulta

### stdin pipe relay y finales de línea

stdin es la entrada estándar de un proceso; un pipe conecta procesos. /dev/stdin permite reabrir esa entrada como archivo. En nuestro laboratorio, Java no pudo reabrir un pipe creado por root al ejecutarse como zimbra. El relay crea el pipe final como zimbra, sin escribir contraseñas en archivos ni incluirlas en argumentos. [6]

LF es el final de línea habitual de Linux; CRLF agrega un retorno de carro y es habitual en Windows. Un cambio de formato puede afectar scripts y también cambia el SHA-256. Los textos de nuestras entregas se verifican como UTF-8 sin BOM y con LF.

### Cómo interpretar los errores que vimos

| Resultado | Interpretación correcta |
| --- | --- |
| Código de salida 0 | El proceso declara éxito; en ciertos modos puede haber un error interno en su respuesta. También se comprueba la salida y el estado real posterior. |
| account.NO_SUCH_ACCOUNT | La consulta no encontró la cuenta. No demuestra por qué falló su creación anterior. |
| account.INVALID_PASSWORD | La contraseña presentada fue rechazada. No identifica por sí solo la condición exacta incumplida. |
| service.INVALID_REQUEST | La petición fue rechazada. Necesitamos la etapa y el atributo implicado; el código solo no demuestra incompatibilidad de toda la cuenta. |
| failed o partial | Fallo o resultado parcial del programa. Puede haber cambios existentes: no borrar ni repetir a ciegas. |
| skip | Objeto omitido según la política de colisiones. No acredita que su contenido coincida con el respaldo. |

### Dónde se respalda cada dato

backup_cuentas 3.1.1 guarda atributos, estado, alias, firmas, identidades y listas con miembros; los hashes son opt-in. backup_mensajes 2.5.4 puede capturar firmas e identidades XML y filtros entrantes y salientes si se seleccionaron. restore_mensajes 1.6.1 todavía bloquea esos componentes no mensajes por falta de adaptador probado. Tener el dato capturado no equivale a tenerlo restaurado.

Esta guía describe conceptos y el estado revisado del proyecto; no autoriza cambios ni garantiza cobertura de un respaldo concreto. Las políticas y los comandos deben verificarse contra la build instalada.

## Fuentes y repaso práctico

[1] [Clases de servicio y políticas](https://github.com/Zimbra/adminguide/blob/develop/cos.adoc)

[2] [Utilidades de línea de comandos de Zimbra](https://github.com/Zimbra/adminguide/blob/develop/cmdlineutils.adoc)

[3] [Errores y operaciones del protocolo de Zimbra](https://github.com/Zimbra/zm-mailbox/blob/develop/store/docs/soap.txt)

[4] [Cuentas alias y listas de distribución](https://github.com/Zimbra/adminguide/blob/develop/managingaccounts.adoc)

[5] [RFC 5228 Sieve Email Filtering Language](https://www.rfc-editor.org/rfc/rfc5228.html)

[6] [Código de referencia de zmprov ProvUtil](https://raw.githubusercontent.com/Zimbra/zm-mailbox/develop/store/src/java/com/zimbra/cs/account/ProvUtil.java)

[7] [Atributos de configuración de Zimbra 10](https://zimbra.github.io/documentation/zimbra-10/config-guide.html)

Backup de cuentas 3.1.1; backup de mensajes 2.5.4; restaurador de mensajes 1.6.1; restaurador de cuentas 1.0.13; estrategia V2 y revisión de fuentes del 28 de octubre de 2026. V2 es una propuesta, no una versión entregada.

Si sac falla con cuenta inexistente, ¿demuestra que la COS sea incorrecta? No: primero hay que verificar si ca creó realmente la cuenta.

Si un filtro figura en el respaldo, ¿ya quedó restaurado al importar mensajes? No: hace falta un adaptador que aplique y verifique ese componente.

Si importamos un hash, ¿podemos afirmar que su contraseña cumple la nueva política? No: el hash no revela esa composición.

Si el programa omite una cuenta existente, ¿ha completado una restauración parcial? No: skip y resume son comportamientos diferentes.
