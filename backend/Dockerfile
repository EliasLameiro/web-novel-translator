FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

WORKDIR /srv

COPY pyproject.toml ./
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/* \
    && mkdir app && touch app/__init__.py \
    && pip install --no-cache-dir ".[dev]" \
    && playwright install --with-deps chromium \
    && rm -rf app

COPY . .

EXPOSE 8000

# Un único proceso: la cola y los workers comparten estado en memoria.
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1"]
