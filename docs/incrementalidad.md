# Incrementalidad en silver y gold

`run-day` y `backfill` reconstruyen por defecto todo silver y gold. Es correcto, idempotente y absorbe solo las líneas tardías, y con este volumen (338 k líneas de pos-a, 150 k de pos-b) cuesta unos 16 s. Hay una versión **incremental opt-in** de las tres tablas pesadas. Está probada equivalente a la reconstrucción completa en Snowflake real, pero **a este volumen no es más rápida: es un 29 % más lenta**. Por eso no es el comportamiento por defecto. Sirve para cuando el volumen crezca; hoy no gana nada.

## Cómo activarla

| Variable | Efecto |
|---|---|
| `DBT_INCREMENTAL=1` | `run-day` y `backfill` construyen las tres tablas incrementalmente. Sin ella, todo se reconstruye como siempre |
| `DBT_FULL_REFRESH=1` | Fuerza una reconstrucción completa aunque `DBT_INCREMENTAL` esté activa. Es la salida de emergencia |
| `DBT_LOOKBACK_HOURS` | Margen que se relee por debajo de la marca de agua (6 por defecto) |

Se leen en `src/retail/config.py` (`DbtSettings`) y compose las pasa al contenedor `job`. **`deploy` siempre reconstruye todo** (`dbt run --full-refresh`), sea cual sea el entorno.

Cuándo usar `DBT_FULL_REFRESH=1`: tras cambiar a mano datos de bronze, tras editar un modelo de silver o gold (un cambio de lógica no se propaga a las filas ya calculadas), si una ejecución incremental falló a medias y se quiere partir de cero, o ante cualquier duda. Una reconstrucción completa deja exactamente el estado que dejaría haber ejecutado siempre en completo.

## Qué es incremental y qué no

| Modelo | Tratamiento | Por qué |
|---|---|---|
| `stg_pos_a_lines`, `stg_pos_b_lines` | Incremental (marca de agua de bronze) | Son el grueso del coste de silver |
| `fct_sales_line` | Incremental (compara de qué se construyó) | El join con tres dimensiones y dos funciones de ventana |
| `stg_*_parsed` | Vista, completa | Parsear JSON es barato (≈1 s) y las versiones se resuelven sobre todo el historial |
| `stg_catalog_changes`, `stg_store_snapshots`, `stg_fx_rates`, `stg_rejected_rows`, `dim_store`, `dim_product`, `fct_fx_rate` | Completos | Pequeños o dependientes de todo el historial por naturaleza |
| `agg_store_day`, `agg_model_country_day`, vistas | Completos | Son contrato: `assert_gold_serving_contract` fija sus columnas, así que no pueden llevar columnas de control, y son un único `group by` sobre el hecho. Recalcularlos enteros equivale a recalcular «cada tienda/día/modelo afectado» |

## Diseño

Estrategia `delete+insert` sobre el grano de cada tabla (no `merge`): un `merge` no puede borrar una clave cuya última versión pasó a `qty = 0`. Una clave que debe desaparecer se escribe como fila `_deleted = true`, que sustituye a la fila vieja, y un `post_hook` borra después esas filas. `on_schema_change = append_new_columns`: si una tabla venía de antes de esto, las columnas nuevas se añaden y las filas viejas se recalculan una vez.

### Silver (`stg_pos_a_lines`, `stg_pos_b_lines`), clave `(ticket_id, line_no)`

- Las vistas `parsed` exponen `loaded_at` (el `_LOADED_AT` de bronze). Cada línea guarda `_loaded_at` (el máximo sobre todos los mensajes de su clave) y `_timezone` (la zona usada).
- **Claves afectadas** = claves con algún mensaje con `loaded_at >= max(_loaded_at) - lookback` **más** las claves de las tiendas «tocadas»: una tienda queda tocada si acaba de volverse conocida (no tiene ninguna línea en la tabla: sus ventas anteriores se excluían por `UNKNOWN_STORE` y sus mensajes son viejos) o si su zona horaria actual difiere de la guardada en sus líneas.
- Las claves afectadas se recalculan **con todos sus mensajes**, y la versión ganadora (`is_latest`) se decide sobre el historial completo, igual que en la reconstrucción completa. Una versión que llega tarde, una versión antigua que llega después de la buena y una versión con `qty = 0` se resuelven igual.

### Hecho (`fct_sales_line`), clave `line_key`

