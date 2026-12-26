"""Закрепление телефонов за геологами: `/auth/devices` и права, которые оно даёт.

Владельца меняет только старший геолог с десктопа. По закреплённому действующему телефону
геолог разбирает исполнителей (`project/resolution.py`); без закрепления — 403.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from uuid import UUID

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.accounts import services as accounts_services
from app.db import get_session
from app.main import create_app
from app.project import resolution
from app.sync import services as sync_services
from app.sync.adapter import DeviceProjectsAdapter
from test_employee_resolution import (  # noqa: F401 — geologist/senior нужны pytest как фикстуры
    _arrive,
    _call,
    _add_pending,
    _confirm,
    _merge,
    _pending,
    _seed_user,
    geologist,
    senior,
)
from test_sync_executors import (  # noqa: F401 — known/ids нужны pytest как фикстуры
    NAME,
    _add_employee,
    _request,
    _roster,
    _scalar,
    _seed_device,
    _seed_project,
    _uuid,
    ids,
    known,
)
from test_sync_package import _manifest


async def _assign(session, user, device_id: str, user_id) -> httpx.Response:
    return await _call(session, user, "PUT", f"/auth/devices/{device_id}/owner",
                       json={"user_id": str(user_id)})


async def _clear(session, user, device_id: str) -> httpx.Response:
    return await _call(session, user, "DELETE", f"/auth/devices/{device_id}/owner")


async def _devices(session, user) -> dict[str, dict]:
    r = await _call(session, user, "GET", "/auth/devices")
    assert r.status_code == 200, r.text
    return {d["id"]: d for d in r.json()}


async def _owner(session, device_id: str):
    return await _scalar(session, "SELECT user_id FROM accounts.device WHERE id = :d", d=device_id)


async def _set(session, table: str, change: str, row_id) -> None:
    await session.execute(text(f"UPDATE {table} SET {change} WHERE id = :i"), {"i": row_id})


# --- список и назначение ------------------------------------------------------------


async def test_list_tells_phones_apart(async_session, known, senior, geologist) -> None:
    silent = replace(known, device_id=_uuid())
    await _seed_device(async_session, silent)
    await _set(async_session, "accounts.device", "model = 'Redmi 9', revoked_at = now()",
               silent.device_id)
    await _arrive(async_session, known)
    assert (await _assign(async_session, senior, known.device_id, geologist.id)).status_code == 204

    rows = await _devices(async_session, senior)
    active, revoked = rows[known.device_id], rows[silent.device_id]
    assert active["owner"]["id"] == str(geologist.id)
    assert "password_hash" not in active["owner"]
    assert active["last_exchange_at"] and active["revoked_at"] is None
    assert [p["id"] for p in active["projects"]] == [known.project_id]
    assert active["executors"] == [NAME]
    assert (revoked["model"], revoked["owner"], revoked["last_exchange_at"]) == (
        "Redmi 9", None, None)
    assert revoked["revoked_at"] and revoked["projects"] == revoked["executors"] == []


async def test_owner_is_one_but_phones_are_many(async_session, known, senior, geologist) -> None:
    second = replace(known, device_id=_uuid())
    await _seed_device(async_session, second)
    other = await _seed_user(async_session, "geologist")
    for phone in (known, second):
        r = await _assign(async_session, senior, phone.device_id, geologist.id)
        assert r.status_code == 204, r.text

    async def owned(user) -> set[str]:
        return {str(d) for d in await accounts_services.devices_of_user(async_session, user.id)}

    assert await owned(geologist) == {known.device_id, second.device_id}
    assert (await _assign(async_session, senior, second.device_id, other.id)).status_code == 204
    assert (await owned(geologist), await owned(other)) == ({known.device_id}, {second.device_id})
    await _set(async_session, "accounts.device", "revoked_at = now()", second.device_id)
    assert await owned(other) == set()


async def test_owner_changes_are_audited(async_session, known, senior, geologist) -> None:
    other = await _seed_user(async_session, "geologist")
    for user in (geologist, geologist, other):       # повтор того же события не создаёт
        assert (await _assign(async_session, senior, known.device_id, user.id)).status_code == 204
    for _ in range(2):
        assert (await _clear(async_session, senior, known.device_id)).status_code == 204
    events = (await async_session.execute(
        text("SELECT user_id, old_value->>'user_id', new_value->>'user_id' "
             "FROM platform.audit_event WHERE event_type = 'device_owner_changed' "
             "AND entity_type = 'device' AND entity_id = :d ORDER BY id"),
        {"d": known.device_id})).all()
    first, second = str(geologist.id), str(other.id)
    assert [tuple(e) for e in events] == [
        (senior.id, None, first), (senior.id, first, second), (senior.id, second, None)]


async def test_bad_assignments_are_explained(async_session, known, senior, geologist) -> None:
    device = known.device_id
    disabled = await _seed_user(async_session, "geologist")
    await _set(async_session, "accounts.user_account", "is_active = false", disabled.id)
    for device_id, user_id, code in (
        (_uuid(), geologist.id, 404), (device, _uuid(), 404),
        (device, disabled.id, 409), (device, senior.id, 409),
    ):
        r = await _assign(async_session, senior, device_id, user_id)
        assert (r.status_code, type(r.json()["detail"])) == (code, str)
    assert (await _assign(async_session, senior, device, "мусор")).status_code == 422
    assert (await _clear(async_session, senior, _uuid())).status_code == 404
    assert await _owner(async_session, device) is None

    # Отозванный телефон не закрепить, но прежнего владельца снять можно.
    assert (await _assign(async_session, senior, device, geologist.id)).status_code == 204
    await _set(async_session, "accounts.device", "revoked_at = now()", device)
    assert (await _assign(async_session, senior, device, geologist.id)).status_code == 409
    assert (await _clear(async_session, senior, device)).status_code == 204
    assert await _owner(async_session, device) is None


# --- кто может менять владельца ------------------------------------------------------


async def test_only_senior_manages_phones(async_session, known, geologist) -> None:
    device = known.device_id
    assert (await _call(async_session, geologist, "GET", "/auth/devices")).status_code == 403
    assert (await _assign(async_session, geologist, device, geologist.id)).status_code == 403
    assert (await _clear(async_session, geologist, device)).status_code == 403

    app = create_app()                                # телефон: только X-Device-Id, без входа

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers={"X-Device-Id": device}) as phone:
        replies = [
            await phone.get("/auth/devices"),
            await phone.put(f"/auth/devices/{device}/owner", json={"user_id": str(geologist.id)}),
            await phone.delete(f"/auth/devices/{device}/owner"),
        ]
    assert {r.status_code for r in replies} <= {401, 403}
    assert await _owner(async_session, device) is None


async def test_sync_cannot_touch_owner(async_session, known, senior, geologist) -> None:
    """Лишние поля о владельце в пакете и push не действуют ни на новый телефон, ни на
    закреплённый."""
    stranger = await _seed_user(async_session, "geologist")
    assert (await _assign(async_session, senior, known.device_id, geologist.id)).status_code == 204
    forged = {"user_id": str(stranger.id), "owner": str(stranger.id),
              "device": {"user_id": str(stranger.id)}}
    fresh = _uuid()
    for device in (known.device_id, fresh):
        ids = replace(known, device_id=device, package_id=_uuid())
        structure = _roster(ids, {"id": _uuid(), "full_name": NAME, **forged})
        manifest = {**_manifest(ids, counts={"executor": 1}), **forged}
        package = await _request(async_session, "POST", "/api/v1/sync/package", files={
            "manifest": ("m.json", json.dumps(manifest), "application/json"),
            "structure": ("s.json", json.dumps(structure), "application/json")})
        push = await _request(async_session, "POST", "/api/v1/sync/push",
                              json={"device_id": device, "changes": [], **forged})
        assert (package.status_code, push.status_code) == (200, 200), package.text + push.text
    assert await _owner(async_session, known.device_id) == geologist.id
    assert await _owner(async_session, fresh) is None


# --- права геолога по закреплённому телефону -------------------------------------------


async def test_full_path_assign_merge_unassign(async_session, known, senior, geologist) -> None:
    target = await _add_employee(async_session, known.project_id)
    first, second, third = [
        await _arrive(async_session, known, name=n) for n in (NAME, "Петров П.П.", "Сидоров С.С.")]
    assert (await _merge(async_session, geologist, first, target)).status_code == 403

    assert (await _assign(async_session, senior, known.device_id, geologist.id)).status_code == 204
    assert (await _merge(async_session, geologist, first, target)).status_code == 200
    assert (await _confirm(async_session, geologist, second)).status_code == 200
    assert [r["can_merge"] for r in await _pending(async_session, geologist)] == [True]

    assert (await _clear(async_session, senior, known.device_id)).status_code == 204
    r = await _merge(async_session, geologist, third, target)
    assert (r.status_code, r.json()["detail"]["code"]) == (403, "resolve_forbidden")
    assert (await _confirm(async_session, geologist, third)).status_code == 403


async def test_right_follows_the_phone(async_session, known, senior, geologist) -> None:
    """Сменили владельца — право у нового; отозвали телефон — ни у кого."""
    other = await _seed_user(async_session, "geologist")
    first, second = [await _arrive(async_session, known, name=n) for n in (NAME, "Петров П.П.")]
    for user in (geologist, other):
        assert (await _assign(async_session, senior, known.device_id, user.id)).status_code == 204
    assert (await _confirm(async_session, geologist, first)).status_code == 403
    assert (await _confirm(async_session, other, first)).status_code == 200
    await _set(async_session, "accounts.device", "revoked_at = now()", known.device_id)
    assert (await _confirm(async_session, other, second)).status_code == 403


@pytest.mark.parametrize("both_owned", [True, False])
async def test_projects_of_several_phones_add_up(
    async_session, known, senior, geologist, both_owned
) -> None:
    """Проекты двух телефонов складываются; со вторым чужим телефоном объединить нельзя."""
    second = replace(known, project_id=_uuid(), device_id=_uuid())
    await _seed_device(async_session, second)
    await _seed_project(async_session, second)
    target = await _add_employee(async_session, second.project_id)
    await _arrive(async_session, second, name="Петров П.П.")     # привязывает проект к телефону
    source = await _arrive(async_session, known)
    for phone in (known, second) if both_owned else (known,):
        r = await _assign(async_session, senior, phone.device_id, geologist.id)
        assert r.status_code == 204, r.text
    r = await _merge(async_session, geologist, source, target)
    assert r.status_code == (200 if both_owned else 403), r.text


async def test_geologist_cannot_bind_foreign_project(
    async_session, known, senior, geologist
) -> None:
    """Обход: привязать чужой проект к своему телефону и получить право на объединение."""
    foreign = replace(known, project_id=_uuid(), device_id=_uuid())
    await _seed_device(async_session, foreign)
    await _seed_project(async_session, foreign)
    target = await _add_employee(async_session, foreign.project_id)
    source = await _arrive(async_session, foreign)
    assert (await _assign(async_session, senior, known.device_id, geologist.id)).status_code == 204
    assert (await _merge(async_session, geologist, source, target)).status_code == 403

    async def bind(user, device_id: str) -> httpx.Response:
        return await _call(async_session, user, "POST", "/api/v1/sync/device-projects",
                           json={"device_id": device_id, "project_id": foreign.project_id})

    for device_id in (known.device_id, foreign.device_id, _uuid()):
        assert (await bind(geologist, device_id)).status_code == 403
    r = await _merge(async_session, geologist, source, target)
    assert (r.status_code, r.json()["detail"]["code"]) == (403, "resolve_forbidden")
    assert (await _confirm(async_session, geologist, source)).status_code == 403
    assert await _scalar(
        async_session, "SELECT count(*) FROM sync.device_project "
        "WHERE device_id = :d AND project_id = :p",
        d=known.device_id, p=foreign.project_id) == 0

    # Решение старшего геолога по-прежнему открывает и проект, и право.
    r = await bind(senior, known.device_id)
    assert (r.status_code, r.json()["status"]) == (200, "bound"), r.text
    assert (await _merge(async_session, geologist, source, target)).status_code == 200


# --- право не меняется, пока решение не зафиксировано (настоящие транзакции) ---------------


@pytest.fixture
async def owned(pg_url, engine, ids):
    """Зафиксированные данные: телефон геолога, pending и выбранный в проекте телефона."""
    eng = create_async_engine(pg_url)
    maker = async_sessionmaker(eng, expire_on_commit=False)
    async with maker.begin() as session:
        senior = await _seed_user(session, "senior_geologist")
        geologist = await _seed_user(session, "geologist")
        await _seed_device(session, ids)
        await _seed_project(session, ids)
        target = await _add_employee(session, ids.project_id)
        source = await _add_pending(session, ids.project_id)
        await sync_services.bind_device_project(
            session, UUID(ids.device_id), UUID(ids.project_id))
        await accounts_services.set_device_owner(
            session, UUID(ids.device_id), geologist.id, actor_id=senior.id)
    try:
        yield maker, senior, geologist, source, target
    finally:
        async with maker.begin() as session:
            for sql, value in (
                ("DELETE FROM platform.audit_event WHERE user_id = ANY(CAST(:v AS uuid[]))",
                 [str(senior.id), str(geologist.id)]),
                ("DELETE FROM project.project WHERE id = ANY(CAST(:v AS uuid[]))",
                 [ids.project_id]),
                ("DELETE FROM project.employee WHERE id = ANY(CAST(:v AS uuid[]))",
                 [source, target]),
                ("DELETE FROM accounts.device WHERE id = ANY(CAST(:v AS uuid[]))",
                 [ids.device_id]),
                ("DELETE FROM accounts.user_account WHERE id = ANY(CAST(:v AS uuid[]))",
                 [str(senior.id), str(geologist.id)]),
            ):
                await session.execute(text(sql), {"v": value})
        await eng.dispose()


async def _drop_right(session, how: str, device_id: str, senior) -> None:
    if how == "clear":
        await accounts_services.set_device_owner(
            session, UUID(device_id), None, actor_id=senior.id)
    else:
        await _set(session, "accounts.device", "revoked_at = now()", device_id)


@pytest.mark.parametrize("how", ["clear", "revoke"])
async def test_right_cannot_be_dropped_during_merge(owned, ids, how) -> None:
    maker, senior, geologist, source, target = owned
    async with maker() as deciding, maker() as other:
        await resolution.merge(deciding, geologist, DeviceProjectsAdapter(), UUID(source), UUID(target))
        await other.execute(text("SET LOCAL lock_timeout = '300ms'"))
        # Обмен с этим телефоном объединение не задерживает: внешний ключ на телефон совместим.
        await other.execute(
            text("INSERT INTO sync.received_change (change_id, device_id, entity, result) "
                 "VALUES (:c, :d, 'sampling_record', 'accepted')"),
            {"c": _uuid(), "d": ids.device_id})
        with pytest.raises(OperationalError, match="lock timeout|блокировк"):
            await _drop_right(other, how, ids.device_id, senior)
        await other.rollback()
        await deciding.commit()
        await _drop_right(other, how, ids.device_id, senior)      # после commit — сразу
        await other.commit()


@pytest.mark.parametrize("how", ["clear", "revoke"])
async def test_merge_waits_for_dropped_right(owned, ids, how) -> None:
    maker, senior, geologist, source, target = owned
    async with maker() as deciding, maker() as other:
        await _drop_right(other, how, ids.device_id, senior)
        merging = asyncio.create_task(
            resolution.merge(deciding, geologist, DeviceProjectsAdapter(), UUID(source), UUID(target)))
        done, _ = await asyncio.wait({merging}, timeout=0.5)
        assert not done
        await other.commit()
        with pytest.raises(resolution.ResolveRejected) as refused:
            await asyncio.wait_for(merging, timeout=10)
        assert refused.value.status_code == 403


@pytest.mark.parametrize("how", ["clear", "revoke", "foreign_project"])
async def test_adding_waits_for_dropped_right(owned, ids, how) -> None:
    """Право на исполнителя пропадает одновременно с добавлением: снят телефон или старший
    включил человека в чужой проект."""
    maker, senior, geologist, _, target = owned
    foreign = replace(ids, project_id=_uuid())
    try:
        async with maker() as adding, maker() as other:
            if how == "foreign_project":
                await _seed_project(other, foreign)
                await resolution.add_to_project(
                    other, senior, DeviceProjectsAdapter(), UUID(foreign.project_id),
                    employee_id=UUID(target))
            else:
                await _drop_right(other, how, ids.device_id, senior)
            task = asyncio.create_task(resolution.add_to_project(
                adding, geologist, DeviceProjectsAdapter(), UUID(ids.project_id),
                employee_id=UUID(target)))
            done, _ = await asyncio.wait({task}, timeout=0.5)
            assert not done
            await other.commit()
            with pytest.raises(resolution.ResolveRejected) as refused:
                await asyncio.wait_for(task, timeout=10)
            assert refused.value.detail["code"] == "add_forbidden"
    finally:
        async with maker.begin() as session:
            await session.execute(
                text("DELETE FROM project.project WHERE id = :p"), {"p": foreign.project_id})
