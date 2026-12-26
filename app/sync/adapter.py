"""Сведения sync о телефонах для других модулей: порты `project.ports.DeviceProjects` и
`accounts.ports.DeviceActivitySource` (связывает `main.py`, DIP)."""

from __future__ import annotations

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import func, select, union, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import DeviceORM
from app.accounts.schemas import DeviceActivity, DeviceProject
from app.project.models import EmployeeAliasORM, EmployeeORM, ProjectORM
from app.sync.models import (
    DeviceProjectORM,
    DeviceStateORM,
    ProjectPackageORM,
    ReceivedChangeORM,
)


class DeviceProjectsAdapter:
    async def stored_on(
        self, session: AsyncSession, device_ids: Collection[UUID]
    ) -> set[UUID]:
        """Проекты, привязанные к устройствам. Отозванные и ни за кем не закреплённые не
        считаются: такую строку sync заводит сам по одному лишь `device_id` из запроса.

        `token_hash` не требуем: сопряжения по токену ещё нет, он пуст у всех телефонов, а
        доверие телефону выражает закрепление, которое делает старший геолог.
        """
        if not device_ids:
            return set()
        return set(
            await session.scalars(
                select(DeviceProjectORM.project_id)
                .join(DeviceORM, DeviceORM.id == DeviceProjectORM.device_id)
                .where(
                    DeviceORM.id.in_(device_ids),
                    DeviceORM.revoked_at.is_(None),
                    DeviceORM.user_id.is_not(None),
                )
            )
        )

    async def activity(
        self, session: AsyncSession, device_ids: Collection[UUID]
    ) -> dict[UUID, DeviceActivity]:
        """Последний обмен, проекты и исполнители каждого телефона."""
        if not device_ids:
            return {}
        seen = union_all(
            select(ReceivedChangeORM.device_id, ReceivedChangeORM.received_at.label("at")),
            select(ProjectPackageORM.device_id, ProjectPackageORM.created_at),
            select(DeviceStateORM.device_id, DeviceStateORM.last_push_at),
            select(DeviceStateORM.device_id, DeviceStateORM.last_seen_at),
        ).subquery()
        last = {
            device_id: at
            for device_id, at in await session.execute(
                select(seen.c.device_id, func.max(seen.c.at))
                .where(seen.c.device_id.in_(device_ids))
                .group_by(seen.c.device_id)
            )
        }

        projects: dict[UUID, list[DeviceProject]] = {}
        for device_id, project_id, name in await session.execute(
            select(DeviceProjectORM.device_id, ProjectORM.id, ProjectORM.name)
            .join(ProjectORM, ProjectORM.id == DeviceProjectORM.project_id)
            .where(DeviceProjectORM.device_id.in_(device_ids))
            .order_by(ProjectORM.name, ProjectORM.id)
        ):
            projects.setdefault(device_id, []).append(DeviceProject(id=project_id, name=name))

        came = union(
            select(EmployeeORM.added_from_device.label("device_id"), EmployeeORM.id),
            select(EmployeeAliasORM.from_device, EmployeeAliasORM.employee_id),
        ).subquery()
        executors: dict[UUID, list[str]] = {}
        for device_id, full_name in await session.execute(
            select(came.c.device_id, EmployeeORM.full_name)
            .join(EmployeeORM, EmployeeORM.id == came.c.id)
            .where(came.c.device_id.in_(device_ids))
            .order_by(EmployeeORM.full_name)
        ):
            executors.setdefault(device_id, []).append(full_name)

        return {
            device_id: DeviceActivity(
                last_exchange_at=last.get(device_id),
                projects=projects.get(device_id, []),
                executors=executors.get(device_id, []),
            )
            for device_id in device_ids
        }
