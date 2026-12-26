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


# Витрина отдаётся Electron-окну (встроенный Chromium). Без Cache-Control он по эвристике
# кеширует страницы/статику и показывает УСТАРЕВШУЮ версию после правок (частый «вижу старую
# страницу без новой кнопки»). Для демо-UI свежесть важнее кеша — шлём no-store везде.
_NO_CACHE = {"Cache-Control": "no-store, must-revalidate"}


class _NoCacheStatic(StaticFiles):
    """StaticFiles, помечающий ответы `no-store` — чтобы Chromium не держал старый CSS/JS."""

    def is_not_modified(self, *args, **kwargs) -> bool:  # noqa: ANN002, ANN003
        return False  # всегда отдаём тело, не 304 — окно получает свежий файл

    async def get_response(self, path: str, scope):  # type: ignore[override]
        response = await super().get_response(path, scope)
        response.headers.update(_NO_CACHE)
        return response


def _page(name: str) -> FileResponse:
    """FileResponse HTML-страницы витрины с `no-store` (всегда свежая версия в окне)."""
    return FileResponse(_PAGES / name, headers=_NO_CACHE)


def mount_static(app: FastAPI) -> None:
    """Смонтировать статику витрины на `/ui/static` (вызывать из `create_app`)."""
    app.mount("/ui/static", _NoCacheStatic(directory=_STATIC), name="ui-static")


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
    return _page("home.html")


@router.get("/ui/employees", include_in_schema=False)
async def demo_employees() -> FileResponse:
    """Реестр исполнителей: общий серверный список + создание новых (POST /employees)."""
    return _page("employees.html")


@router.get("/ui/users", include_in_schema=False)
async def demo_users() -> FileResponse:
    """Веб-пользователи: список учёток + заведение новых с ролью (POST /auth/users)."""
    return _page("users.html")


@router.get("/ui/card", include_in_schema=False)
async def demo_card() -> FileResponse:
    """Карточка и справочники (макет Figma 04): поля формы точки + справочники (D)."""
    return _page("card.html")


@router.get("/ui/intake", include_in_schema=False)
async def demo_intake() -> FileResponse:
    """Приём данных (макет Figma 06): пакеты с телефонов + разбор конфликтов (F)."""
    return _page("intake.html")


@router.get("/ui/exports", include_in_schema=False)
async def demo_exports() -> FileResponse:
    """Выгрузки (I) — пока заглушка с общим шеллом."""
    return _page("exports.html")


@router.get("/ui/journal", include_in_schema=False)
async def demo_journal() -> FileResponse:
    """Журнал и обслуживание (J) — пока заглушка с общим шеллом."""
    return _page("journal.html")


@router.get("/ui/wizard", include_in_schema=False)
async def demo_wizard() -> FileResponse:
    """Мастер создания проекта (9 шагов по макету Figma GEO v2): собирает структуру и шлёт POST /projects."""
    return _page("wizard.html")


@router.get("/ui/project", include_in_schema=False)
async def demo_project() -> FileResponse:
    """Экран просмотра проекта: шапка, карта (контур+точки), ZIP-изменения, точки, карточки."""
    return _page("project.html")
