# Dashboard: diseño, accesibilidad y movimiento

Sistema de diseño del dashboard (`web/`): tokens, decisiones de accesibilidad con lo verificado, reglas de
movimiento, comportamiento responsive, rendimiento y cómo repetir las comprobaciones visuales. Los datos, el
cliente de la API, los tipos generados del contrato y los hooks no cambian con el rediseño.

## Navegadores mínimos

Los colores se definen una sola vez con `light-dark()`, que elige el valor según el `color-scheme` activo
(el del sistema o el tema forzado con `html[data-theme]`). Requiere **Chrome/Edge 123, Safari 17.5 o
Firefox 120** o posteriores. No hay alternativa para navegadores más antiguos, a propósito. El fundido al
cambiar de tema usa View Transitions (Chromium); donde no existen, el cambio es inmediato.

## Sistema de diseño

Todo está en `web/src/styles/`: `tokens.css` (tokens, una sola definición), `base.css` (estilos globales,
movimiento, contraste alto, colores forzados) y `fonts.css` (tipografías). `index.css` solo importa. Los
tokens se exponen como utilidades de Tailwind 4 (`@theme static`); la paleta por defecto de Tailwind está
desactivada, así que solo existen los colores del sistema.

### Color

Paleta cálida tipo papel, con un verde azulado profundo como acento y terracota como segunda serie. Cada
token es `light-dark(claro, oscuro)`.

| Token | Claro | Oscuro | Uso |
|---|---|---|---|
| `page` | `#f5f2ec` | `#12110f` | Fondo de la página y `theme-color` |
| `surface` | `#fffdf9` | `#1b1916` | Paneles, barra de filtros, insignias |
| `sunken` | `#f0ece4` | `#23211d` | Tarjetas KPI, cabeceras de tabla, chips |
| `line` | `#e5dfd3` | `#34302a` | Bordes finos y separadores |
| `border-strong` | `#8c8475` | `#7a7266` | Bordes de controles y raya de «sin datos» (≥ 3:1) |
| `skeleton` | `#e9e4da` | `#2a2722` | Esqueletos de carga |
| `fg` | `#1d1b17` | `#f3efe8` | Texto principal |
| `muted` | `#625b50` | `#a9a196` | Texto secundario, ejes |
| `accent` | `#0e7a6d` | `#3cc6b0` | Marca, serie de ventas, botón primario |
| `accent-ink` | `#0b6458` | `#6fe0cc` | Texto de acento (chips de país y región) |
| `accent-soft` | `#dcefea` | `#163a35` | Fondo de chips de acento |
| `on-accent` | `#ffffff` | `#0c1a18` | Texto sobre `accent` |
| `series-2` | `#c0502a` | `#f08a5d` | Serie de devoluciones |
| `ok` / `ok-ink` / `ok-soft` | `#1f8a4c` / `#17683a` / `#e2f2e7` | `#4cc88a` / `#7fdca8` / `#163322` | Frescura, variación favorable |
| `danger` / `danger-soft` | `#b3261e` / `#fbeae7` | `#ff9a8e` / `#3a1714` | Errores, variación desfavorable |
| `focus` | `#0b6458` | `#6fe0cc` | Anillo de foco |

### Tipografía, espacio, forma y elevación

| Grupo | Tokens |
|---|---|
| Familias | `--font-sans`: Inter Variable (cuerpo, `tabular-nums` en toda la página); `--font-display`: Instrument Serif (`h1`, `h2`) |
| Escala | `xs` 0,75 rem · `sm` 0,875 · `base` 1 · `lg` 1,125 · `xl` 1,375 · `2xl` 1,75 · `display` `clamp(2rem, 1.55rem + 1.4vw, 2.75rem)`; las cifras KPI se escalan con su tarjeta (unidades `cqi`) |
| Espacio | `--spacing` 0,25 rem (escala de 4 px de Tailwind) |
| Radios | `sm` 0,375 rem · `md` 0,625 · `lg` 0,875 · `xl` 1,25 |
| Elevación | `--shadow-card` (paneles) y `--shadow-raised` (barra de filtros, tooltips); en oscuro casi no hay sombra y la superficie sube de tono |
| Maquetación | `--chart-height` 15 rem, compartido por gráficos y sus esqueletos |
| Movimiento | `--duration-instant` 80 ms · `fast` 140 · `base` 220 · `slow` 420; `--ease-out`, `--ease-in-out`; en JS, `COUNT_UP_FIRST_MS` 900 y `COUNT_UP_CHANGE_MS` 400 (`web/src/motion.ts`) |

