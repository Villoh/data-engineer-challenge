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
| `accent-soft` | `#dcefea` | `#163a35` | Fondo de chips de acento y del degradado de la tarjeta de Ventas |
| `on-accent` | `#ffffff` | `#0c1a18` | Texto sobre `accent` |
| `series-2` | `#c0502a` | `#f08a5d` | Serie de devoluciones |
| `series-2-soft` | `#f8e3d9` | `#3d2318` | Fondo de los chips de icono de devoluciones |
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
- Barra de filtros compacta y fija al hacer scroll (solo desde `sm` y en pantallas altas, y solo entonces con
  desenfoque de fondo), con la duración del periodo. Cada panel muestra el país filtrado como chip de texto.
- Selectores propios (País, Tienda, Límite) y un calendario de rango propio, compartido por From y To: ver
  «Selector y calendario» más abajo.
- Tarjetas KPI con jerarquía: Ventas destaca por tamaño y por un degradado suave de `accent-soft` a `sunken`
  (no por una franja lateral: no hay franjas de acento en el borde izquierdo en ninguna parte). Cada métrica
  lleva un chip redondo de 24 px con icono (tendencia, devolución, ticket, caja, moneda, porcentaje); el
  tinte del chip enlaza la cifra con la serie de su gráfico y el icono nombra la métrica, así que nada depende
  solo del color. Los pies de los gráficos usan el mismo chip (línea o barras). Variación frente al periodo
  anterior de la misma duración (mismo endpoint). La variación solo aparece si el periodo anterior tiene al menos tantos
  días con datos como el actual y se marca «Provisional» si el rango termina en los 6 últimos días, que aún
  reciben líneas tardías.
- Nota de moneda en las cabeceras de «Country KPIs» y «Top products» cuando las tiendas del país no venden en
  EUR: «Amounts in EUR, converted from GBP at each day's rate». Las cifras de país y de productos son EUR por
  contrato y cada línea se convierte con el tipo de su día de negocio. La moneda local sale de los datos de
  `/v1/stores` de ese país (nunca de una tabla país-moneda escrita a mano); para países en EUR no hay nota. El
  panel de tienda sigue mostrando local y EUR.
- Gráficos con el pico etiquetado y escrito en el pie, banda rayada para los días sin datos y una marca de
  2 px para los ceros reales.
- Tabla diaria con 10 días y «Show all N days»; tabla de productos con barra de cuota decorativa.
- Estados de carga con esqueletos de la misma geometría que el contenido, errores con «Retry», vacíos con
  icono y texto, y «No data yet» antes de la primera carga.

### Selector y calendario

El navegador dibuja la lista de opciones de `<select>` y el calendario de `<input type="date">`, y el CSS no
puede darles estilo, así que se sustituyeron por componentes propios que siguen los patrones de WAI-ARIA APG.

**Dependencia: ninguna.** Se midió el coste en un build mínimo de Vite (gzip): react-aria-components con
Select y DatePicker, +100 kB; @radix-ui/react-select solo, +30 kB y sin selector de fecha. Ambos superaban el
presupuesto de +25 kB. Los dos componentes hechos a mano cuestan +3,8 kB de JS y +1,0 kB de CSS gzip, con
pruebas de teclado propias (`Select.test.tsx`, `DateRangePicker.test.tsx`). El calendario de rango que
sustituyó a los dos calendarios sueltos añadió +1,5 kB gzip.

`Select` (`web/src/components/Select.tsx`), patrón *select-only combobox*:

- El foco se queda en el combobox; la opción activa se anuncia con `aria-activedescendant`. El listbox está
  siempre en el DOM (oculto y vacío al cerrarse) para que `aria-controls` apunte siempre a algo real.
- Cerrado: flechas, Intro y Espacio abren sobre la opción elegida; Inicio y Fin abren en la primera o la
  última; teclear letras abre y salta (búsqueda por prefijo, 500 ms; repetir una letra recorre las que
  empiezan por ella).
