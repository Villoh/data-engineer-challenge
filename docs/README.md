# Documentación

Índice de la documentación del proyecto. Si es la primera vez, lee el [README](../README.md) de la raíz (qué se ha decidido y por qué) y después lo que necesites de esta tabla.

## Para quien evalúa

| Documento | Para qué sirve | Léelo si quieres |
|---|---|---|
| [OPERACION.md](OPERACION.md) | Requisitos, variables de entorno, cada objetivo de `make`, flujo de evaluación, duraciones, logs y fallos frecuentes | Ejecutar todo sin preguntar |
| [ARQUITECTURA.md](ARQUITECTURA.md) | Capas, regla de dependencias, puertos abstractos, cómo se hace cumplir y topología de contenedores | Leer el código con un mapa |
| [MODELO-DE-DATOS.md](MODELO-DE-DATOS.md) | Bronze, silver, gold, `V_SALES_LINES` columna a columna, SCD2, FX y las reglas que impuso el dato con su evidencia | Comprobar los datos de la vista |
| [VERIFICACION.md](VERIFICACION.md) | Tests por nivel, `make reconcile`, dbt, selfcheck, prueba de carga, resultados medidos y lo no verificado | Reproducir las comprobaciones |
| [API-Y-DASHBOARD.md](API-Y-DASHBOARD.md) | Endpoints con ejemplos, errores, recarga y frescura, vistas y estados del dashboard | Probar la API o el dashboard |

## Contratos y referencia

| Documento | Contenido | Para quién |
|---|---|---|
| [CHALLENGE.md](CHALLENGE.md) | Enunciado original de la prueba | Quien evalúa |
| [BRONZE.md](BRONZE.md) | Tablas de bronze, claves, columnas y reglas de PII | Quien lee el DDL o los cargadores |
| [GOLD.md](GOLD.md) | Objetos de serving que lee la API | Quien toca la API o gold |
| [DBT.md](DBT.md) | Proyecto dbt: modelos, orden de ejecución, lo comprobado en Snowflake y lo pendiente | Quien ejecuta dbt a mano |
| [PLAN.md](PLAN.md) | Plan histórico y reparto de tareas. Su texto hexagonal está superado por [ARQUITECTURA.md](ARQUITECTURA.md) | Quien quiera saber cómo evolucionó el diseño |
| [`../AGENTS.md`](../AGENTS.md) | Convenciones del repositorio: restricciones, TDD, commits, estilo | Quien contribuya |
| [`../tests/fixtures/README.md`](../tests/fixtures/README.md) | Casos sucios cubiertos por los fixtures | Quien lea los tests |

Contratos del kit (no se modifican): `contracts/serving-api.yaml`, `contracts/contract.json` y `contracts/sales-enriched.schema.json`.
