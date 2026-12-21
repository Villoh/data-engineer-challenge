# AGENTS.md

Conventions for every agent and human working in this repo. Read this first, then `docs/referencia/plan.md`.

## Project

Retail Sales Lakehouse: HTTP + Kafka sources -> Snowflake (bronze/silver/gold, star schema) -> API -> dashboard, plus a streaming enrichment job publishing `sales.enriched`. The challenge statement is `docs/enunciado/readme.md`; the decisions, architecture and task split are in `docs/referencia/plan.md`.

## Hard constraints

- **Do not modify** `contracts/`, `source-system/`, `platform/`, `selfcheck/`, `setup/`. The evaluation uses its own copies.
- Runtime code **never reads** `source-system/data`. It reads the source HTTP API and Kafka topics only. Tests may use small committed fixtures in `tests/fixtures/`.
- **No hardcoded dates, stores, SKUs, countries or currencies.** The evaluation dataset is different.
- The Makefile targets in the execution contract (`deploy`, `stream`, `backfill`, `run-day`, `test`, `api`, `web`, `stop`) keep their names, parameters and behavior. They only delegate to `python -m retail ...` or `docker compose`.
- Configuration comes **only from environment variables**, read in one place: `src/retail/config.py`. Nobody else touches `os.environ`.
- Secrets (`.env`, `secrets/`, keys) are never committed, logged or baked into images. PII (emails, loyalty ids) is never loaded into Snowflake.
- Everything runs in Docker except `make dev-*`. Anything needing Node or other runtimes is encapsulated in an image.
- **Only the lead pushes**, and only `main` to `origin` (`Villoh/data-engineer-challenge-ams`, private). Other agents never run `git push`, never change remotes, never push their `feat/*` branches. Never force-push.

## Architecture (light hexagonal: ports and adapters, with explicit interfaces)

```
src/retail/
  entrypoints/    cli.py pipeline.py stream.py api.py reconcile.py   start the process, wire the pieces. no business logic
  application/     use cases (ingest, enrichment, kpis, reconcile)    depend on domain + ports
  ports/           abstract base classes for external I/O (the interfaces infrastructure implements)
  domain/          pure rules and models                              stdlib only
  infrastructure/  snowflake/ kafka/ source_http/ dbt/                implement the ports
  config.py        the only module that reads environment variables
dbt/             silver + gold models (outside the layers)
web/             React dashboard (outside the layers)
```

Dependency rule: `entrypoints > application > ports > domain`. `infrastructure` implements `ports` and may use `domain`. `domain`, `ports` and `application` never import `infrastructure`, `snowflake`, `confluent_kafka`, `fastapi`, `httpx` or `uvicorn`, nor `retail.config`. Infrastructure never imports `application` or `entrypoints`, and its technologies (`snowflake`, `kafka`, `source_http`, `dbt`) never import each other.

**Enforced by `import-linter`** (`lint-imports`, configured in `pyproject.toml`, part of `make test`). A violation fails the build. Do not weaken a contract to make code pass; fix the code or ask the lead.

**Ports are abstract base classes** (`ABC` + `@abstractmethod`), and every implementation inherits its port explicitly, like a Java class names its interface: a missing method fails at construction, not at the first call. Test doubles inherit them too. `tests/test_ports.py` pins that every infrastructure class implements its whole port.

A port exists only if there is **external I/O and a test needs a fake**. Otherwise write a function. No DI container, no one-class-per-use-case ceremony, no mappers between layers unless the shape really changes.

### Domain rules that must not drift

The full table is `docs/referencia/plan.md` section 1. Core rules:

- Money and quantities are `Decimal`, never `float`. Round once per line: 2 decimals, `ROUND_HALF_UP`. Same rule in Python and SQL.
- All timestamps are timezone-aware. `BUSINESS_DATE` is the `ts` date in the **store's** timezone (pos-b already gives local time).
- Region, family and list price are the values **in force at the time of the sale** (SCD2). `net_amount_eur = net_local / rate`, rate as-of the business date (last published rate on or before it).
- A line is keyed by (`ticket_id`, `line_no`). Highest `version` wins, ties by `exported_at`. Duplicates are dropped. `qty = 0` lines are excluded. Returns are positive with `LINE_TYPE=RETURN`.
- A sale is never dropped because a dimension row arrived late: before the first version of a SKU or store use the first version, after a delete use the last known one (details in `docs/referencia/plan.md` section 1). Only an entity with no history at all is rejected.
- Bad input (truncated JSON, heartbeats, unknown shape) is **rejected with a reason and counted**, never fatal to the batch.
- Parse numbers by value (decimal comma or dot), not by store or date.

