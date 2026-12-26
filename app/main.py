"""Точка входа ASGI-приложения (FastAPI) — сборка приложения (§4).

Здесь и только здесь выбираются сменные реализации `jobs` и `storage` по настройкам
(`JOBS_BACKEND`, `STORAGE_BACKEND`) — поэтому конкретные адаптеры (`pg_table`,
`local_disk`) импортируются из `main.py`, а не из доменных модулей (import-linter
`adapters-behind-doors`). Приложение подключает роутеры модулей; импорт `*.models`
регистрирует все таблицы в единой `Base.metadata` (нужно для межсхемных FK и тестов).

Запуск из корня репозитория (НЕ изнутри app/, §11):
    uvicorn app.main:app --reload
"""

from __future__ import annotations

import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

# Windows: psycopg async-подключения требуют SelectorEventLoop, а не дефолтный
# (с 3.8) ProactorEventLoop — иначе async connect к БД виснет (см. память
# «Test async-connect hang»). Ставим политику на уровне модуля точки входа: к
# моменту, когда uvicorn создаёт event loop, импорт `app.main` уже выполнен, так
# что loop будет нужного типа. В `postgres_bundle` это делать поздно — он
# вызывается уже внутри lifespan, когда loop создан.
if sys.platform.startswith("win"):
    import asyncio

    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI

# Регистрируем все таблицы в Base.metadata (межсхемные FK резолвятся при старте).
import app.accounts.models  # noqa: F401
import app.project.models  # noqa: F401
import app.planning.models  # noqa: F401
import app.field_data.models  # noqa: F401
import app.reports.models  # noqa: F401
import app.sync.models  # noqa: F401
import app.platform.models  # noqa: F401

from app.platform.jobs.api import JobQueue
from app.platform.storage.api import FileStorage


def _build_job_queue() -> JobQueue:
    """Выбор реализации очереди задач по настройке `JOBS_BACKEND` (§5.4)."""
    backend = os.environ.get("JOBS_BACKEND", "pg_table")
    if backend == "pg_table":
        from app.platform.jobs.pg_table import PgTableJobQueue

        return PgTableJobQueue()
    raise ValueError(f"Неизвестный JOBS_BACKEND: {backend}")


def _use_bundled_db() -> bool:
    """Поднимать ли встроенный PostgreSQL из бандла (десктоп-компоновка).

    Включается `USE_BUNDLED_DB=1`. По умолчанию выключено — в тестах и docker
    БД внешняя, адрес приходит через `DATABASE_URL`.
    """
    return os.environ.get("USE_BUNDLED_DB", "").lower() in {"1", "true", "yes", "on"}


def _run_migrations() -> None:
    """Прогнать Alembic до head на БД из `DATABASE_URL`, программно (in-process).

    Раньше гоняли подпроцессом `python -m alembic`, но в собранном приложении (PyInstaller)
    `sys.executable` — это сам бинарь приложения, а не Python, и `-m alembic` недоступен.
    Поэтому вызываем Alembic через его Python-API. Конфиг и скрипты миграций берём из
    каталога ресурсов (`resource_root()`), а НЕ относительно cwd — в упакованном приложении
    рабочая папка произвольная. `DATABASE_URL` env.py читает из окружения (его выставил
    `bootstrap()`). Выполняется синхронно до первого запроса, своим sync-движком (env.py).
    """
    from alembic import command
    from alembic.config import Config

    from app.shared.resources import resource_root

    root = resource_root()
    cfg = Config(str(root / "alembic.ini"))                    # config_file_name → логирование
    cfg.set_main_option("script_location", str(root / "migrations"))  # абсолютный путь, не от cwd
    command.upgrade(cfg, "head")


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Жизненный цикл приложения: поднять/погасить bundled-БД, если включена.

    `bootstrap()` выбирает бандл по текущей ОС, поднимает сервер, создаёт рабочую
    БД и выставляет `DATABASE_URL` (его потом читает `app.db`). Сразу за ним гоним
    миграции до head — чтобы свежесозданная (или обновлённая после апдейта приложения)
    БД была готова. Всё это ДО первого запроса, пока движок БД ещё не создан.
    См. память «Desktop packaging architecture».
    """
    bundle_cfg = None
    if _use_bundled_db():
        from app.shared import postgres_bundle

        bundle_cfg = postgres_bundle.bootstrap()
        _run_migrations()
    try:
        yield
    finally:
        # Сервер поднимали мы — гасим его при остановке приложения.
        if bundle_cfg is not None:
            from app.shared import postgres_bundle

            postgres_bundle.stop(bundle_cfg)


def _build_storage() -> FileStorage:
    """Выбор реализации хранилища файлов по настройке `STORAGE_BACKEND` (§5.4)."""
    backend = os.environ.get("STORAGE_BACKEND", "local_disk")
    if backend == "local_disk":
        from app.platform.storage.local_disk import LocalDiskStorage

        return LocalDiskStorage(root=os.environ.get("STORAGE_ROOT", "./var/storage"))
    raise ValueError(f"Неизвестный STORAGE_BACKEND: {backend}")


def create_app() -> FastAPI:
    app = FastAPI(title="Десктоп-сервер (аналог «Сурок-Гео»)", lifespan=_lifespan)

    # Сменные реализации — только здесь; модули берут их из app.state.
    app.state.jobs = _build_job_queue()
    app.state.storage = _build_storage()

    # Завершённые вложения должны переживать перезапуск десктопа.
    from app.sync.blobs import StoredBlobs

    app.state.blobs = StoredBlobs(app.state.storage)

    # DIP: реализацию planning для оркестрации «задания проекта» (project/structure.py)
    # связываем здесь — project зависит только от порта PlanningSink, planning его реализует.
    from app.planning.adapter import PlanningAdapter

    app.state.planning_sink = PlanningAdapter()

    # Так же project узнаёт, какие проекты хранились на устройствах (project/resolution.py),
    # а accounts — сведения об обмене для списка телефонов.
    from app.sync.adapter import DeviceProjectsAdapter

    app.state.device_projects = DeviceProjectsAdapter()

    from app.webui import mount_static as mount_webui_static
    from app.webui import router as webui_router
    from app.accounts.router import router as accounts_router
    from app.project.router import router as project_router
    from app.project.router import employees_router
    from app.planning.router import router as planning_router
    from app.field_data.router import router as field_data_router
    from app.reports.router import router as reports_router
    from app.sync.v1.router import router as sync_v1_router
    from app.sync.meta_router import router as sync_meta_router

    app.include_router(webui_router)
    mount_webui_static(app)  # /ui/static — CSS/JS витрины (package-data app/webui/static)
    app.include_router(accounts_router)
    app.include_router(project_router)
    app.include_router(employees_router)
    app.include_router(planning_router)
    app.include_router(field_data_router)
    app.include_router(reports_router)
    app.include_router(sync_v1_router)
    app.include_router(sync_meta_router)

    # Раздача собранного нового фронта (frontend/dist): ассеты + SPA-fallback.
    # ПОСЛЕДНИМ — чтобы catch-all не перехватил API (этап 6). Старую /ui не трогаем.
    from app.webui.spa import mount_spa

    mount_spa(app)

    return app


app = create_app()