Las fuentes se sirven desde el propio build (paquetes `@fontsource` fijados), solo los subconjuntos latin y
latin-ext y solo las caras en uso, con `font-display: swap`. No hay peticiones a CDN: funciona sin red.

### Tema

Sin elección, el tema sigue al sistema (`prefers-color-scheme`). El selector de la cabecera (Sistema, Claro,
Oscuro; radios nativos) guarda la elección en `localStorage` con la clave `retail-theme`. Un script en línea
en `<head>` aplica el tema guardado antes del primer pintado (sin destello) y actualiza `color-scheme` y
`theme-color`; un test ejecuta ese script contra `web/src/theme.ts` para que no diverjan.

### Componentes y estados

- Cabecera con marca, `h1`, insignia de frescura y selector de tema.
- Barra de filtros compacta y fija al hacer scroll (solo desde `sm` y en pantallas altas), con la duración
  del periodo. Cada panel muestra el país filtrado como chip de texto.
- Tarjetas KPI con jerarquía (Ventas destacada), marca de serie que enlaza tarjeta y gráfico por forma y no
  solo por color (línea para ventas, bloque para devoluciones) y variación frente al periodo anterior de la
  misma duración (mismo endpoint). La variación solo aparece si el periodo anterior tiene al menos tantos
  días con datos como el actual y se marca «Provisional» si el rango termina en los 6 últimos días, que aún
  reciben líneas tardías.
- Gráficos con el pico etiquetado y escrito en el pie, banda rayada para los días sin datos y una marca de
  2 px para los ceros reales.
- Tabla diaria con 10 días y «Show all N days»; tabla de productos con barra de cuota decorativa.
- Estados de carga con esqueletos de la misma geometría que el contenido, errores con «Retry», vacíos con
  icono y texto, y «No data yet» antes de la primera carga.

## Accesibilidad (WCAG 2.2 AA)

Decisiones:

- Puntos de referencia `banner`, `main` y una `region` con nombre por panel; un solo `h1`; enlace «Skip to
  content» como primera parada.
- Anillo de foco de 2 px con el token `focus` (≥ 3:1 en todos los fondos); 3 px con contraste alto.
- Cada control tiene etiqueta; las zonas con desplazamiento solo son parada de teclado cuando desbordan.
- Un único anunciador `aria-live="polite"`: avisa cuando un panel muestra datos distintos o falla; calla en
  la primera carga y en los refrescos que traen los mismos datos. Las zonas de carga llevan `aria-busy`.
- Gráficos: el SVG está oculto a las tecnologías de apoyo; cada figura tiene descripción (pico y días sin
  datos) y un botón «Show table» con la tabla de datos. El significado nunca depende solo del color: signo,
  flecha y palabras en las variaciones, forma en las marcas de serie, raya en los días sin datos.
- Las tarjetas KPI se leen como etiqueta, valor, unidad y variación en palabras («down 1.9% vs previous 14
  days, Provisional»). Durante el contador animado solo se expone el valor final.
- Tablas con `caption`, cabeceras con `scope` y una cabecera de fila por línea. No se añadió ordenación:
  el orden por defecto ya tiene sentido (fecha ascendente, ventas descendente).
- Tras un «Retry» correcto el foco va al título del panel. Destinos táctiles de 40 a 44 px.

Lista verificada:

