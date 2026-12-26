"""Базовый путь к data-ресурсам приложения (десктоп-компоновка).

Миграции и первая ревизия опираются на файлы, лежащие рядом с кодом: `alembic.ini`,
папка `migrations/`, `schema_v4.sql`. В dev это корень репозитория, и до сих пор путь
считался относительно `__file__` (…/app/… → корень). Но в собранном приложении
(PyInstaller) такого дерева нет: код распакован в отдельный каталог ресурсов, а
`sys.executable` — это сам бинарь приложения. Поэтому базовый путь выносим в одну
точку, чтобы остальной код (`app.main._run_migrations`, миграция 0001) не привязывался
к структуре репозитория.

Приоритет: `APP_RESOURCE_ROOT` (явно задаёт сборка) → PyInstaller `sys._MEIPASS`
(заморозка) → корень репозитория (dev, путь от этого файла).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def resource_root() -> Path:
    """Каталог, в котором лежат `alembic.ini`, `migrations/`, `schema_v4.sql`."""
    override = os.environ.get("APP_RESOURCE_ROOT")
    if override:
        return Path(override).resolve()
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS).resolve()  # распакованные ресурсы PyInstaller
    # dev: app/shared/resources.py → app/shared → app → корень репозитория
    return Path(__file__).resolve().parents[2]
