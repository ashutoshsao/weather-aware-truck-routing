FROM node:24-bookworm-slim AS frontend
WORKDIR /build
RUN npm install --global pnpm@12.14.0
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

FROM python:3.12-slim-bookworm AS python-dependencies
COPY --from=ghcr.io/astral-sh/uv:0.11.27 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PATH="/app/.venv/bin:${PATH}" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8000
COPY --from=python-dependencies /app/.venv /app/.venv
COPY backend/ backend/
COPY manage.py ./
COPY --from=frontend /build/dist frontend/dist
RUN python manage.py collectstatic --noinput \
    && groupadd --system planner \
    && useradd --system --gid planner planner
USER planner
EXPOSE 8000
CMD ["sh", "-c", "exec gunicorn backend.wsgi:application --bind 0.0.0.0:${PORT} --workers 1 --threads 8 --timeout 90 --access-logfile - --access-logformat '%(h)s %(m)s %(U)s %(s)s %(D)s'"]