| Comprobación | Resultado |
|---|---|
| axe-core en Vitest (6 estados × 2 temas, parte de `npm test`) | 0 violaciones |
| axe-core en Chromium (6 estados × 2 temas × 1440 y 375 px) | 0 violaciones en las 24 páginas |
| Contraste de lo que axe no decide, medido a mano | 116 medidas, 0 bajo el mínimo (tabla abajo) |
| Parejas de tokens en `theme.test.ts` | ≥ 4,5:1 texto, ≥ 3:1 gráficos, ambos temas |
| Teclado: recorrido completo | 16 paradas (10 controles), foco visible en todas, sin trampas |
| Árbol de accesibilidad (instantánea de Playwright) | Cabecera, tarjetas KPI y gráfico con tabla se leen en orden y con nombre |
| Reflujo a 320 px (400 %), 640 px (200 %) y 320×256 | Sin scroll horizontal ni texto recortado |
| `prefers-color-scheme`, `prefers-reduced-motion`, `prefers-contrast: more`, `forced-colors` | Comprobados con capturas en Chromium |
| `lang`, `color-scheme`, `theme-color`, título | Presentes (`document.test.ts`) |

No verificado: un lector de pantalla real (la instantánea del árbol de accesibilidad es el sustituto),
Firefox y Safari, y Windows en alto contraste con paletas reales (solo emulación de Chromium).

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

## Movimiento

Reglas:

- Solo `transform` y `opacity` (o texto que no cambia de caja): ninguna animación mueve el layout. CLS
  medido de 0,0059 (1440 px) y 0,0025 (375 px); el diseño anterior daba 0,062.
- Nada se repite en bucle salvo el brillo de los esqueletos, que desaparece con ellos. Nada parpadea.
- Sin librería de animación: CSS y `requestAnimationFrame`.
- Con `prefers-reduced-motion: reduce` todo queda en su estado final al instante: una regla global quita
  animaciones y transiciones CSS, y en JS `useReducedMotion` (que sigue la preferencia en vivo y la supone
  activa si el navegador no la informa) desactiva el contador, las animaciones de Recharts y el fundido del
  tema.

Qué se mueve:

| Movimiento | Detalle |
|---|---|
| Entrada de la página | Cabecera, filtros y paneles suben 12 px y aparecen, 420 ms, escalonados 70 ms; solo al cargar |
| Contador KPI | De 0 al valor en 900 ms la primera vez; del valor anterior al nuevo en 400 ms si cambia; nunca en un refresco con el mismo valor; la caja se dimensiona con el valor final |
| Datos sobre el esqueleto | Fundido de 220 ms |
| Esqueletos | Barrido de brillo de 1,6 s mientras se carga |
| Gráficos | Las series se dibujan y se transforman en 600 ms al cambiar los datos |
| Tema | Fundido de toda la página con View Transitions, 420 ms |
| Microinteracciones | Hover y pulsación en botones y filas, giro del chevron de la tabla |

El refresco periódico (frescura cada 30 s con la pestaña visible) no anima nada si los datos no cambian:
una traza de 70 s contra la API real registró dos consultas de frescura y 0 fotogramas animados, 0
animaciones, 0 cambios en las tarjetas y 0 anuncios.

## Responsive

Fluido de 320 a 1920 px y más: rejillas que pasan de 2 a 3 y 5 columnas, gráficos a una columna en móvil,
columnas secundarias de las tablas ocultas en pantallas estrechas (las unidades pasan bajo el nombre del
producto), relleno más ajustado por debajo de 24 rem y contenido de hasta 100 rem en pantallas muy anchas.
Comprobado a 320, 375, 768, 1024, 1440 y 1920 px, a 640 px (200 % de 1280) y 320×200 y 320×256 (400 %): sin
scroll horizontal, sin elementos fuera de la vista y sin texto recortado. El zoom se emula con el viewport
equivalente en píxeles CSS, no con el escalado de texto del sistema.

