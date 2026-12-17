# One Python image for every backend role (jobs, stream, api). The command picks the role.
FROM python:3.12-slim-bookworm AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 RETAIL_IN_DOCKER=1 \
    PATH="/app/.venv/bin:$PATH"
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./

FROM base AS runtime
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
COPY dbt ./dbt
COPY sql ./sql
RUN uv sync --frozen --no-dev
ENTRYPOINT ["python", "-m", "retail"]

# Adds dev tools, tests and the contracts the tests read. Used by `make test`.
FROM base AS dev
RUN uv sync --frozen --no-install-project
COPY src ./src
COPY dbt ./dbt
COPY sql ./sql
COPY contracts ./contracts
COPY .githooks ./.githooks
COPY scripts ./scripts
COPY tests ./tests
RUN uv sync --frozen
CMD ["sh", "-c", "pytest -q && lint-imports"]
