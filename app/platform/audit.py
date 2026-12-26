"""Журнал действий (§7). Обычные функции — интерфейса не нужно.

Пишет действия, которые НЕ являются версией полевой записи (версии — в
`field_data.record_history`, их сюда не писать). В `audit_event` пишутся: вход/выход,
импорт/экспорт пакета, создание проекта, правки структуры (настройки, контур, сеть,
профили, справочники, формы), подтверждение сети, перенос проектной точки,
подтверждение и замена исполнителя, просмотр конфликта, резервные копии, выгрузки.
`platform` не импортирует доменные модули — событие принимается в общем виде (§8).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.platform.models import AuditEventORM


async def record(
    session: AsyncSession,
    event_type: str,
    entity_type: str | None = None,
    entity_id: UUID | None = None,
    *,
    old: Mapping[str, Any] | None = None,
    new: Mapping[str, Any] | None = None,
    user_id: UUID | None = None,
    device_id: UUID | None = None,
    project_id: UUID | None = None,
) -> None:
    """Записать действие в журнал в транзакции вызывающего (`old`/`new` — JSON-safe)."""
    session.add(
        AuditEventORM(
            event_type=event_type,
            entity_type=entity_type,
            entity_id=entity_id,
            old_value=dict(old) if old is not None else None,
            new_value=dict(new) if new is not None else None,
            user_id=user_id,
            device_id=device_id,
            project_id=project_id,
        )
    )


# TODO (next pass):
# async def query(session, filters) -> list[AuditEventORM]: ...   # для ленты «Журнал» в reports