- Abierto: flechas, Inicio, Fin, RePág y AvPág (10 opciones), Intro o Espacio eligen, Alt+Arriba elige,
  Escape cierra sin cambiar, Tab acepta la opción activa y deja pasar el foco, clic con puntero, perder el
  foco cierra.
- La opción elegida lleva marca de verificación, negrita y `aria-selected`: no solo color. Grupos con
  nombre (regiones en el selector de tienda). Opciones de 44 px. El desplegable se gira hacia arriba si no
  cabe y se desplaza para no salirse de la pantalla; las listas planas miden al menos 10 rem.

`DateRangePicker` (`web/src/components/DateRangePicker.tsx`), patrón *date picker dialog* con un rango
encima, como en Booking o Skyscanner:

- Dos campos de texto, From y To, que admiten teclear la fecha en **formato ISO `YYYY-MM-DD`** (descrito
  con `aria-describedby`). Se muestra ISO y no el formato local a propósito: es inequívoco entre ES, FR, PT,
  GB y MX, donde «03/11» significa cosas distintas. Una fecha que no es real se rechaza antes de pedir nada
  a la API («Enter dates as YYYY-MM-DD»), y From posterior a To da «From must not be after To».
- Cada campo tiene un botón («Choose start date», «Choose end date») y los dos abren **el mismo** diálogo
  modal (`aria-modal`, Tab no sale de él). El diálogo se titula con el extremo que se está eligiendo
  («Choose start date» o «Choose end date»), y el foco cae en el día de ese extremo.
- Desde 768 px se ven dos meses seguidos con los controles de mes y año compartidos; por debajo, uno. Por
  debajo de 30 rem es una hoja inferior sobre un velo; por debajo de 22 rem los días bajan de 44 a 42 px
  para que una semana quepa en 320 px sin desplazamiento lateral.

Modelo del rango (función pura `pickDay` en `web/src/lib/dates.ts`, con su prueba):

- Abrir desde From empieza por el inicio. El primer clic o Intro fija el inicio y deja el fin pendiente
  (el título pasa a «Choose end date» y la línea de estado dice «Start 1 October 2026. Choose the end
  date.»); el segundo fija el fin. Si el fin es anterior al inicio, se intercambian (sin error). Un tercer
  clic empieza un rango nuevo.
- Abrir desde To con un rango válido mueve solo el fin; con un rango inválido empieza por el inicio.
- Mientras el fin está pendiente, la banda se dibuja hasta el día bajo el puntero o con el foco, y ese día
  lleva un anillo discontinuo; nunca pasa de «data up to».
- Con los dos extremos, en escritorio el diálogo se cierra, el foco vuelve al botón del campo y el
  anunciador global dice «From 1 October 2026 to 6 November 2026, 37 days». En la hoja inferior no se
  cierra solo: aparece «Done», porque cerrar con el segundo toque taparía el resultado al instante y un
  toque fallido en un móvil se corrige con otro toque antes de confirmar. Escape, el velo o un clic fuera
  cancelan: los campos no cambian hasta confirmar, así que no hay nada que restaurar.
- El rango vive en el mismo estado que antes (los campos); la validación y el chip «Period N days» no
  cambian.

Dibujo: inicio y fin son círculos rellenos (`accent`, texto `on-accent`); los días intermedios llevan una
banda `accent-soft` que une las celdas, se redondea en los bordes de cada semana y sigue en la fila
siguiente. Hoy lleva un anillo y `aria-current="date"`. El color nunca es la única señal: banda, círculos y
el nombre de cada día («start of range», «end of range», «in range», además de `aria-selected`). Con
contraste alto la banda lleva bordes `accent`; en colores forzados, bordes `Highlight` y círculos
`Highlight`/`HighlightText`. No se anima (nada que quitar con movimiento reducido).

Mapa de teclado (en la cuadrícula):

