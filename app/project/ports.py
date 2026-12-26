"""Порты модуля project — абстракции, которые project объявляет для своих нужд (DIP).

`project` сам оркестрирует сборку структуры проекта (`project/structure.py`), но часть
сущностей (контур, подложка) принадлежит `planning`. Чтобы НЕ импортировать `planning`
(и не инвертировать направление FK `planning → project`), project зависит от абстракции
`PlanningSink`, а конкретную реализацию (`planning/adapter.py`) подставляет composition
root (`main.py`, через `app.state.planning_sink`) — ровно как jobs/storage (§5.4).

Структурная типизация (`Protocol`): реализации соответствие по сигнатурам, импорт
этого модуля в них не обязателен.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any, Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


class PlanningSink(Protocol):
    """Операции planning, нужные project'у: сборка структуры и обзор проектов."""

    async def create_contour(self, session: AsyncSession, data: Mapping[str, Any]) -> None: ...

    async def create_basemap(self, session: AsyncSession, data: Mapping[str, Any]) -> None: ...

    async def create_grid(self, session: AsyncSession, data: Mapping[str, Any]) -> None: ...

    async def create_profile(self, session: AsyncSession, data: Mapping[str, Any]) -> None: ...

    async def create_planned_point(self, session: AsyncSession, data: Mapping[str, Any]) -> None: ...

    async def list_project_entities(
        self, session: AsyncSession, project_ids: Sequence[UUID]
    ) -> Mapping[UUID, list[tuple[str, UUID]]]:
        """Сущности planning по каждому проекту: project_id → [(тип, id), ...].

        Нужно обзору `GET /projects`, чтобы показать, что лежит в проекте, не импортируя
        planning (контуры, сеть, профили, точки, подложки, треки принадлежат planning).
        """
        ...


class DeviceProjects(Protocol):
    """Какие проекты хранились на устройствах (`sync.device_project`, реализует sync)."""

    async def stored_on(
        self, session: AsyncSession, device_ids: Collection[UUID]
    ) -> set[UUID]: ...
