"""Точка входа бэка в десктоп-компоновке: uvicorn + корректный останов по stdin.

Electron спавнит этот процесс и при закрытии приложения **закрывает его stdin**. Мы
читаем stdin до EOF и тогда просим uvicorn завершиться штатно (`should_exit`), чтобы
отработал `lifespan`-shutdown в `app.main` → `postgres_bundle.stop()` погасил bundled
PostgreSQL. Так teardown не зависит от ОС-сигналов (на Windows `SIGTERM` = жёсткое
убийство, при котором `finally` в lifespan не выполнится и Postgres осиротеет).

Запуск:
- dev:        `python -m app.desktop_launcher`
- заморозка:  этот модуль — точка входа PyInstaller-бинаря `desktop-server`.

Порт/хост — из `APP_HOST`/`APP_PORT` (по умолчанию 127.0.0.1:8000). `USE_BUNDLED_DB`
выставляется в `1`, если не задано иначе, чтобы бэк сам поднял БД и прогнал миграции.
"""

from __future__ import annotations

import logging
import os
import sys
import threading

import uvicorn


def _watch_stdin(server: uvicorn.Server) -> None:
    """Дождаться EOF на stdin (Electron закрыл пайп) и попросить сервер завершиться.

    Чтение построчное; закрытие родителем даёт EOF — цикл завершается, ставим
    `should_exit`. uvicorn увидит флаг в своём цикле и отработает штатный shutdown
    (включая lifespan → останов Postgres). Поток демон — сам по себе выход не держит.
    """
    for _ in sys.stdin:
        pass
    server.should_exit = True


def main() -> None:
    os.environ.setdefault("USE_BUNDLED_DB", "1")  # десктоп: бэк сам поднимает БД + миграции
    # Логи — в stderr (Electron заворачивает его в файл, см. electron/main.js). Настраиваем
    # КОРНЕВОЙ логгер, а uvicorn оставляем с `log_config=None`: его `uvicorn`/`uvicorn.access`/
    # `uvicorn.error` логгеры тогда не получают своих хендлеров и propagate'ят записи в root —
    # так в одном потоке и access-лог запросов, и наши app-логи. Уровень — из `APP_LOG_LEVEL`.
    logging.basicConfig(
        level=os.environ.get("APP_LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
    config = uvicorn.Config(
        "app.main:app",
        host=os.environ.get("APP_HOST", "127.0.0.1"),
        port=int(os.environ.get("APP_PORT", "8000")),
        log_config=None,  # не трогаем root: наш basicConfig выше ловит и app-, и uvicorn-логи
    )
    server = uvicorn.Server(config)
    threading.Thread(target=_watch_stdin, args=(server,), daemon=True).start()
    server.run()  # блокирует до should_exit; затем отрабатывает lifespan-shutdown


if __name__ == "__main__":
    main()
