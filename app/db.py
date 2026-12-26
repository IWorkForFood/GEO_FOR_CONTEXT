"""Общая инфраструктура БД (AGENT_MODELS §4, §6).

Одна декларативная `Base` на всё приложение; схема модуля задаётся в самой модели
через `__table_args__ = {"schema": "<module>"}`. Отдельной `Base` на модуль и
перевода ORM↔домен больше нет (§2): ORM-модели и есть модель данных.

Здесь же — `SyncedMixin` (поля, которые заполняет триггер `sync.touch`), `pg_enum`
(Python StrEnum → существующий PG ENUM), `ChangeSource` (тип `sync.change_source`
объявляется один раз, §6.5) и async-сессия.

Стиль SQLAlchemy — async (§1): `AsyncAttrs`, `async_sessionmaker`, `create_async_engine`.
Миграции (Alembic) выполняются синхронным драйвером, модели общие.
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator
from datetime import datetime
from enum import StrEnum

from fastapi import Request
from fastapi.routing import APIRoute
from sqlalchemy import FetchedValue, MetaData, func
from sqlalchemy.dialects.postgresql import ENUM
from starlette.responses import Response
from sqlalchemy.ext.asyncio import (
    AsyncAttrs,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Имена ограничений — как у PostgreSQL по умолчанию (`<table>_<col>_fkey` и т. д.).
# Это воспроизводит имена межмодульных внешних ключей из раздела «Внешние ключи
# между модулями» schema_v4.sql (напр. contour_project_id_fkey), чтобы `alembic check`
# не видел расхождений. Многоколоночные UNIQUE при необходимости именуются явно.
NAMING_CONVENTION = {
    "ix": "%(table_name)s_%(column_0_name)s_idx",
    "uq": "%(table_name)s_%(column_0_name)s_key",
    "ck": "%(table_name)s_%(column_0_name)s_check",
    "fk": "%(table_name)s_%(column_0_name)s_fkey",
    "pk": "%(table_name)s_pkey",
}


class Base(AsyncAttrs, DeclarativeBase):
    """Единая база всех ORM-моделей. Схема задаётся в `__table_args__` модели."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class ChangeSource(StrEnum):
    """Кто внёс изменение (тип `sync.change_source`). Объявляется здесь один раз (§6.5)."""

    PHONE = "phone"
    DESKTOP = "desktop"


class SyncedMixin:
    """Поля, которые заполняет БД (триггер `sync.touch`); ORM их только читает (§6.3).

    Применяется ко всем таблицам с триггером `sync_touch` (список — в конце
    schema_v4.sql): project, employee, project_employee, employee_alias, dictionary,
    dictionary_value, form_definition, contour, grid, profile, planned_point,
    assignment, track, sampling_record, georoute, observation_point, media.
    Запрещено выставлять `server_seq` и `updated_at` из Python (§11).
    """

    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), server_onupdate=FetchedValue()
    )
    server_seq: Mapped[int] = mapped_column(
        server_default=FetchedValue(), server_onupdate=FetchedValue()
    )


def pg_enum(enum_cls: type[StrEnum], name: str, schema: str) -> ENUM:
    """Python StrEnum → существующий PG ENUM без создания типа ORM (§6.5).

    Значения — ровно как в SQL (`values_callable`). Тип создаёт миграция, не ORM
    (`create_type=False`). Общий хелпер для всех модулей.
    """
    return ENUM(
        enum_cls,
        name=name,
        schema=schema,
        create_type=False,
        values_callable=lambda e: [m.value for m in e],
    )


# --- Async-инфраструктура -------------------------------------------------
# Движок создаётся лениво, чтобы импорт моделей не требовал доступной БД
# (нужно для `lint-imports` и автогенерации alembic без подключения).

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def _database_url() -> str:
    # psycopg3 поддерживает async: драйвер postgresql+psycopg.
    # Хост по умолчанию — 127.0.0.1, а НЕ localhost: async-psycopg на `localhost`
    # уходит в IPv6 `::1` (где Postgres обычно не слушает) и зависает на connect —
    # UI тогда вечно висит на «загрузка…». 127.0.0.1 форсит IPv4.
    return os.environ.get(
        "DATABASE_URL", "postgresql+psycopg://postgres@127.0.0.1:5432/geofield"
    )


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        _engine = create_async_engine(_database_url(), future=True)
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    global _sessionmaker
    if _sessionmaker is None:
        _sessionmaker = async_sessionmaker(get_engine(), expire_on_commit=False)
    return _sessionmaker


def session_scope() -> AsyncSession:
    """Открыть новую async-сессию (использовать как `async with session_scope()`)."""
    return get_sessionmaker()()


async def get_session(request: Request = None) -> AsyncIterator[AsyncSession]:  # type: ignore[assignment]
    """FastAPI-зависимость: одна сессия на запрос; коммит при успехе, откат при ошибке.

    Доменная логика только пишет/флашит в рамках сессии, фиксация — здесь. Тесты
    подменяют зависимость через `app.dependency_overrides`, отдавая сессию, привязанную
    к заранее засеянной транзакции (которую потом откатывают) — так обработчик видит
    подготовленное состояние, а БД остаётся чистой.

    Сессию кладём на `request.state`, чтобы `CommitBeforeSendRoute` зафиксировал её ДО
    отправки ответа (teardown этой зависимости FastAPI выполняет уже ПОСЛЕ отправки, и
    клиент, сразу читающий данные после мутации, их не увидел бы). Здесь тоже коммитим —
    безопасная подстраховка для путей без кастомного роута (повторный коммит — no-op).
    """
    session = session_scope()
    if request is not None:
        request.state.db_session = session
    try:
        yield session
        await session.commit()
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


class CommitBeforeSendRoute(APIRoute):
    """Роут, фиксирующий сессию запроса ДО отправки ответа (не в teardown зависимости).

    FastAPI выполняет завершение `yield`-зависимостей (коммит в `get_session`) уже ПОСЛЕ
    отправки ответа. Из-за этого клиент, который сразу после мутации перезапрашивает
    данные (напр. переход на экран только что созданного проекта), успевает прочитать БД
    до видимости коммита → «не найдено». Здесь коммитим раньше — до `return response`.

    Коммитим только для мутаций (POST/PUT/PATCH/DELETE) с успешным ответом (2xx) и только
    сессию, положенную реальным `get_session`. В тестах зависимость переопределяют (своя
    сессия в засеянной транзакции), `request.state.db_session` не ставится → коммит
    пропускается, изоляция тестов сохраняется.
    """

    def get_route_handler(self):
        original = super().get_route_handler()

        async def handler(request: Request) -> Response:
            response = await original(request)
            session = getattr(request.state, "db_session", None)
            if (
                session is not None
                and request.method in ("POST", "PUT", "PATCH", "DELETE")
                and 200 <= response.status_code < 300
            ):
                await session.commit()
            return response

        return handler
