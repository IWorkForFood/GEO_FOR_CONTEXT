"""Журнал действий (§7). Обычные функции — интерфейса не нужно.

Пишет действия, которые НЕ являются версией полевой записи (версии — в
`field_data.record_history`, их сюда не писать). В `audit_event` пишутся: вход/выход,
импорт/экспорт пакета, создание проекта, правки структуры (настройки, контур, сеть,
профили, справочники, формы), подтверждение сети, перенос проектной точки,
подтверждение и замена исполнителя, просмотр конфликта, резервные копии, выгрузки.
`platform` не импортирует доменные модули — событие принимается в общем виде (§8).
"""

from __future__ import annotations

# TODO (next pass):
# async def record(session, event_type, entity_type=None, entity_id=None,
#                  old=None, new=None, user_id=None, device_id=None, project_id=None) -> None: ...
# async def query(session, filters) -> list[AuditEventORM]: ...   # для ленты «Журнал» в reports