No usa marca de agua. Guarda de qué se construyó cada fila y la recalcula cuando eso ya no coincide con lo que se usaría hoy:

| Columna | Qué es |
|---|---|
| `_line_hash` | `hash` de los campos de la línea de silver |
| `_store_hash` | `hash_agg` de **todas** las filas de `dim_store` de esa tienda |
| `_product_hash` | `hash_agg` de **todas** las filas de `dim_product` de ese SKU |
| `_units_per_eur` | La cotización con la que se convirtió |

Una línea se recalcula si no está en la tabla, si cualquiera de los cuatro valores cambió, y las claves de la tabla que ya no están en silver se borran. El SQL de resolución (región, familia y precio vigentes, cotización a la fecha de negocio) es el mismo de la reconstrucción completa, ejecutado solo sobre esas líneas. No necesita saber *cuándo* llegó el cambio: una fila de catálogo tardía, un cambio de tienda, una cotización publicada tarde o una línea corregida se detectan solos.

## Las trampas y cómo se cubre cada una

| Trampa | Cómo se resuelve |
|---|---|
| Líneas con 1-5 días de retraso | Su mensaje se carga después: `loaded_at` supera la marca de agua y su clave se recalcula |
| Una `version` nueva sustituye a la vieja | La clave se recalcula con todos sus mensajes: gana la mayor `version`, luego `exported_at` |
| Una versión **antigua** que llega tarde | Se recalcula la clave y sigue ganando la mayor versión: la fila no cambia |
| La última versión pone `qty = 0` | La clave queda sin línea: se escribe `_deleted` y desaparece de silver, y el hecho la borra al no estar ya en silver |
| Una fila de dimensión tardía cambia líneas **ya procesadas** | Cambia `_product_hash` / `_store_hash`: se recalculan las líneas de ese SKU o tienda, aunque no se haya tocado ningún mensaje de venta |
| Cotización publicada tarde | Cambia `_units_per_eur` de las líneas de esa moneda y día |
| Una tienda pasa a ser conocida tarde | Sin líneas en la tabla: queda «tocada» y recupera sus mensajes viejos |
| Cambia la zona horaria de una tienda | `_timezone` guardada distinta de la actual: se recalculan las líneas de la tienda (cambia su `business_date`) |
| Un SKU que nunca llega al catálogo | Sigue fuera del hecho, como en la completa. Su línea se reevalúa en cada ejecución (no está en la tabla) y no produce fila: coste mínimo y estable |
| Fallo a mitad de una ejecución | La marca de agua es el máximo `_loaded_at` de las propias filas: si no llegó a escribirse, la siguiente ejecución relee desde antes. Sin estado externo que se desincronice |
| Reloj | Solo se comparan valores de bronze con valores de bronze: no se mezcla con la hora de dbt |

El margen (`lookback`) cubre cargas que confirman con retraso respecto a su `_LOADED_AT`. Relee siempre la última carga entera, por diseño: es idempotente.

### Nota sobre colisiones de hash

`hash` y `hash_agg` de Snowflake son de 64 bits. Una línea o una dimensión cambiada pasaría inadvertida solo si el hash nuevo coincidiera con el guardado: probabilidad del orden de 2⁻⁶⁴ (≈ 5·10⁻²⁰) por línea modificada. A este volumen es despreciable y, si importara, `DBT_FULL_REFRESH=1` la elimina. No se usa `md5` para no pagar un `concat` de texto por cada línea.

## La prueba de equivalencia

`scripts/incremental_proof.py` (no corre en CI: gasta warehouse). Se ejecuta con `uv run python scripts/incremental_proof.py` con las credenciales de Snowflake en el entorno, usa su propio prefijo `OPS_` y lo borra al terminar.

1. Clona el bronze real (`CREATE SCHEMA OPS_BRONZE CLONE BRONZE`, sin copia) y reparte los `_LOADED_AT` en días (los reales están a minutos porque se cargaron de una sentada).
2. **Reproduce la llegada**: retira de la copia las filas cargadas después del primer corte, construye en completo (estado S0), y las devuelve lote a lote por `_LOADED_AT` (7 lotes), ejecutando la construcción incremental tras cada uno.
3. Compara **cada tabla y vista de silver y gold** con una construcción completa nueva de la copia terminada: número de filas, `EXCEPT` en ambos sentidos (0 filas) y un `hash_agg` independiente del orden, sobre las columnas que no son de control.
4. **Cinco escenarios** sobre ese estado, cada uno con ejecución incremental, construcción completa nueva y la misma comparación, más una comprobación de que el escenario cambió de verdad lo que debía (para que no sea vacío):
   - versiones tardías de una línea: una corrección (v2 con otro importe), otra cuya última versión tiene `qty = 0` (la línea debe desaparecer) y una versión antigua que llega tarde (debe ignorarse);
   - una fila de catálogo tardía que cambia familia y precio de líneas anteriores del SKU (solo las posteriores a su instante);
   - una cotización de un día sin cotización (fin de semana) que cambia los importes en EUR de ese día;
   - una tienda cuya zona horaria cambia (se mueven fechas de negocio de ~25 k líneas);
   - un SKU que no llega nunca al catálogo (en silver, fuera del hecho).
