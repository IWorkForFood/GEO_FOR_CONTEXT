"""Общие фикстуры БД для поведенческих тестов sync (push / pull / package).

Тестовая БД — один контейнер Postgres на сессию (`pg_url`), миграции Alembic прогоняются
один раз (`engine`). На каждый тест — своя транзакция с откатом: синхронная (`db`) и
async (`async_session`). Async-обработчик делит транзакцию с seed через
`app.dependency_overrides[get_session]` + `httpx.ASGITransport` (один event loop).
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import Session
from testcontainers.postgres import PostgresContainer


# ==== Тестовую БД поднимаем в контейнере; адрес подменяем на async-драйвер psycopg.
# Для быстрой локальной итерации можно переиспользовать уже поднятую БД с прогнанными
# миграциями — через TEST_DATABASE_URL (тогда контейнер и повторная миграция пропускаются).

@pytest.fixture(scope="session")
def pg_url():
    external = os.environ.get("TEST_DATABASE_URL")
    if external:
        yield external
        return
    with PostgresContainer("postgis/postgis:16-3.4") as pg:
        url = pg.get_connection_url()
        yield url.replace("postgresql+psycopg2://", "postgresql+psycopg://")


# ==== Миграции прогоняем один раз в отдельном процессе под тестовую БД ====

@pytest.fixture(scope="session")
def engine(pg_url):
    if not os.environ.get("TEST_DATABASE_URL"):      # внешняя БД уже мигрирована
        env = {**os.environ, "DATABASE_URL": pg_url}
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env=env, check=True,
        )
    engine = create_engine(pg_url)
    yield engine
    engine.dispose()


# ==== Синхронная транзакция на тест (откат после) ====

@pytest.fixture
def db(engine):
    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn)
    yield session
    session.close()
    trans.rollback()
    conn.close()


# ==== async-сессия на тест для поведенческих тестов ====
# Приложение на async-движке, поэтому нужна async-транзакция. `engine` (session-scoped,
# sync) гарантирует, что миграции уже прогнаны. Всё остальное — function-scoped на одном
# event loop (без расхождения циклов), откат после теста.

@pytest.fixture
async def async_session(pg_url, engine):
    eng = create_async_engine(pg_url)
    conn = await eng.connect()
    trans = await conn.begin()
    session = AsyncSession(bind=conn, expire_on_commit=False)
    try:
        yield session
    finally:
        await session.close()
        await trans.rollback()
        await conn.close()
        await eng.dispose()
