# Reglas del ordenador de nodos

Base anterior a los cambios del 29 de octubre de 2026. Excluye la prioridad del input 0, la compactación ampliada y el cálculo de separación
por columnas incorporados ese día. No autoriza revertir esos cambios: cualquier discrepancia con el código debe señalarse antes de editar.

## Alcance y seguridad

- Ordenado determinista, sin IA ni azar, e idempotente: ordenar de nuevo no mueve nada. Los desempates del árbol usan nombres, no
  posiciones, y la colocación de backdrops se repite sobre el mismo layout hasta que la pertenencia deducida de sus cajas coincide con la
  usada.
- Ordenar solo los nodos indicados; desde el menú, la selección o, si está vacía, el contexto actual.
- Conservar las conexiones lógicas. Eliminar los Dots incluidos reconectando sus extremos y crear únicamente los Dots necesarios. No crear
  nodos de proceso.
- No modificar nodos fuera del alcance solicitado. La operación del menú debe poder deshacerse en un único paso de Undo.

## Disposición

- Unificar el tamaño de fuente de los nodos ordenados, Dots nuevos y Viewers a 11; mantener los backdrops a 20 y fijar las StickyNotes a 14.
- Mantener un tronco vertical, con la salida abajo y ramas equilibradas a ambos lados. La rama no máscara con mayor peso continúa por el
  tronco; esta base no impone prioridad al input 0.
- Favorecer conexiones a 90°. Ocultar las conexiones compartidas que no puedan quedar limpias; usar un Dot oculto junto al destino cuando
  tenga varias entradas. Los Dots ocultos verticales deben quedar a 78 px del centro del destino cuando haya espacio, sin heredar el
  estiramiento de las filas del árbol ni modificar los Dots de enrutado.
- Compactar cadenas simples por input 0 únicamente si el origen no tiene otras salidas, ambos nodos cumplen las condiciones de cadena y su
  altura lo permite. Unidad vertical: 26 px; separación mínima: 6 px.
- Mantener las ramas cerca del tronco: ante conflictos, extender el tronco hacia arriba antes que alejar las ramas. Reservar unos 150 px
  entre bloques cuando sea necesario.
- Con cuatro o más entradas, colocar dos ramas pequeñas a los lados y las restantes en una fila superior, con las ramas grandes hacia el
  centro y altura proporcional al ancho.

## Backdrops

- Registrar sus miembros antes de mover nodos. Después ajustar cada backdrop al mayor conjunto próximo de miembros originales; eliminarlo si
  quedan menos de dos. Distancia de agrupación: 150 px.
- Respetar los anidados y apartar nodos ajenos cuando sea posible, desplazando sectores (unidos por enlaces visibles o virtuales) sin romper
  las alineaciones. Si los desplazamientos no convergen, descartarlos.
- Unificar etiquetas al formato de la skill `workflow-to-gizmo` (título `size=3` y descripción opcional `size=1` en cursiva, Bitstream Vera
  Sans), fuente 20, margen interior de 40 px más una línea de cabecera por línea de etiqueta (incluidas las partidas por el ancho del
  backdrop) y separación exterior de 30 px.

## Relaciones y nodos sueltos

- Mantener juntos los gizmos ComfyUI y sus Reads relacionados mediante enlaces virtuales, sin modificar conexiones reales ni crear ciclos.
- Si el Read de un gizmo entra por un lado (izquierdo o derecho), subirlo según su altura y unirlo con un Dot visible en la fila del
  destino.
- Colocar Backups y Restored a la derecha: máximo diez por fila, 100 px en horizontal y alto del Read más 20 px en vertical.
- Anclar cada StickyNote al nodo más cercano antes de ordenar y recolocarla junto a él, conservando su lado. Nunca debe quedar sobre un
  nodo; en lo posible no tapa conexiones y, después, su ancla sigue siendo el nodo más cercano.
- Relacionar Write y Read por archivo, normalizando secuencias. Admitir Writes del primer nivel interior de Groups y gizmos.
- Agrupar cadenas aisladas de hasta tres nodos: Inputs para Reads unidos por input 0; Unused para otras cadenas con una sola entrada
  conectada por nodo, en cualquier índice. Excluir relaciones externas por conexiones, expresiones o Link_Knob y los Reads relacionados.
