# Dashboard: diseño, accesibilidad y movimiento

Documento del sistema de diseño del dashboard (`web/`). Se completa en la tarea U6; esta primera versión recoge
la verificación de contraste y el recorrido de teclado de la tarea U3.

## Navegadores mínimos

Los colores se definen una sola vez con `light-dark()`, que elige el valor según el `color-scheme` activo
(sistema o el tema forzado con `html[data-theme]`). Requiere **Chrome/Edge 123, Safari 17.5 o Firefox 120**
o posteriores. No hay alternativa para navegadores más antiguos, a propósito.

## Contraste verificado en el navegador

axe-core en Chromium (todas las pantallas y estados, temas claro y oscuro, 1440 y 375 px) da **0 violaciones**.
En la pantalla cargada axe deja como *incompletos* (no decididos) 56 nodos a 1440 px y 30 a 375 px. No son
fallos: axe no sabe calcular el fondo en tres casos, y esos casos se han medido a mano:

1. **Etiquetas de los ejes y del pico** (`<tspan>` dentro del SVG de Recharts, motivo `imgNode` y
   `shortTextContent` en los «0»): axe no calcula el fondo detrás de texto SVG.
2. **Filas de la tabla tapadas por la barra de filtros fija** (motivo `bgOverlap`, solo a 1440 px, donde la
   barra es `sticky`): en el momento del análisis la barra está encima de las primeras filas.
3. Las mezclas con transparencia (Tailwind `bg-sunken/50`, `bg-surface/92`), el degradado del área y la
   banda rayada de «sin datos», que axe no aplana.

Método: un script de Playwright (`/tmp/de-coord/web-ui/contrast-compute.js` durante el desarrollo) lee con
`getComputedStyle` el color real del texto o del trazo y la pila de fondos de sus antepasados, y la aplana
sobre un `canvas` de 1×1 px igual que el navegador (incluidas las opacidades del degradado, de la raya y de
las mezclas). Para la barra de filtros se calcula el peor caso: surface al 92 % sobre el color más
contrastado que puede pasar por debajo. La etiqueta del pico lleva un halo del color de surface
(`paint-order: stroke`), así que su fondo efectivo es surface aunque caiga sobre el degradado o la banda.

Resultado: **116 medidas, 0 por debajo del mínimo**. Los valores son idénticos a 1440 y a 375 px (mismos
tokens); la tabla muestra ambos temas. Mínimos: 4,5:1 para texto y 3:1 para gráficos y bordes de controles
(WCAG 1.4.3 y 1.4.11).