5. `dbt test` sobre el resultado incremental de la reproducción (antes de los escenarios, que alteran bronze a propósito): **182 pruebas, 182 correctas** (las 165 existentes más 17 unitarias nuevas del camino incremental).

Resultado de la última ejecución: **96 comparaciones (16 objetos × estado de la reproducción + 5 escenarios), todas con 0 filas de diferencia en ambos sentidos, mismo número de filas y mismo hash; los cinco escenarios cambiaron lo esperado; 182/182 pruebas de dbt.** El script sale con código 0 solo si todo eso se cumple.

Lo que reescribe cada ejecución incremental (filas de las tres tablas), de una tabla de 338 k / 150 k / 488 k:

| Situación | `stg_pos_a_lines` | `stg_pos_b_lines` | `fct_sales_line` |
|---|---|---|---|
| Un día nuevo (lotes 5 y 7) | 8-17 k | 3,8 k | 3,7-8,5 k |
| Nada nuevo (lote 6, 1 fila) | 8 k (la última carga, por el margen) | 3,8 k | 0 |
| Escenario: fila de catálogo tardía | 9 | 3,8 k | 5,9 k |
| Escenario: cotización tardía | 9 | 3,8 k | 4,5 k |
| Escenario: cambio de zona horaria de una tienda | 25 k | 3,8 k | 25 k |

## Tiempos, sin adornos

`dbt run` completo, reloj de pared, incluye ≈3 s de arranque de dbt. Mediana de tres:

| | Segundos |
|---|---|
| Reconstrucción completa (`--full-refresh`), 3 ejecuciones: 17,3 / 16,3 / 16,4 | **16,4** |
| Incremental, los tres últimos lotes diarios: 19,4 / 21,3 / 22,6 | **21,3** |

La incremental es **un 29 % más lenta**, no más rápida. Por qué: sigue evaluando la vista `parsed` entera dos veces (para las claves afectadas y para su historial), calcula los hashes de las 488 k líneas del hecho y paga el `delete` más el `insert`. El trabajo que ahorra (las ventanas y los joins de unas pocas miles de filas en vez de 488 k) es menor que ese coste fijo con este volumen, y Snowflake con un X-SMALL paraleliza bien las tablas completas. La regla acordada para activarla por defecto era «equivalente en todos los escenarios y al menos un 30 % menos de tiempo»; lo primero se cumple y lo segundo no, así que queda **opt-in**.

Cuándo valdría la pena: cuando la reconstrucción completa tarde minutos, no segundos (decenas de millones de líneas), porque el coste fijo de la incremental no crece con el historial y el de la completa sí. No se ha medido ese punto de cruce.

## Límites conocidos

- La vista `parsed` y los modelos pequeños siguen siendo completos; con mucho más volumen también habría que hacer incremental el parseo (por mensajes cargados desde la marca de agua).
- Los agregados se recalculan enteros (ver arriba). Con un hecho grande habría que hacerlos incrementales con un diario de grupos tocados y, para no añadir columnas de control a objetos de contrato, con una tabla de estado aparte.
- Las líneas de un SKU sin catálogo se reevalúan en cada ejecución (producen una fila `_deleted` y desaparecen).
- La marca de agua compara con `_LOADED_AT` de bronze, que fija Snowflake al insertar. Si una carga concurrente confirmara con más de `DBT_LOOKBACK_HOURS` de retraso, perdería filas; `deploy` o `DBT_FULL_REFRESH=1` lo corrigen.
- El hecho depende de que `(ticket_id, line_no)` sea único entre pos-a y pos-b (ya lo exige una prueba).
- La prueba corre sobre un único dataset (el de desarrollo) y sobre escenarios fabricados; no sustituye a una ejecución real larga.
