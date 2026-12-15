FROM node:24-slim AS dashboard
WORKDIR /build
COPY web/package*.json ./
RUN npm ci
COPY web/ .
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.5 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY reroute ./reroute
COPY fixtures ./fixtures
COPY LICENSE ./
COPY --from=dashboard /build/dist ./web/dist
EXPOSE 8000
USER 10001:10001
CMD ["sh", "-c", "exec /app/.venv/bin/python -m uvicorn reroute.api:app --host 0.0.0.0 --port \"${PORT:-8000}\" --workers 1 --no-proxy-headers"]
