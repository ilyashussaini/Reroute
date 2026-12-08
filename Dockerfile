FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.5 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev
COPY reroute ./reroute
COPY fixtures ./fixtures
EXPOSE 8000
CMD ["/app/.venv/bin/python", "-m", "uvicorn", "reroute.api:app", "--host", "0.0.0.0"]
