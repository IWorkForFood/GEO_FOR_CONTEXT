"""Раздача собранного SPA нового фронта (`frontend/dist`) — этап 6.

FastAPI отдаёт сборку нового фронта: ассеты на `/assets`, а для путей вне API и
файлов сборки — `index.html` (чтобы работали обновление страницы и клиентский
роутинг). Fallback-маршрут подключается ПОСЛЕДНИМ (после всех роутеров), иначе он
перехватил бы API. Неизвестные пути чисто-серверных API-неймспейсов отдают 404, а
не `index.html`.

Старую витрину (`/ui`) НЕ трогаем — она продолжает работать рядом. Если сборки нет
(dev через Vite-сервер), ничего не монтируем. Путь к сборке — `SPA_DIST_DIR` или по
умолчанию `<repo>/frontend/dist`.
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

# Чисто-серверные неймспейсы: их НЕизвестные пути → 404 (а не index.html). Сюда НЕ
# входят `/projects` и `/employees` — они пересекаются с клиентскими маршрутами SPA
# (`/projects/:id` и т.п., см. конфликт путей в docs/INVENTORY.md). Зарегистрированные
# API-роуты всё равно матчатся раньше fallback, так что сюда попадают только непойманные.
_API_404_PREFIXES = (
    "/auth",
    "/planning",
    "/field-data",
    "/reports",
    "/api",
    "/openapi.json",
    "/docs",
    "/redoc",
    "/ui",
)

_NO_STORE = {"Cache-Control": "no-store, must-revalidate"}


def _dist_dir() -> Path | None:
    """Каталог собранного фронта или None, если сборки нет (тогда SPA не раздаём)."""
    override = os.environ.get("SPA_DIST_DIR")
    dist = Path(override) if override else Path(__file__).resolve().parents[2] / "frontend" / "dist"
    return dist if (dist / "index.html").is_file() else None


def mount_spa(app: FastAPI) -> None:
    """Смонтировать раздачу SPA. Вызывать ПОСЛЕДНИМ в create_app (fallback — после API)."""
    dist = _dist_dir()
    if dist is None:
        return
    index = dist / "index.html"
    app.mount("/assets", StaticFiles(directory=dist / "assets"), name="spa-assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> FileResponse:
        """index.html для клиентских маршрутов; 404 для неизвестных API-путей; файлы сборки — как есть."""
        path = "/" + full_path
        if any(path == p or path.startswith(p + "/") for p in _API_404_PREFIXES):
            raise HTTPException(status_code=404)
        if full_path:  # реальный файл из сборки (favicon и т.п.) — отдать его
            candidate = (dist / full_path).resolve()
            if candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(candidate)
        return FileResponse(index, headers=_NO_STORE)
