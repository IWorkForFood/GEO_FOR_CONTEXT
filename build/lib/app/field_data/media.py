"""Фото и аудио точек (§5.4): правка подписи и просмотр на десктопе.

Приём медиа (метаданные + байты + дедуп по sha256) перенесён в sync: телефон шлёт
`FieldChange entity="media"`, байты — через `PUT /api/v1/sync/files/{sha256}`, строку
`field_data.media` создаёт `field_data.services._apply_media` (`storage_path=files/<sha256>`).
Здесь остаётся только то, что делает десктоп поверх уже принятой записи: правит подпись
(`caption`) и отдаёт текущее состояние. Байты файла достаются по `sha256` через
`GET /api/v1/sync/files/{sha256}`.
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.field_data.models import MediaORM
from app.field_data.schemas import MediaView


class MediaNotFound(Exception):
    """Медиа с таким id нет (→ 404)."""


async def set_caption(
    session: AsyncSession, media_id: UUID, caption: str | None
) -> MediaView:
    """Задать/изменить подпись к фото или аудио (не трогает файл и статус передачи)."""
    row = await session.get(MediaORM, media_id)
    if row is None:
        raise MediaNotFound(str(media_id))
    row.caption = caption
    await session.flush()
    await session.refresh(row, ["server_seq"])
    return _view(row)


async def get_media(session: AsyncSession, media_id: UUID) -> MediaView:
    """Текущее состояние медиа (привязка, статус передачи, подпись)."""
    row = await session.get(MediaORM, media_id)
    if row is None:
        raise MediaNotFound(str(media_id))
    return _view(row)


def _view(row: MediaORM) -> MediaView:
    return MediaView(
        id=row.id,
        kind=row.kind.value if hasattr(row.kind, "value") else row.kind,
        file_name=row.file_name,
        sha256=row.sha256,
        seq_no=row.seq_no,
        executor_id=row.executor_id,
        caption=row.caption,
        upload=row.upload.value if hasattr(row.upload, "value") else row.upload,
        storage_path=row.storage_path,
    )