## TDD workflow

Applies to Python, SQL and dbt. `web/` has its own, lighter rule (section Frontend): the RED/GO gate does not apply to it.

1. **Red:** write the tests for the task from the contract (`contracts/`, `docs/referencia/plan.md`), run them, see them fail for the right reason. Commit `test(<scope>): ...`.
2. **Gate:** send `RED` to the lead and wait for `GO`. Do not implement before it.
3. **Green:** the smallest implementation that passes. Commit `feat|fix(<scope>): ...`. **A green commit must not edit the tests of its red commit.** If a test is wrong, send `QUESTION`, then fix it in its own `test(<scope>)` commit explaining why.
4. **Refactor:** commit `refactor(<scope>): ...` with tests still green.

Test levels: `tests/unit` (domain, pure), `tests/application` (with fakes), `tests/contract` (OpenAPI and JSON Schema), `tests/parity`, `tests/integration` (`@pytest.mark.snowflake` skipped without credentials; `@pytest.mark.kafka` starts its own throwaway Redpanda container, never the kit's source), plus `dbt test`. A test that needs Snowflake or Kafka is never part of the default `make test`.

Fixtures are small, real-shaped and versioned. Cover the dirty cases: heartbeat, truncated JSON, v2 correction, duplicate, decimal comma, `qty=0`, return, midnight timezone crossing, weekend FX, price change, family change, region change, catalog delete.

## Git and commits

- **One change, one commit.** Never mix a refactor, a feature and a test fix in one commit.
- **Conventional Commits, in English**, imperative mood, subject <= 72 chars, no trailing period.
  `<type>(<scope>): <subject>` (scope optional for `docs` and `chore`)
- Types: `feat`, `fix`, `test`, `refactor`, `docs`, `build`, `chore`, `perf`.
- Scopes: `domain`, `ports`, `ingest`, `stream`, `api`, `web`, `dbt`, `infra`, `arch`, `docs`, `deps`.
- Body explains **why** when it is not obvious. Breaking contract change: `feat(ports)!:` plus a `BREAKING CHANGE:` footer.
- Trailers on every commit, for tracing. Both go in the **same final paragraph**, otherwise git does not parse them:
  ```
  Task: D3
  Agent: domain
  ```
  Trace with `git log --grep='Task: D3'` or `git log --format='%h %s %(trailers:key=Agent,valueonly)'`.
- Never `--no-verify`, never amend or rewrite commits already merged to `main`, never force anything. The `commit-msg` hook in `.githooks/` rejects bad messages (`git config core.hooksPath .githooks`).
- Each agent works on its own worktree and branch `feat/<module>`. Before reporting `DONE`: `git rebase main`, `make test` green, `lint-imports` green. The lead merges with `--ff-only`.

## Multi-agent work (herdr-core)

Use `hc`, never your own subagent tool, `&`, `nohup` or tmux. Run `hc --skill` if unsure. The default agent CLI is `pi`: `hc run --bg --name <agent> --cwd <worktree> pi "<task>"`. Agents run interactively, never in one-shot print mode.

Ownership (touch only your paths; ask the lead for anything else):

| Agent | Owns |
|---|---|
| `lead` | `pyproject.toml`, `Makefile`, `Dockerfile`, `compose.app.yaml`, `.githooks/`, `config.py`, `ports/`, `domain/models.py`, `docs/`, `AGENTS.md` |
| `domain` | `domain/` (except `models.py`), `tests/unit/` |
| `dbt` | `dbt/`, `sql/` |
| `ingest` | `application/ingest/`, `application/reconcile.py`, `infrastructure/source_http/`, `infrastructure/snowflake/warehouse_writer.py`, `infrastructure/snowflake/sales_line_reader.py`, `infrastructure/dbt/`, `entrypoints/pipeline.py`, `entrypoints/reconcile.py` |
| `stream` | `application/enrichment/`, `infrastructure/kafka/`, `entrypoints/stream.py` |
| `api` | `application/kpis/`, `infrastructure/snowflake/kpi_reader.py`, `entrypoints/api.py` |
| `web` | `web/` |

Rules:
- Tests follow the layers: `tests/unit` (domain), `tests/application/<module>`, `tests/infrastructure/<technology>` (owned by whoever owns that code), `tests/contract`.
- `ports/` and `domain/models.py` are contracts. Propose changes with `CONTRACT-CHANGE`; only the lead edits them.
- Report to your parent with `hc send $PARENT "<message>"`. Format on one line:
  `[<TASK-ID>] <RED|DONE|BLOCKED|QUESTION|CONTRACT-CHANGE>: <summary>. Ref: <sha or path>`
  Long detail goes to `/tmp/de-coord/<agent>.md`; send the path.
- Ask a peer directly only about a port that is already published. Do not start other agents.
- Run slow commands (docker build, dbt, k6) with `hc run --bg --rm --no-notify ...` and `hc wait`. Do not sleep or poll.
- **Shared global resources:** the source clock (`PUT /admin/clock`) belongs to the lead alone. Until integration, use fakes and fixtures. Use your own `SNOWFLAKE_SCHEMA_PREFIX` and `KAFKA_GROUP_PREFIX` (name = your agent name).
- Never report success without running the checks. State what you did not verify.

## Code style

- Python 3.12, type hints everywhere, `ruff` (lint + format). Frozen dataclasses for domain values.
- Errors are explicit. No bare or broad `except`. Retry only idempotent calls, with backoff.
- Logging via stdlib `logging`, structured (key=value), no `print`. Never log secrets or PII.
- Comments only for the why. A known limit gets `# shortcut: <limit>, <when to upgrade>`.
- No new dependency for a few lines. Pin versions; commit lockfiles (`uv.lock`, `package-lock.json`).

## SQL and dbt

- Models: `stg_*` (silver), `dim_*`, `fct_*`, `agg_*` (gold). Objects named in the contract (`V_SALES_LINES` and its columns) are uppercase and never renamed or removed.
- Schema names come from `SNOWFLAKE_SCHEMA_PREFIX` through one macro. Empty prefix gives `BRONZE`, `SILVER`, `GOLD`.
- Every model has `unique` and `not_null` tests on its key. Business rules get a dbt unit test or a singular test.
- `deploy` and `run-day` are idempotent: running twice leaves the same state.
- Never require `ACCOUNTADMIN` or privileges beyond ownership of the database.

## Frontend (`web/`)

- Vite + TypeScript + React. Types are generated from `contracts/serving-api.yaml`; never hand-written or duplicated.
- Only talks to `/v1/*` through one API client and hooks. Components are presentational.
- Every view handles loading, error and empty (`has_data: false`). The API URL comes from config, never hardcoded.
- **Testing the web is not strict TDD.** Appearance has no meaningful failing test first, and a test of a class name or a CSS value only freezes the implementation. So there is no RED/GO gate in `web/`: write tests next to the code, in the same commit or just after, and commit as you go.
  - **Test the behaviour:** the API client and its error handling, hooks, formatting and series logic, state transitions (loading, error, empty, retry), and what a user can do (toggles, filters, theme persistence, keyboard flow). Write those first when it helps, never as a gate.
  - **Verify the look with evidence, not unit tests:** screenshots (light and dark, 1440, 768 and 375 px, and the loading, error and empty states), an `axe-core` pass with zero violations, the contrast helper for every token pair, and a keyboard-only walkthrough. Keep the screenshots out of the repo.
  - **Do not test:** CSS values, class names, markup that carries no behaviour, animation timing. Behaviour around motion is tested (reduced motion gives the final state, nothing animates on an identical refresh).
  - A fix to a behaviour still gets a test that would have caught it. A CSS-only fix needs none.
  - Everything else in this file applies: one change per commit, Conventional Commits with trailers, lint, typecheck, build and the existing tests green before DONE.
- `web/Dockerfile` is multi-stage: build with Node, serve with nginx on port 80 (compose maps it to :8080) and proxy `/api/` to `api:5000`. `web/` has no other tooling requirement on the host.

## API

- No Snowflake query per request: serve from the in-memory read model, reloaded when `loaded_at` changes.
- Expose `GET /health` (not in the OpenAPI). The compose healthcheck calls it, so `make api` returns control only when the API is ready.
- Money as JSON numbers with 2 decimals. Errors as `application/problem+json`: 400 for invalid params (not FastAPI's default 422), 404 for unknown store.

## Commands

```sh
make test            # unit + application + contract + lint-imports, in a container
make dev-test        # same, with uv on the host (also ruff)
make hooks           # enable the commit-msg hook (once per clone; worktrees share it)
make source          # source system + Kafka from the kit
make deploy | stream | backfill FROM= TO= | run-day DATE= | api | web | stop
make selfcheck | load-test
```

## Definition of done (per task)

- Tests written first, red commit approved, then green; no test edited in a green commit. (`web/`: behaviour tested, appearance verified by evidence; see Frontend.)
- `make test` and `lint-imports` pass; `ruff` clean.
- Conventional commits with `Task:` and `Agent:` trailers; rebased on `main`.
- No hardcoded dates, stores or SKUs; no secrets; no PII.
- Report states what was not verified.
