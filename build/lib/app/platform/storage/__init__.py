"""Хранение файлов (§5.4): интерфейс `api.py` — единственная «дверь», реализации рядом.

Доменные модули кладут и читают файлы (фото, пакеты, выгрузки, резервные копии)
только через `app.platform.storage.api.FileStorage`, не через пути на диске (§11).
Реализация выбирается в `main.py` по настройке `STORAGE_BACKEND`. import-linter
`adapters-behind-doors` запрещает импорт `local_disk` откуда-либо, кроме `main.py`.
"""

from __future__ import annotations
