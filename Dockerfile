# Stage 1: build the UI
FROM node:24-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend ./
RUN npm run build

# Stage 2: the app. It keeps the repo's folder layout, which config.py relies on.
FROM ghcr.io/astral-sh/uv:python3.12-trixie-slim
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --no-cache
COPY backend/app ./app
COPY --from=ui /ui/dist /app/frontend/dist

# Uploaded files are untrusted, so the app does not run as root.
RUN useradd --create-home app && install -d -o app /app/data
USER app

EXPOSE 8000
CMD [".venv/bin/uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