- Identificar el árbol principal con el mismo criterio que el output del Viewer: mayor número de nodos aguas arriba; desempatar por posición
  vertical de la salida y nombre. Situarlo debajo de los demás árboles.
- Colocar Inputs y Unused justo encima del principal, alineando el borde izquierdo del conjunto con el del árbol. Reservar el ancho de ambos
  backdrops y situar los árboles secundarios a su derecha, con sus salidas en una misma línea junto a la base de los backdrops. No usar las
  filas adicionales de Backups y Restored para alinear las salidas. Subir Inputs y Unused si se solapan con backdrops o nodos ordenados.
  Máximo diez cadenas por fila; 20 px entre columnas, 10 px entre nodos y 40 px entre filas. Las cadenas mayores permanecen como workflows
  independientes.

## Casos de ordenado

- Guardar los casos en `arrange_nodes_cases/`, como archivos `.nk` con un índice correlativo: `case_001.nk`, `case_002.nk`, etc. Usar el
  siguiente índice disponible, sin sobrescribir casos existentes.
- Cuando el usuario pegue un grupo de nodos y pida guardarlo como caso, usar `save_arrange_case.py` para aligerarlo y guardarlo; no
  ordenarlo todavía. El script acepta un archivo `.nk` o `-` para leer la entrada estándar, asigna el siguiente índice y no sobrescribe
  casos. No requiere Nuke ni ejecuta los callbacks o las expresiones del flujo.
- Conservar los nodos del nivel principal, sus posiciones y conexiones, para reproducir el caso de ordenado.
- Vaciar el interior de todos los Groups, conservando únicamente sus nodos Input y Output para mantener sus conexiones. Mantener los knobs
  de cada Group, incluidos los personalizados, y las conexiones externas a sus entradas.
- Vaciar el knob `file` de todos los Reads que se conserven para evitar errores por rutas a archivos no disponibles.
- Estos `.nk` son únicamente casos de ordenado: no necesitan procesar imágenes ni conservar el funcionamiento interno de los Groups.

Desde este directorio: `python3 save_arrange_case.py /ruta/al/flujo.nk`. Para elegir otra carpeta de destino, usar `--output-dir`.

## Benchmark

- `benchmark.nk` contiene un Group por flujo de referencia (`B01_…` a `B30_…`): DasGrain, Video y RefineRelighting (contenido del gizmo
  fuera de su Group original), scripts reales descargados de GitHub, versiones desordenadas, casos inventados y un flujo desordenado con
  muchos gizmos ComfyUI y sus versiones Backup y Restored (`B29`) y un flujo de mates con backdrops estrechos y títulos partidos (`B30`).
- Ejecutar desde este directorio: `python3 benchmark.py [nombres]` (requiere `NUKE_EXECUTABLE` y `Xvfb`). Abre Nuke con interfaz en un
  display virtual, ordena el interior de cada Group y captura el Node Graph real antes y después. Guarda en `benchmark_output/` las imágenes
  `_before.png` y `_after.png`, `benchmark_after.nk`, `report.json` y `nuke.log`. `benchmark_capture.py` se ejecuta dentro de Nuke y
  `benchmark_metrics.py` calcula las métricas.
- Falla si cambian las conexiones, si un segundo ordenado mueve algún nodo o quedan solapamientos, conexiones diagonales (salvo en nodos con
  cuatro o más entradas) o conexiones que atraviesan nodos. Informa además cruces, área por nodo, tiempo, retención de miembros de backdrops
  y de anclas de StickyNotes.

## Viewer e importación

- Reemplazar los Viewers solo al ordenar sin selección: crear uno debajo del output estimado del árbol principal. No reemplazarlos desde el
  importador.
- Al importar workflows, conservar la disposición original como punto de partida, ordenar cada subgraph y después el root, únicamente sobre
  lo importado. Si se añaden nodos dentro del gizmo, volver a ordenar su contenido.
