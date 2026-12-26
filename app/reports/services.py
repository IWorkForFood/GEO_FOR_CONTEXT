"""Сценарии модуля reports (§7): выгрузки и лента «Журнал».

Читают модели других модулей напрямую (§7); координаты выводятся в `project.crs`
через `app/geo.py`, а времена — в `project.timezone` через `app/reports/timezone.py`
(в БД всё в UTC). Долгие выгрузки ставятся в очередь через `platform/jobs`, файлы
кладутся через `platform/storage`. Лента «Журнал» — объединение
`field_data.record_history` и `platform.audit_event` по времени (сборка здесь,
`platform` про полевые данные не знает).
"""

from __future__ import annotations

# TODO (next pass):
# async def journal_feed(session, project_id, since=None) -> list[...]:  # record_history + audit.query
# async def export(session, kind, params) -> GeneratedFileORM: ...       # через exporters/, jobs, storage
