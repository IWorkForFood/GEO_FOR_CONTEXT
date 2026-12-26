"""Поведенческие тесты заведения веб-пользователей (POST /auth/users).

Сценарий «старший геолог добавляет коллегу с теми же правами» (§7): создание учётки
с ролью senior_geologist доступно тому, у кого есть право `user:create`. Права берутся
из посева схемы (миграция 0001): senior_geologist — `all` на всё, geologist — без прав
на `user`. Обработчик делит засеянную (откатываемую) транзакцию через
`dependency_overrides[get_session]`, роль — через `get_current_user` (как в field_data).
"""

from __future__ import annotations

import uuid

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.deps import get_current_user
from app.accounts.schemas import UserDTO
from app.db import get_session
from app.main import create_app


def _user(role_code: str) -> UserDTO:
    return UserDTO(
        id=uuid.uuid4(), login="caller", role_code=role_code,
        is_active=True, must_change_pw=False,
    )


def _client(async_session: AsyncSession, user: UserDTO):
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


async def test_senior_adds_another_senior(async_session) -> None:
    """Старший геолог заводит коллегу: роль senior_geologist, must_change_pw=true."""
    login = f"colleague-{uuid.uuid4().hex[:8]}"
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.post("/auth/users", json={"login": login, "password": "Secret123!"})

    assert r.status_code == 201, r.text
    body = r.json()
    assert body["login"] == login
    assert body["role_code"] == "senior_geologist"
    assert body["must_change_pw"] is True

    row = (await async_session.execute(
        text("SELECT r.code, u.must_change_pw FROM accounts.user_account u "
             "JOIN accounts.role r ON r.id = u.role_id WHERE u.login = :l"),
        {"l": login})).first()
    assert row[0] == "senior_geologist" and row[1] is True


async def test_geologist_forbidden(async_session) -> None:
    """У геолога нет права user:create → 403, учётка не заводится."""
    login = f"nope-{uuid.uuid4().hex[:8]}"
    async with _client(async_session, _user("geologist")) as ac:
        r = await ac.post("/auth/users", json={"login": login, "password": "Secret123!"})

    assert r.status_code == 403, r.text
    cnt = (await async_session.execute(
        text("SELECT count(*) FROM accounts.user_account WHERE login = :l"), {"l": login})).scalar()
    assert cnt == 0


async def test_duplicate_login_conflict(async_session) -> None:
    """Повтор логина → 409 (сработал unique-констрейнт)."""
    login = f"dup-{uuid.uuid4().hex[:8]}"
    async with _client(async_session, _user("senior_geologist")) as ac:
        first = await ac.post("/auth/users", json={"login": login, "password": "Secret123!"})
        assert first.status_code == 201, first.text
        second = await ac.post("/auth/users", json={"login": login, "password": "Secret123!"})

    assert second.status_code == 409, second.text


async def test_unknown_role_400(async_session) -> None:
    """Неизвестная роль → 400."""
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.post(
            "/auth/users",
            json={"login": f"x-{uuid.uuid4().hex[:8]}", "password": "Secret123!", "role_code": "ghost"},
        )
    assert r.status_code == 400, r.text


async def test_short_password_422(async_session) -> None:
    """Пароль короче 8 символов отбивается валидацией схемы (422)."""
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.post("/auth/users", json={"login": "y", "password": "short"})
    assert r.status_code == 422, r.text