| Tecla | Acción |
|---|---|
| Flechas izquierda/derecha | Día anterior/siguiente (cruza al otro mes visible) |
| Flechas arriba/abajo | Mismo día de la semana anterior/siguiente |
| Inicio / Fin | Lunes / domingo de la semana |
| RePág / AvPág | Mes anterior/siguiente |
| Mayús + RePág / AvPág | Año anterior/siguiente |
| Intro o Espacio | Elige el día (inicio o fin, según el título) |
| Escape | Cierra sin cambiar nada y devuelve el foco al botón del campo |
| Tab / Mayús + Tab | Recorre los botones de mes y año, el día con foco y «Done»; no sale del diálogo |

Los botones de mes y año conservan el foco; los títulos de mes son `aria-live`.

- Los días posteriores a «data up to» están deshabilitados (`aria-disabled`, tachados, «not loaded yet» en
  el nombre); al intentar elegir uno, la línea de estado del diálogo explica por qué y la leyenda lo repite.
- La API no publica la primera fecha con datos, así que no se deshabilita nada por delante: los días **sin
  datos** se pueden elegir (un rango puede incluirlos) y llevan una franja rayada y «no data» en su nombre.
  Salen de `/v1/kpis/daily` para los meses visibles, en una sola consulta: la cuadrícula se pinta al
  instante y las marcas llegan después sin mover nada; la consulta espera 200 ms a que los meses dejen de
  cambiar (no una por tecla); si una consulta de país ya en caché los cubre, responde sin petición. Sobre la
  banda la raya pasa a `muted` y sobre un círculo relleno a `on-accent`, para seguir en ≥ 3:1.

Partes de los patrones APG que **no** se implementaron:

- Calendario: sin botones OK y Cancelar en escritorio (Intro o clic eligen, Escape cancela; en la hoja
  inferior hay «Done»); el nombre del botón no incluye la fecha elegida (el campo de al lado la muestra); no
  hay aviso en vivo de «las flechas navegan por las fechas»; los botones de año anterior y siguiente nunca
  se deshabilitan (la API no da la primera fecha con datos); el fondo no es `inert` (solo `aria-modal` y el
  bloqueo de Tab); no se puede deslizar entre meses en pantallas táctiles. APG no define un patrón de rango:
  el nombre de cada día y el anuncio final suplen esa parte; la vista previa de la banda no se anuncia día a
  día (solo el resultado). Con el puntero, la vista previa sigue al día bajo el puntero; con teclado, al día
  con foco.
- Selector: sin opciones deshabilitadas (no hacen falta); Alt+Abajo se comporta como Abajo (abre sobre la
  opción elegida, que es lo que pide APG); el listbox no es una parada de tabulación aparte, como manda el
  patrón *select-only*.

Las animaciones de apertura son transiciones `@starting-style`, que la regla global de movimiento reducido
desactiva.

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
| axe-core en Vitest (cargado, error, vacío, selector de país y calendario de rango abiertos en claro; cargado en oscuro; parte de `npm test`) | 0 violaciones |
| axe-core en Chromium (6 estados y 3 estados abiertos × 2 temas × 1440 y 375 px) | 0 violaciones en las 36 páginas |
| axe-core en Chromium sobre el calendario de rango abierto (rango elegido y fin pendiente × 2 temas × 1440 y 375 px) | 0 violaciones en las 8 páginas |
| Teclado: elegir país y rango de fechas solo con teclado | Hecho en Chromium: «Choose start date», RePág, Inicio, Abajo, Intro (inicio), AvPág, Derecha ×2, Intro (fin); campos, chip y anuncio actualizados; desde To, Escape deja el rango igual y devuelve el foco |
| Contraste de lo que axe no decide, medido a mano | 116 medidas, 0 bajo el mínimo (tabla abajo) |
| Parejas de tokens en `theme.test.ts` | ≥ 4,5:1 texto, ≥ 3:1 gráficos, ambos temas |
| Teclado: recorrido completo | 12 paradas (10 controles), foco visible en todas, sin trampas |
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

Añadidos con los nuevos componentes (fijados en `theme.test.ts`):

