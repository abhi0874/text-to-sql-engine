FROM python:3.12.16-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never
COPY deploy/online/pyproject.toml deploy/online/uv.lock ./
RUN uv sync --locked --no-dev --no-cache
FROM python:3.12.16-slim-bookworm
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 ONLINE_LIVE_ENABLED=false
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app app
COPY --from=build /app/.venv /app/.venv
COPY src /app/src
COPY policies /app/policies
COPY deploy/online/start.py /app/start.py
USER 10001:10001
CMD ["python", "start.py"]
