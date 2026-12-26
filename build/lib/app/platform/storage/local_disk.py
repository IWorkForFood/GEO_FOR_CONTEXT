"""Реализация хранилища файлов на локальном диске (§5.4).

Корень берётся из настройки (`STORAGE_ROOT`). Эту реализацию видит только `main.py`
(import-linter `adapters-behind-doors`); доменные модули ходят через
`app.platform.storage.api.FileStorage`. При переезде на сервер заменяется на S3/MinIO.
"""

from __future__ import annotations

from typing import BinaryIO

from app.platform.storage.api import FileStorage

__all__ = ["LocalDiskStorage"]


class LocalDiskStorage:
    """Реализует `app.platform.storage.api.FileStorage` поверх локального диска."""

    def __init__(self, root: str) -> None:
        self._root = root

    # TODO (next pass): put/get/delete/url через pathlib поверх self._root.
    def put(self, key: str, data: BinaryIO) -> str:  # pragma: no cover - заглушка
        raise NotImplementedError

    def get(self, key: str) -> BinaryIO:  # pragma: no cover - заглушка
        raise NotImplementedError

    def delete(self, key: str) -> None:  # pragma: no cover - заглушка
        raise NotImplementedError

    def url(self, key: str) -> str:  # pragma: no cover - заглушка
        raise NotImplementedError


_: FileStorage = LocalDiskStorage(root=".")  # проверка соответствия протоколу
