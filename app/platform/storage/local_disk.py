"""Реализация хранилища файлов на локальном диске (§5.4).

Корень берётся из настройки (`STORAGE_ROOT`). Эту реализацию видит только `main.py`
(import-linter `adapters-behind-doors`); доменные модули ходят через
`app.platform.storage.api.FileStorage`. При переезде на сервер заменяется на S3/MinIO.
"""

from __future__ import annotations

from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from typing import BinaryIO

from app.platform.storage.api import FileStorage

__all__ = ["LocalDiskStorage"]


class LocalDiskStorage:
    """Реализует `app.platform.storage.api.FileStorage` поверх локального диска."""

    def __init__(self, root: str) -> None:
        self._root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        path = (self._root / key).resolve()
        if not path.is_relative_to(self._root) or path == self._root:
            raise ValueError("Недопустимый ключ файла")
        return path

    def put(self, key: str, data: BinaryIO) -> str:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # Незаконченная запись никогда не видна читателю по итоговому ключу.
        tmp = NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with tmp:
                copyfileobj(data, tmp)
            Path(tmp.name).replace(path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return key

    def get(self, key: str) -> BinaryIO:
        return self._path(key).open("rb")

    def delete(self, key: str) -> None:  # pragma: no cover - заглушка
        raise NotImplementedError

    def url(self, key: str) -> str:  # pragma: no cover - заглушка
        raise NotImplementedError


_: FileStorage = LocalDiskStorage(root=".")  # проверка соответствия протоколу