Colores forzados: marcas, esqueletos, opción de tema elegida y gráficos usan colores del sistema
(`CanvasText`, `GrayText`, `Highlight`). Contraste alto (`prefers-contrast: more`): texto secundario a ≥
9,5:1, bordes finos a ≥ 3:1, anillo de foco de 3 px y barra de filtros opaca.

## Rendimiento y tamaño

Build de producción (gzip), antes del rediseño y ahora:

| Recurso | Antes | Ahora |
|---|---|---|
| JS principal | 83,49 kB | 88,50 kB |
| CSS | 4,01 kB | 7,47 kB |
| Chunk de gráficos (carga diferida) | 126,93 kB | 128,57 kB |
| Fuentes (woff2, por `unicode-range`) | 0 | 69,4 kB en una página ES/FR/PT/EN; latin-ext solo si hace falta |

Total sin fuentes: +10,1 kB gzip.

Tarea larga del hilo principal (CPU a 4×, build de producción, API real): la primera renderización de
Recharts de todos los gráficos en un mismo commit era una tarea de 233–235 ms (1440 px) y 192–195 ms
(375 px). Medido aparte, evaluar el chunk de gráficos cuesta unos 50 ms; el resto es el primer render de
Recharts. Ahora los gráficos se montan de uno en uno, cada uno en su tarea, tras un esqueleto del mismo
tamaño: la tarea más larga baja a **150–154 ms y 139 ms**, los gráficos aparecen unos 60 ms más tarde y el
CLS no cambia. **Sigue por encima de los 50 ms.** Precargar el chunk en tiempo ocioso no mejoró nada y se
descartó. El contador KPI, medido sin gráficos, no produce ninguna tarea larga.

## Cómo repetir las comprobaciones visuales

Las comprobaciones automáticas van en `npm test` (incluida la batería de axe en ambos temas). Las visuales
usan `playwright-cli` (herramienta opcional del host, no es dependencia de `web/`) con los scripts de
`web/visual-checks/`:

```sh
cd web
npm run dev                                  # :5173, reenvía /api a localhost:5000
sh visual-checks/run.sh shots                # capturas: 3 anchos × 2 temas y los estados
sh visual-checks/run.sh axe-browser          # axe en Chromium, 24 páginas
sh visual-checks/run.sh contrast-compute     # contraste aplanado de lo que axe no decide
sh visual-checks/run.sh keyboard             # recorrido de teclado
sh visual-checks/run.sh responsive           # reflujo 320–1920, zoom 200/400 %
sh visual-checks/run.sh modes                # colores forzados y contraste alto
sh visual-checks/run.sh aria                 # instantáneas del árbol de accesibilidad
npm run build && npx vite preview --port 4173
sh visual-checks/run.sh strips http://127.0.0.1:4173/          # tiras de fotogramas del movimiento
sh visual-checks/run.sh perf http://127.0.0.1:4173/            # CLS y tareas largas con CPU a 4×
sh visual-checks/run.sh refresh-trace http://127.0.0.1:4173/   # 70 s de refrescos sin cambios
```

Los resultados se guardan en `web/.visual-checks/` (ignorado por git). Las tiras de movimiento usan el reloj
falso de Playwright para el JS y la Web Animations API para pausar y situar las animaciones CSS.

## Límites conocidos

- `light-dark()` deja fuera a navegadores anteriores a Chrome 123, Safari 17.5 y Firefox 120.
- El primer render de Recharts sigue dejando una tarea de unos 150 ms con CPU a 4×; bajar de 50 ms pide
  una librería de gráficos más ligera o SVG propio.
- Cada cambio de filtro hace dos peticiones de KPIs de país (el periodo y el anterior, para la variación).
- La variación «Provisional» usa un umbral fijo de 6 días, tomado del retraso máximo observado de las
  líneas tardías (1–5 días).
- Los campos de fecha son nativos: su aspecto y sus paradas de teclado dependen del navegador.
- Sin lector de pantalla real ni Firefox/Safari en la verificación.
