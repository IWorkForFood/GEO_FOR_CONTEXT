"""Порты модуля accounts: что ему нужно знать от других модулей (DIP, как `project/ports.py`)."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Protocol
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.schemas import DeviceActivity


class DeviceActivitySource(Protocol):
    """Что известно об обмене с телефонами (реализует sync, связывает `main.py`)."""

    async def activity(
        self, session: AsyncSession, device_ids: Collection[UUID]
    ) -> Mapping[UUID, DeviceActivity]: ...