| Elemento | Mín. | Claro | Oscuro |
|---|---|---|---|
| Texto de la tarjeta de Ventas sobre su degradado (peor punto de 21 paradas): fg / muted / ok-ink / danger | 4.5:1 | 14,39 / 5,61 / 5,71 / 5,47 | 10,84 / 4,86 / 7,51 / 6,07 |
| Icono de chip: accent-ink sobre accent-soft | 3:1 | 5,9 | 7,81 |
| Icono de chip: series-2 sobre series-2-soft | 3:1 | 3,84 | 5,85 |
| Franja «sin datos» del calendario: border-strong sobre surface | 3:1 | 3,64 | 3,7 |
| Día elegido (inicio y fin del rango): on-accent sobre accent | 4.5:1 | 5,22 | 8,41 |
| Día dentro del rango: fg sobre la banda accent-soft (fijado en `theme.test.ts`) | 4.5:1 | 14,39 | 10,84 |
| Anillo de hoy y del fin pendiente: accent sobre la banda | 3:1 | 4,37 | 5,85 |
| Raya «sin datos» sobre la banda: muted sobre accent-soft | 3:1 | 5,61 | 4,86 |
| Raya «sin datos» sobre un extremo: on-accent sobre accent | 3:1 | 5,22 | 8,41 |

Con los desplegables abiertos, axe deja además como incompletos el contenido tapado por el desplegable
(`bgOverlap`), las opciones parcialmente fuera de la caja con scroll de la lista (`elmPartiallyObscured`; fg
sobre surface) y el texto de la tarjeta degradada (`bgGradient`, medido arriba).

## Recorrido de teclado

Pantalla cargada a 1440 px, solo teclado: **12 paradas de tabulación**, todas con anillo de foco visible de
2 px, sin trampas: después de la última, el foco sale al navegador, y `Mayús+Tab` recorre hacia atrás.

Las 12 paradas son 10 controles. Cada fecha tiene dos paradas: el campo de texto, que dibuja el anillo en su
marco, y su botón del calendario (los dos botones abren el mismo calendario de rango). Antes, con los campos de fecha nativos de Chrome, eran 16 paradas: cuatro
por fecha.

| Paradas | Control |
|---|---|
| 1 | Enlace «Skip to content» (lleva el foco a `<main>`) |
| 2 | Grupo de tema (una sola parada; las flechas cambian de opción) |
| 3 | País (combobox) |
| 4–5 | Fecha «From» (campo de texto, botón «Choose start date») |
| 6–7 | Fecha «To» (campo de texto, botón «Choose end date») |
| 8 | «Show table» del gráfico de ventas |
| 9 | «Show table» del gráfico de devoluciones |
| 10 | «Show all 28 days» de la tabla diaria |
| 11 | Tienda (combobox) |
| 12 | Límite de productos (combobox) |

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
| JS principal | 83,49 kB | 94,13 kB |
| CSS | 4,01 kB | 8,83 kB |
| Chunk de gráficos (carga diferida) | 126,93 kB | 128,60 kB |
| Fuentes (woff2, por `unicode-range`) | 0 | 69,4 kB en una página ES/FR/PT/EN; latin-ext solo si hace falta |

Total sin fuentes: +17,1 kB gzip. De ellos, +5,5 kB son del selector y el calendario propios, la nota de
moneda y los chips de icono, y +1,5 kB del calendario de rango que unió From y To.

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
sh visual-checks/run.sh range                # calendario de rango: capturas, modos, axe abierto, teclado
sh visual-checks/run.sh axe-browser          # axe en Chromium, 36 páginas (incluye desplegables abiertos)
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
- Las fechas se escriben y se muestran en ISO (`YYYY-MM-DD`), no en el formato local.
- La API no publica la primera fecha con datos: el calendario marca los días sin datos, pero no impide
  elegirlos ni limita la navegación hacia atrás.
- Selector y calendario son propios: cualquier cambio en su teclado debe mantener sus pruebas.
- Sin lector de pantalla real ni Firefox/Safari en la verificación.