| Elemento | Mín. | Claro: texto → fondo efectivo = ratio | Oscuro: texto → fondo efectivo = ratio |
|---|---|---|---|
| Etiqueta de eje (texto SVG, muted) | 4.5:1 | `#625b50` → `#fffdf9` = **6.6:1** | `#a9a196` → `#1b1916` = **6.87:1** |
| Etiqueta del pico sobre surface | 4.5:1 | `#1d1b17` → `#fffdf9` = **16.92:1** | `#f3efe8` → `#1b1916` = **15.3:1** |
| Etiqueta del pico sobre el degradado del área (parada superior, sin halo) | 4.5:1 | `#1d1b17` → `#bcd8d1` = **11.37:1** | `#f3efe8` → `#244940` = **8.72:1** |
| Etiqueta del pico sobre la banda rayada, con halo surface | 4.5:1 | `#1d1b17` → `#fffdf9` = **16.92:1** | `#f3efe8` → `#1b1916` = **15.3:1** |
| Etiqueta del pico sobre el degradado, con halo surface | 4.5:1 | `#1d1b17` → `#fffdf9` = **16.92:1** | `#f3efe8` → `#1b1916` = **15.3:1** |
| Línea de ventas (gráfico) | 3:1 | `#0e7a6d` → `#fffdf9` = **5.14:1** | `#3cc6b0` → `#1b1916` = **8.27:1** |
| Barra de devoluciones (gráfico) | 3:1 | `#c0502a` → `#fffdf9` = **4.67:1** | `#f08a5d` → `#1b1916` = **7.1:1** |
| Etiqueta de la barra de filtros: surface al 92% sobre page | 4.5:1 | `#625b50` → `#fffcf8` = **6.56:1** | `#a9a196` → `#1a1815` = **6.94:1** |
| Etiqueta de la barra de filtros: surface al 92% sobre surface | 4.5:1 | `#625b50` → `#fffdf9` = **6.6:1** | `#a9a196` → `#1b1915` = **6.87:1** |
| Etiqueta de la barra de filtros: surface al 92% sobre fg (peor caso) | 4.5:1 | `#625b50` → `#edebe6` = **5.63:1** | `#a9a196` → `#2c2a27` = **5.6:1** |
| Etiqueta de la barra de filtros: surface al 92% sobre accent | 4.5:1 | `#625b50` → `#ecf3ed` = **5.94:1** | `#a9a196` → `#1d2722` = **6.02:1** |
| Etiqueta de la barra de filtros: surface al 92% sobre series-2 | 4.5:1 | `#625b50` → `#faefe8` = **5.93:1** | `#a9a196` → `#2c221b` = **6.09:1** |
| Fila sin datos: muted sobre sunken al 50% sobre surface | 4.5:1 | `#625b50` → `#f7f4ee` = **6.11:1** | `#a9a196` → `#1f1d1a` = **6.59:1** |
| Fila con hover: fg sobre sunken al 60% sobre surface | 4.5:1 | `#1d1b17` → `#f6f3ed` = **15.52:1** | `#f3efe8` → `#1f1e19` = **14.56:1** |
| Cabecera de tabla: muted sobre sunken | 4.5:1 | `#625b50` → `#f0ece4` = **5.69:1** | `#a9a196` → `#23211d` = **6.29:1** |
| Etiqueta y pista de KPI: muted sobre sunken | 4.5:1 | `#625b50` → `#f0ece4` = **5.69:1** | `#a9a196` → `#23211d` = **6.29:1** |
| Variación favorable: ok-ink sobre sunken | 4.5:1 | `#17683a` → `#f0ece4` = **5.79:1** | `#7fdca8` → `#23211d` = **9.72:1** |
| Variación desfavorable: danger sobre sunken | 4.5:1 | `#b3261e` → `#f0ece4` = **5.55:1** | `#ff9a8e` → `#23211d` = **7.86:1** |
| Chip de país/región: accent-ink sobre accent-soft | 4.5:1 | `#0b6458` → `#dcefea` = **5.9:1** | `#6fe0cc` → `#163a35` = **7.81:1** |
| Chip de familia/moneda: muted sobre sunken | 4.5:1 | `#625b50` → `#f0ece4` = **5.69:1** | `#a9a196` → `#23211d` = **6.29:1** |
| Texto de error: danger sobre danger-soft | 4.5:1 | `#b3261e` → `#fbeae7` = **5.61:1** | `#ff9a8e` → `#3a1714` = **7.82:1** |
| Enlace de salto / botón primario: on-accent sobre accent | 4.5:1 | `#ffffff` → `#0e7a6d` = **5.22:1** | `#0c1a18` → `#3cc6b0` = **8.41:1** |
| Botón primario con hover: on-accent sobre accent-ink | 4.5:1 | `#ffffff` → `#0b6458` = **7.05:1** | `#0c1a18` → `#6fe0cc` = **11.23:1** |
| Anillo de foco sobre page (gráfico) | 3:1 | `#0b6458` → `#f5f2ec` = **6.31:1** | `#6fe0cc` → `#12110f` = **11.87:1** |
| Anillo de foco sobre surface (gráfico) | 3:1 | `#0b6458` → `#fffdf9` = **6.94:1** | `#6fe0cc` → `#1b1916` = **11.03:1** |
| Borde de control: border-strong sobre surface (gráfico) | 3:1 | `#8c8475` → `#fffdf9` = **3.64:1** | `#7a7266` → `#1b1916` = **3.7:1** |
| Barra de cuota: accent sobre sunken (decorativa, aria-hidden) | 3:1 | `#0e7a6d` → `#f0ece4` = **4.43:1** | `#3cc6b0` → `#23211d` = **7.57:1** |
| Punto de frescura: ok sobre surface (acompaña a texto) | 3:1 | `#1f8a4c` → `#fffdf9` = **4.31:1** | `#4cc88a` → `#1b1916` = **8.3:1** |
| Raya de la banda sin datos: border-strong sobre sunken (gráfico) | 3:1 | `#8c8475` → `#f0ece4` = **3.14:1** | `#7a7266` → `#23211d` = **3.39:1** |

Dos medidas se corrigieron durante esta verificación: la raya de la banda «sin datos» estaba al 55 % de
opacidad (unos 2:1) y ahora va al 100 % (3,14:1 y 3,39:1); al hacerlo, la etiqueta del pico sobre la raya
bajaba a 4,14:1 en oscuro, de ahí el halo. Las parejas de tokens que el texto usa están fijadas además en
`web/src/theme.test.ts`, que falla si un cambio de paleta baja de 4,5:1 o 3:1.

## Recorrido de teclado

Pantalla cargada a 1440 px, solo teclado: **16 paradas de tabulación** con anillo de foco visible de 2 px en
todas, sin trampas (después de la última, el foco sale al navegador; `Mayús+Tab` recorre hacia atrás).

Las 16 paradas **no son 16 controles**: Chrome hace que cada campo de fecha nativo tenga cuatro paradas (mes,
día, año y el botón del calendario). Son 10 controles:

| Paradas | Control |
|---|---|
| 1 | Enlace «Skip to content» (lleva el foco a `<main>`) |
| 2 | Grupo de tema (una sola parada; las flechas cambian de opción) |
| 3 | País |
| 4–7 | Fecha «From» (mes, día, año, calendario) |
| 8–11 | Fecha «To» (mes, día, año, calendario) |
| 12 | «Show table» del gráfico de ventas |
| 13 | «Show table» del gráfico de devoluciones |
| 14 | «Show all 28 days» de la tabla diaria |
| 15 | Tienda |
| 16 | Límite de productos |

Las zonas con desplazamiento (tablas anchas en móvil, la tabla de datos de un gráfico) solo son parada
cuando su contenido desborda; si cabe todo, no añaden paradas vacías.
