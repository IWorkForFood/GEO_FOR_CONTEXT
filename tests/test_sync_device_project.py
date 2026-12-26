"""Поведенческие тесты привязки проекта к устройству — POST /api/v1/sync/device-projects.

Открывает направление сервер→телефон для десктоп-проекта: пишет строку
`sync.device_project`, по которой `pull` этого устройства начинает отдавать проект.
Обработчик делит транзакцию с проверками через `app.dependency_overrides[get_session]`
+ `httpx.ASGITransport`; авторизация десктопа подменяется (`get_current_user`); откат —
фикстурой `async_session` (tests/conftest.py).

Покрываем: привязку + идемпотентность (bound → already_bound); отказы `404` (нет проекта
/ нет устройства), `409 device_revoked`; требование авторизации.
"""

from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.deps import get_current_user
from app.accounts.schemas import UserDTO
from app.db import get_session
from app.main import create_app


def _uuid() -> str:
    return str(uuid.uuid4())


def _user() -> UserDTO:
    return UserDTO(
        id=uuid.uuid4(), login="senior", role_code="senior_geologist",
        is_active=True, must_change_pw=False,
    )


async def _seed_device(session: AsyncSession, device_id: str, *, revoked: bool = False) -> None:
    revoked_at = "now()" if revoked else "NULL"
    await session.execute(
        text(
            "INSERT INTO accounts.device (id, label, token_hash, revoked_at) "
            f"VALUES (:id, 'test', :tok, {revoked_at})"
        ),
        {"id": device_id, "tok": device_id},
    )


async def _seed_project(session: AsyncSession, project_id: str) -> None:
    await session.execute(
        text(
            "INSERT INTO project.project (id, name, mode, site_name, timezone, utm_zone, created_on) "
            "VALUES (:id, 'proj', 'geochemical', 'site', 'UTC', 37, 'desktop')"
        ),
        {"id": project_id},
    )


async def _post_bind(
    async_session: AsyncSession, body: dict, *, authed: bool = True
) -> httpx.Response:
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    if authed:
        app.dependency_overrides[get_current_user] = _user

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        return await ac.post("/api/v1/sync/device-projects", json=body)


async def _row_count(session: AsyncSession, device_id: str, project_id: str) -> int:
    return (
        await session.execute(
            text(
                "SELECT count(*) FROM sync.device_project "
                "WHERE device_id = :d AND project_id = :p"
            ),
            {"d": device_id, "p": project_id},
        )
    ).scalar_one()


# --- привязка + идемпотентность ----------------------------------------------


async def test_bind_creates_row(async_session) -> None:
    """Первая привязка → 200 bound, ровно одна строка device_project."""
    device_id, project_id = _uuid(), _uuid()
    await _seed_device(async_session, device_id)
    await _seed_project(async_session, project_id)
    await async_session.flush()

    r = await _post_bind(async_session, {"device_id": device_id, "project_id": project_id})

    assert r.status_code == 200, r.text
    assert r.json() == {
        "device_id": device_id, "project_id": project_id, "status": "bound",
    }
    assert await _row_count(async_session, device_id, project_id) == 1


async def test_bind_is_idempotent(async_session) -> None:
    """Повтор той же привязки → already_bound, без дублей строк (ON CONFLICT DO NOTHING)."""
    device_id, project_id = _uuid(), _uuid()
    await _seed_device(async_session, device_id)
    await _seed_project(async_session, project_id)
    await async_session.flush()

    body = {"device_id": device_id, "project_id": project_id}
    first = await _post_bind(async_session, body)
    assert first.json()["status"] == "bound"

    second = await _post_bind(async_session, body)
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "already_bound"
    assert await _row_count(async_session, device_id, project_id) == 1


# --- отказы ------------------------------------------------------------------


async def test_unknown_project_404(async_session) -> None:
    """Проект не существует → 404 project_not_found, строка не создаётся."""
    device_id, project_id = _uuid(), _uuid()
    await _seed_device(async_session, device_id)
    await async_session.flush()

    r = await _post_bind(async_session, {"device_id": device_id, "project_id": project_id})

    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "project_not_found"
    assert await _row_count(async_session, device_id, project_id) == 0


async def test_unknown_device_404(async_session) -> None:
    """Устройство не сопряжено → 404 device_not_found (в отличие от TOFU в push — тут не заводим)."""
    device_id, project_id = _uuid(), _uuid()
    await _seed_project(async_session, project_id)
    await async_session.flush()

    r = await _post_bind(async_session, {"device_id": device_id, "project_id": project_id})

    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "device_not_found"
    assert await _row_count(async_session, device_id, project_id) == 0


async def test_revoked_device_409(async_session) -> None:
    """Отозванное устройство не получает новых проектов → 409 device_revoked."""
    device_id, project_id = _uuid(), _uuid()
    await _seed_device(async_session, device_id, revoked=True)
    await _seed_project(async_session, project_id)
    await async_session.flush()

    r = await _post_bind(async_session, {"device_id": device_id, "project_id": project_id})

    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "device_revoked"
    assert await _row_count(async_session, device_id, project_id) == 0


def test_requires_auth() -> None:
    """Без веб-авторизации ручка не пускает (действие десктопа, не телефона)."""
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    r = client.post(
        "/api/v1/sync/device-projects",
        json={"device_id": _uuid(), "project_id": _uuid()},
    )
    assert r.status_code in (401, 403)
