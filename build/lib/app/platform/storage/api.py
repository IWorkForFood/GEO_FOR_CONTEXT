"""Хранение файлов — интерфейс (§5.4). Единственная «дверь» для доменных модулей.

`FileStorage` — Protocol со сменной реализацией: сейчас локальный диск
(`local_disk.py`), при переезде на сервер — S3 / MinIO, интерфейс не меняется.
Конкретную реализацию выбирает `main.py` по настройке `STORAGE_BACKEND`.
"""

from __future__ import annotations

from typing import BinaryIO, Protocol


class FileStorage(Protocol):
    def put(self, key: str, data: BinaryIO) -> str: ...

    def get(self, key: str) -> BinaryIO: ...

    def delete(self, key: str) -> None: ...

    def url(self, key: str) -> str: ...
