# Documentación

Índice de la documentación del proyecto. Si es la primera vez, lee el [readme](../README.md) de la raíz (qué se ha decidido y por qué) y después lo que necesites de esta tabla.

## Para quien evalúa

| Documento | Para qué sirve | Léelo si quieres |
|---|---|---|
| [operacion.md](operacion.md) | Requisitos, variables de entorno, cada objetivo de `make`, flujo de evaluación, duraciones, logs y fallos frecuentes | Ejecutar todo sin preguntar |
| [arquitectura.md](arquitectura.md) | Capas, regla de dependencias, puertos abstractos, cómo se hace cumplir y topología de contenedores | Leer el código con un mapa |
| [modelo-de-datos.md](modelo-de-datos.md) | Bronze, silver, gold, `V_SALES_LINES` columna a columna, SCD2, FX y las reglas que impuso el dato con su evidencia | Comprobar los datos de la vista |
| [verificacion.md](verificacion.md) | Tests por nivel, `make reconcile`, dbt, selfcheck, prueba de carga, resultados medidos y lo no verificado | Reproducir las comprobaciones |
| [api-y-dashboard.md](api-y-dashboard.md) | Endpoints con ejemplos, errores, recarga y frescura, vistas y estados del dashboard | Probar la API o el dashboard |
| [mcp.md](mcp.md) | Servidor MCP: herramientas, paridad con la API, seguridad y cómo conectarlo | Probar el MCP |
| [dashboard-diseno.md](dashboard-diseno.md) | Sistema de diseño, accesibilidad verificada, movimiento y rendimiento del dashboard | Revisar la web |
| [ci-e2e.md](ci-e2e.md) | Jobs de CI, el extremo a extremo y qué no demuestra | Reproducir la verificación automática |
| [incrementalidad.md](incrementalidad.md) | dbt incremental: diseño, trampas, prueba de equivalencia y medidas | Entender por qué es opcional |

## Referencia interna (`referencia/`)

Contratos entre módulos y registro del diseño. Se escribieron durante el desarrollo; para entender el sistema bastan los cinco documentos de arriba.

| Documento | Contenido | Para quién |
|---|---|---|
| [referencia/bronze.md](referencia/bronze.md) | Tablas de bronze, claves, columnas y reglas de PII | Quien lee el DDL o los cargadores |
| [referencia/gold.md](referencia/gold.md) | Objetos de serving que lee la API | Quien toca la API o gold |
| [referencia/dbt.md](referencia/dbt.md) | Proyecto dbt: modelos, orden de ejecución, lo comprobado en Snowflake y lo pendiente | Quien ejecuta dbt a mano |
| [referencia/plan.md](referencia/plan.md) | Plan histórico y reparto de tareas. Su texto hexagonal está superado por [arquitectura.md](arquitectura.md) | Quien quiera saber cómo evolucionó el diseño |

## Enunciado

El enunciado original de la prueba está aislado en [enunciado/readme.md](enunciado/readme.md), tal como lo entregó el evaluador (solo se ajustaron sus enlaces relativos).

## Fuera de `docs/`

| Documento | Contenido | Para quién |
|---|---|---|
| [`../AGENTS.md`](../AGENTS.md) | Convenciones del repositorio: restricciones, TDD, commits, estilo | Quien contribuya |
| [`../tests/fixtures/README.md`](../tests/fixtures/README.md) | Casos sucios cubiertos por los fixtures | Quien lea los tests |

Contratos del kit (no se modifican): `contracts/serving-api.yaml`, `contracts/contract.json` y `contracts/sales-enriched.schema.json`.
