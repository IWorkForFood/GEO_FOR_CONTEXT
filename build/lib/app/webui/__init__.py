"""Демо-фронтенд (витрина API) — отдаётся самим бэком на `GET /ui*`.

Назначение: наглядно прогнать логин → создать проект → посмотреть сущности →
отредактировать, без внешнего фронта и без CORS (страница и API — одна origin).
Это НЕ продакшен-UI, а витрина API для Electron-окна.

Раскладка (вместо прежнего «всё в одном .py»): HTML — в `pages/`, статика (CSS/JS) —
в `static/`. Файлы едут как package-data (`pyproject` → `[tool.setuptools.package-data]`),
путь резолвится через `importlib.resources.files`, поэтому работает и под `pip install .`
(site-packages), и под заморозкой. Статика монтируется на `/ui/static`
(`mount_static`, вызывается в `app.main.create_app`). Все вызовы — относительные
(та же origin), токен хранится в памяти страницы.

Внешние библиотеки (maplibre/turf/jszip) вендорятся локально в `static/vendor/` —
UI не ходит в интернет за кодом (работает офлайн). Исключение — растровые тайлы карты
(`tile.openstreetmap.org`): для полного офлайна нужны локальные тайлы (MBTiles/PMTiles).
"""

from __future__ import annotations

from importlib.resources import files

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from app.sync import sample_package

# Путь к ассетам пакета: под обычным install — реальная папка в site-packages,
# под PyInstaller — распакованный каталог; importlib.resources прячет разницу.
_PKG = files(__package__)
_PAGES = _PKG / "pages"
_STATIC = _PKG / "static"

router = APIRouter(tags=["webui"])


def mount_static(app: FastAPI) -> None:
    """Смонтировать статику витрины на `/ui/static` (вызывать из `create_app`)."""
    app.mount("/ui/static", StaticFiles(directory=_STATIC), name="ui-static")


@router.get("/ui/sample-project.json", include_in_schema=False)
async def sample_project() -> JSONResponse:
    """Демо-структура проекта (фикс. id) для `POST /projects` — под пример ZIP."""
    return JSONResponse(sample_package.sample_project_structure())


@router.get("/ui/sample-package.zip", include_in_schema=False)
async def sample_zip() -> Response:
    """Пример ZIP-пакета с полевой карточкой (для `POST /api/v1/sync/package.zip`)."""
    return Response(
        sample_package.sample_package_zip_bytes(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="sample_package.zip"'},
    )


@router.get("/ui", include_in_schema=False)
async def demo_home() -> FileResponse:
    """Главная: список проектов, выбор типа, создать новый, открыть существующий."""
    return FileResponse(_PAGES / "home.html")


@router.get("/ui/wizard", include_in_schema=False)
async def demo_wizard() -> FileResponse:
    """Мастер создания проекта (9 шагов по макету Figma GEO v2): собирает структуру и шлёт POST /projects."""
    return FileResponse(_PAGES / "wizard.html")


@router.get("/ui/project", include_in_schema=False)
async def demo_project() -> FileResponse:
    """Экран просмотра проекта: шапка, карта (контур+точки), ZIP-изменения, точки, карточки."""
    return FileResponse(_PAGES / "project.html")
