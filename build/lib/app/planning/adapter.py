"""Адаптер planning под порт `project.ports.PlanningSink` (конкретная реализация, DIP).

Тонкая обёртка: делегирует в `planning.services`. Живёт здесь (не в project), поэтому
`planning → project` (по направлению FK) — `project` остаётся листом и planning не знает.
Связывается в composition root (`main.py` → `app.state.planning_sink`), как pg_table/
local_disk для jobs/storage.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.planning import services as planning_services


class PlanningAdapter:
    """Реализация `PlanningSink`: контур/подложка и обзор сущностей через planning.services."""

    async def create_contour(self, session: AsyncSession, data: Mapping[str, Any]) -> None:
        await planning_services.create_contour(session, data)

    async def create_basemap(self, session: AsyncSession, data: Mapping[str, Any]) -> None:
        await planning_services.create_basemap(session, data)

    async def create_grid(self, session: AsyncSession, data: Mapping[str, Any]) -> None:
        await planning_services.create_grid(session, data)

    async def create_profile(self, session: AsyncSession, data: Mapping[str, Any]) -> None:
        await planning_services.create_profile(session, data)

    async def create_planned_point(self, session: AsyncSession, data: Mapping[str, Any]) -> None:
        await planning_services.create_planned_point(session, data)

    async def list_project_entities(
        self, session: AsyncSession, project_ids: Sequence[UUID]
    ) -> dict[UUID, list[tuple[str, UUID]]]:
        return await planning_services.list_project_entities(session, project_ids)
