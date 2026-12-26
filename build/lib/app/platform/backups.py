"""Резервные копии (§7). Обычные функции — интерфейса не нужно.

Копии кладутся через `platform/storage`. Долгие операции — через `platform/jobs`.
`before_operation` создаётся перед импортом пакета. `cleanup()` применяет политику
хранения (сколько ночных/недельных копий держать).
"""

from __future__ import annotations

# TODO (next pass):
# async def create(session, project_id, kind) -> BackupORM: ...   # kind: manual|nightly|before_operation
# async def restore(session, backup_id) -> None: ...
# async def copy_to_usb(session, backup_id, target) -> None: ...
# async def cleanup(session) -> None: ...   # политика хранения: держать N ночных, M недельных
