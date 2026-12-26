"""Порт хранилища блобов для синхронизации (content-addressing, ADR-0001).

Отделён от `platform.storage.FileStorage`: тому хватает put/get/delete, а HAVE/NEED
и resumable-заливка требуют ещё двух вещей — проверки наличия по `sha256` и докачки
по смещению. Реализацию выбирает `main.py`;
в тестах подменяется моком через `app.dependency_overrides[blob_store]`.
"""

from __future__ import annotations

import hashlib
import re
from io import BytesIO
from typing import Protocol

from fastapi import Request

from app.platform.storage.api import FileStorage


class BlobStore(Protocol):
    """Хранилище блобов, адресуемых по sha256 содержимого."""

    def has(self, sha256: str) -> bool:
        """Есть ли уже целиком залитый блоб с таким хешем (для HAVE/NEED и идемпотентности)."""

    def received(self, sha256: str) -> int:
        """Сколько байт уже получено (для докачки: ответ на `HEAD`)."""

    def append(self, sha256: str, offset: int, chunk: bytes) -> int:
        """Дописать чанк с позиции `offset`; вернуть сколько всего байт получено."""

    def finalize(self, sha256: str) -> tuple[str, int]:
        """Завершить сборку: вернуть (посчитанный sha256, размер). Коммитит блоб под
        РЕАЛЬНЫМ хешем содержимого — если он не совпал с заявленным, вызывающий решает."""

    def read(self, sha256: str) -> bytes:
        """Байты целиком залитого блоба (отдача на телефон, `GET /files/{sha256}`).

        Вызывать только когда `has(sha256)` истинно. Диск/S3-реализация должна отдавать
        поток, а не грузить в память; in-memory-заглушка возвращает всё содержимое."""


class _Uploads:
    """В памяти остаются только незавершённые загрузки."""

    def __init__(self) -> None:
        self._parts: dict[str, bytearray] = {}

    def _size(self, sha256: str) -> int | None:
        raise NotImplementedError

    def _save(self, digest: str, data: bytes) -> None:
        raise NotImplementedError

    def has(self, sha256: str) -> bool:
        return self._size(sha256) is not None

    def received(self, sha256: str) -> int:
        size = self._size(sha256)
        return size if size is not None else len(self._parts.get(sha256, b""))

    def append(self, sha256: str, offset: int, chunk: bytes) -> int:
        buf = self._parts.setdefault(sha256, bytearray())
        if offset != len(buf):
            raise ValueError(f"чанк не по порядку: offset={offset}, получено={len(buf)}")
        buf.extend(chunk)
        return len(buf)

    def finalize(self, sha256: str) -> tuple[str, int]:
        data = bytes(self._parts.pop(sha256, b""))
        digest = hashlib.sha256(data).hexdigest()
        if not self.has(digest):
            self._save(digest, data)
        return digest, len(data)


class StoredBlobs(_Uploads):
    """В архиве и хранилище один ключ: files/<реальный SHA-256>."""

    def __init__(self, storage: FileStorage) -> None:
        super().__init__()
        self.storage = storage

    @staticmethod
    def _key(digest: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise FileNotFoundError
        return f"files/{digest}"

    def _size(self, sha256: str) -> int | None:
        try:
            with self.storage.get(self._key(sha256)) as f:
                return f.seek(0, 2)
        except FileNotFoundError:
            return None

    def _save(self, digest: str, data: bytes) -> None:
        self.storage.put(self._key(digest), BytesIO(data))

    def read(self, sha256: str) -> bytes:
        with self.storage.get(self._key(sha256)) as f:
            return f.read()


class InMemoryBlobStore(_Uploads):
    """Изолированное хранилище для тестов."""

    def __init__(self) -> None:
        super().__init__()
        self._done: dict[str, bytes] = {}

    def _size(self, sha256: str) -> int | None:
        return len(self._done[sha256]) if sha256 in self._done else None

    def _save(self, digest: str, data: bytes) -> None:
        self._done[digest] = data

    def read(self, sha256: str) -> bytes:
        return self._done[sha256]


def blob_store(request: Request) -> BlobStore:
    """FastAPI-зависимость: берёт хранилище из `app.state.blobs`. В тестах подменяется."""
    return request.app.state.blobs
