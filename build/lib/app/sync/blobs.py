"""Порт хранилища блобов для синхронизации (content-addressing, ADR-0001).

Отделён от `platform.storage.FileStorage`: тому хватает put/get/delete, а HAVE/NEED
и resumable-заливка требуют ещё двух вещей — проверки наличия по `sha256` и докачки
по смещению. Реализацию выбирает `main.py` (сейчас in-memory заглушка fundament-этапа);
в тестах подменяется моком через `app.dependency_overrides[blob_store]`.
"""

from __future__ import annotations

import hashlib
from typing import Protocol

from fastapi import Request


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


class InMemoryBlobStore:
    """Заглушка в памяти (fundament-этап). НЕ для прод — заменить на диск/S3 (§5.4)."""

    def __init__(self) -> None:
        self._done: dict[str, bytes] = {}      # завершённые блобы по РЕАЛЬНОМУ sha256
        self._parts: dict[str, bytearray] = {}  # накопленные чанки по заявленному sha256

    def has(self, sha256: str) -> bool:
        return sha256 in self._done

    def received(self, sha256: str) -> int:
        if sha256 in self._done:
            return len(self._done[sha256])
        return len(self._parts.get(sha256, b""))

    def append(self, sha256: str, offset: int, chunk: bytes) -> int:
        buf = self._parts.setdefault(sha256, bytearray())
        if offset != len(buf):
            raise ValueError(f"чанк не по порядку: offset={offset}, получено={len(buf)}")
        buf.extend(chunk)
        return len(buf)

    def finalize(self, sha256: str) -> tuple[str, int]:
        data = bytes(self._parts.pop(sha256, b""))
        digest = hashlib.sha256(data).hexdigest()
        self._done[digest] = data              # адресуем по реальному хешу
        return digest, len(data)

    def read(self, sha256: str) -> bytes:
        return self._done[sha256]              # KeyError, если нет; вызывающий проверяет has()


def blob_store(request: Request) -> BlobStore:
    """FastAPI-зависимость: берёт хранилище из `app.state.blobs`. В тестах подменяется."""
    return request.app.state.blobs
