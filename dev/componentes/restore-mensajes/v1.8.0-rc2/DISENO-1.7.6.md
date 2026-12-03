# Diseño de capacidad para planes grandes

Los límites de tamaño del plan motivaron la medición compacta. El objetivo es planificar un dominio grande en una sola operación y mantener el cálculo de capacidad en `precheck` y `resume`.

El motor recibe el conjunto verificado, la selección, los volúmenes Zimbra y sus tamaños de bloque. Lee los paquetes en secuencia, sin extraer mensajes a disco. Conserva por cuenta el número de archivos, los bytes lógicos, los bytes temporales y el total redondeado para cada bloque de destino. Descarta las cabeceras de archivo tras procesarlas. El plan privado liga los resúmenes a su hash y conserva la evidencia según las rutas de la operación. Los planes previos guardan listas de tamaños y se calculan con esas listas sin reescribir el plan.

El cálculo mantiene las reservas por rol y el margen mínimo. El precheck y la reanudación vuelven a consultar los volúmenes, bytes e inodos libres. Un tamaño de bloque sin medición, una medición incoherente o evidencia alterada bloquea el flujo. Al reanudar se resta el alcance registrado como restaurado o verificado. Si cambia el almacenamiento, conciliar primero cualquier importación y planificar con los datos del nuevo destino.

Se retiran los topes fijos de tamaño del JSON del plan y los topes de cantidad de archivos y bytes lógicos en el medidor. Los demás lectores conservan sus límites. Permanecen el alcance aprobado, la validación de integridad, las comprobaciones de capacidad, los tiempos máximos de lectura, la política de laboratorio y el checkpoint externo. La planificación no modifica buzones. Volver a la versión anterior exige conservar su instalación y trabajar únicamente con las operaciones que esa versión admite.

La aceptación requiere pruebas de equivalencia de bytes e inodos, staging, temporales, lectura por encima de los topes anteriores, planes previos y rechazo de bloques desconocidos. El ensayo representativo en Ubuntu/Zimbra sigue siendo necesario para medir tiempo y memoria reales.
