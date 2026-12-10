# Образ для серверного запуску (за замовчуванням — webhook-режим).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    RUN_MODE=webhook \
    PORT=8080

# Шрифт з кирилицею для підписів на планах
RUN apt-get update \
    && apt-get install -y --no-install-recommends fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY bot ./bot
COPY data ./data
COPY assets ./assets

RUN useradd --create-home --uid 1000 appuser \
    && mkdir -p /app/cache /app/logs \
    && chown -R appuser /app/cache /app/logs
USER appuser

EXPOSE 8080
CMD ["python", "-m", "bot"]
