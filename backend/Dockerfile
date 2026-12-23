FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PATH="/app/.venv/bin:$PATH"

# Dependencies first, so code changes do not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app

RUN useradd --create-home appuser && mkdir /data && chown appuser /data
USER appuser

ENV DATA_DIR=/data
EXPOSE 8000

# One worker: the article pool runs as a thread inside the server process.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
