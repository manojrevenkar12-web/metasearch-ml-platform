# syntax=docker/dockerfile:1
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.8 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable --extra kafka

FROM python:3.12-slim
RUN useradd --create-home --uid 10001 platform
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY configs ./configs
COPY contracts ./contracts
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER platform
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=60s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz')"
ENTRYPOINT ["msp", "serve", "--root", "/app", "--port", "8080"]
