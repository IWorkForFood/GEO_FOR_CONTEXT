# Образ для запуска десктоп-сервера (FastAPI + Alembic).
# Контекст сборки — КОРЕНЬ репозитория (см. docker-compose.yml: context: ../..),
# поэтому пути COPY указываются от корня.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /srv

# Только файлы, нужные для запуска проекта (§10: пакет импортируется как app.*).
COPY pyproject.toml README.md ./
COPY alembic.ini ./
COPY schema_v4.sql ./
COPY app ./app
COPY migrations ./migrations

# Зависимости из pyproject (sqlalchemy[asyncio] тянет greenlet, psycopg[binary] — драйвер PG).
RUN pip install -e .

EXPOSE 8000

# По умолчанию — только сервер. Миграции запускаются из docker-compose перед стартом.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
