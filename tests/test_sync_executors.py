"""Двусторонняя синхронизация исполнителей (ADR-0002 §3): пакет ZIP и multipart.

Сервер → телефон: пакет несёт всех исполнителей проекта; `id` привязанного — его alias,
непривязанного — `employee.id`. Телефон → сервер: сопоставление по alias или employee.id,
незнакомый попадает в реестр и в проект; повтор и круг «сервер → телефон → сервер» дублей
не создают. Каждый сценарий проверяем на обоих транспортах.
"""

from __future__ import annotations

import asyncio
import io
import json
import zipfile
from dataclasses import replace

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.db as app_db
from app.accounts.deps import get_current_user
from app.db import get_session
from app.main import create_app
from app.sync.blobs import InMemoryBlobStore
from app.sync.package.reader import read_package, read_package_zip
from test_project_authoring import _user
from test_sync_package import (  # noqa: F401 — ids нужен pytest как фикстура
    PackageIds,
    _manifest,
    _scalar,
    _seed_device,
    _seed_project,
    _structure,
    _uuid,
    ids,
)

NAME = "Иванов И.И."


@pytest.fixture(params=["multipart", "zip"])
def transport(request) -> str:
    return request.param


async def _request(session: AsyncSession, method: str, path: str, **kwargs) -> httpx.Response:
    app = create_app()

    async def _override_session():
        yield session

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_current_user] = _user
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as ac:
        return await ac.request(method, path, **kwargs)


async def _send(session: AsyncSession, transport: str, ids: PackageIds, structure: dict,
                *, package_id: str | None = None) -> dict:
    """Пакет с телефона (по умолчанию с новым package_id), counts — как считает телефон."""
    manifest = _manifest(replace(ids, package_id=package_id or _uuid()),
                         counts={"executor": len(structure.get("executors", []))})
    if transport == "zip":
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("manifest.json", json.dumps(manifest))
            zf.writestr("structure.json", json.dumps(structure))
        r = await _request(session, "POST", "/api/v1/sync/package.zip", content=buf.getvalue())
    else:
        r = await _request(session, "POST", "/api/v1/sync/package", files={
            "manifest": ("manifest.json", json.dumps(manifest), "application/json"),
            "structure": ("structure.json", json.dumps(structure), "application/json"),
        })
    assert r.status_code == 200, r.text
    return r.json()


async def _receive(session: AsyncSession, transport: str, project_id: str,
                   device_id: str) -> dict[str, dict]:
    """Пакет для телефона → исполнители по employee_id (JSON, как его увидит телефон)."""
    path = "/api/v1/sync/package" + (".zip" if transport == "zip" else "")
    r = await _request(session, "GET", path, params={"project_id": project_id},
                       headers={"X-Device-Id": device_id})
    assert r.status_code == 200, r.text
    if transport == "zip":
        package = read_package_zip(r.content, InMemoryBlobStore())
    else:
        from starlette.requests import Request

        async def receive():
            return {"type": "http.request", "body": r.content, "more_body": False}

        scope = {"type": "http", "method": "POST",
                 "headers": [(b"content-type", r.headers["content-type"].encode())]}
        package = await read_package(await Request(scope, receive).form(), InMemoryBlobStore())
    assert package.manifest.counts["executor"] == len(package.structure.executors)
    return {str(e.employee_id): e.model_dump(mode="json") for e in package.structure.executors}


def _roster(ids: PackageIds, *executors: dict) -> dict:
    """Структура из одних исполнителей — для проекта, который сервер уже знает."""
    return {"project": _structure(ids)["project"], "executors": list(executors)}


async def _add_employee(session: AsyncSession, project_id: str, *, name: str = NAME,
                        position: str | None = None) -> str:
    """Исполнитель, заведённый на десктопе и включённый в проект (без alias)."""
    employee_id = _uuid()
    await session.execute(
        text("INSERT INTO project.employee (id, full_name, position) VALUES (:id, :n, :p)"),
        {"id": employee_id, "n": name, "p": position},
    )
    await session.execute(
        text("INSERT INTO project.project_employee (project_id, employee_id) VALUES (:p, :e)"),
        {"p": project_id, "e": employee_id},
    )
    return employee_id


async def _add_alias(session: AsyncSession, employee_id: str, device_id: str | None) -> str:
    alias_id = _uuid()
    await session.execute(
        text("INSERT INTO project.employee_alias (alias_id, employee_id, alias_name, from_device) "
             "VALUES (:a, :e, :n, :d)"),
        {"a": alias_id, "e": employee_id, "n": NAME, "d": device_id},
    )
    return alias_id


async def _totals(session: AsyncSession, project_id: str) -> tuple[int, int, int]:
    """(исполнителей в реестре, alias, исполнителей в проекте)."""
    return (
        await _scalar(session, "SELECT count(*) FROM project.employee"),
        await _scalar(session, "SELECT count(*) FROM project.employee_alias"),
        await _scalar(session, "SELECT count(*) FROM project.project_employee "
                               "WHERE project_id = :p", p=project_id),
    )


@pytest.fixture
async def known(async_session, ids) -> PackageIds:
    """Проект и телефон уже известны серверу."""
    await _seed_device(async_session, ids)
    await _seed_project(async_session, ids)
    return ids


# --- сервер → телефон ----------------------------------------------------------


async def test_export_tells_linked_from_new(async_session, known, transport) -> None:
    new = await _add_employee(async_session, known.project_id, name="Петров П.П.",
                              position="геолог")
    linked = await _add_employee(async_session, known.project_id)
    alias = await _add_alias(async_session, linked, known.device_id)

    rows = await _receive(async_session, transport, known.project_id, known.device_id)

    assert rows[new] == {
        "id": new, "employee_id": new, "alias_ids": [], "full_name": "Петров П.П.",
        "role": "геолог", "device_id": None,
    }
    assert rows[linked]["id"] == alias
    assert rows[linked]["alias_ids"] == [alias]
    assert len(rows) == 2


async def test_export_prefers_alias_of_requesting_device(async_session, known, transport) -> None:
    """У каждого телефона свой alias; постороннему (или скачавшему ZIP) — самый ранний."""
    other = replace(known, device_id=_uuid())
    await _seed_device(async_session, other)
    employee = await _add_employee(async_session, known.project_id)
    first = await _add_alias(async_session, employee, known.device_id)
    second = await _add_alias(async_session, employee, other.device_id)
    await async_session.execute(
        text("UPDATE project.employee_alias SET created_at = now() - interval '1 day' "
             "WHERE alias_id = :a"), {"a": first})

    async def exported(device_id: str) -> dict:
        return (await _receive(async_session, transport, known.project_id, device_id))[employee]

    assert (await exported(known.device_id))["id"] == first
    assert (await exported(other.device_id))["id"] == second
    assert (await exported(_uuid()))["id"] == first
    assert (await exported(_uuid()))["alias_ids"] == [first, second]


async def test_export_refresh_shows_current_executors(async_session, known, transport) -> None:
    """Тот же маршрут для уже загруженного проекта отдаёт актуальный состав."""
    assert await _receive(async_session, transport, known.project_id, known.device_id) == {}
    employee = await _add_employee(async_session, known.project_id)
    assert set(await _receive(async_session, transport, known.project_id,
                              known.device_id)) == {employee}
    await async_session.execute(
        text("UPDATE project.project_employee SET removed_at = now() WHERE employee_id = :e"),
        {"e": employee})
    assert await _receive(async_session, transport, known.project_id, known.device_id) == {}


# --- телефон → сервер ----------------------------------------------------------


async def test_new_project_registers_executor_with_role(async_session, ids, transport) -> None:
    """Телефон не шлёт device_id исполнителя и сам ещё незнаком: берём его из манифеста."""
    structure = _structure(ids)
    structure["executors"] = [{"id": ids.executor_id, "project_id": ids.project_id,
                               "full_name": NAME, "role": "техник"}]
    await _send(async_session, transport, ids, structure)
    row = (await async_session.execute(
        text("SELECT e.full_name, e.position, e.status, a.from_device::text "
             "FROM project.employee e JOIN project.employee_alias a ON a.employee_id = e.id "
             "WHERE a.alias_id = :a"), {"a": ids.executor_id})).one()
    assert tuple(row) == (NAME, "техник", "pending", ids.device_id)


async def test_known_project_accepts_new_executor(async_session, known, transport) -> None:
    """Повтор того же и нового пакета, а также повтор ID внутри пакета дублей не создают."""
    executor = {"id": known.executor_id, "full_name": NAME, "role": None}
    structure = _roster(known, executor, executor)
    package_id = _uuid()

    first = await _send(async_session, transport, known, structure, package_id=package_id)
    assert first["status"] == "applied"
    assert await _totals(async_session, known.project_id) == (1, 1, 1)

    again = await _send(async_session, transport, known, structure, package_id=package_id)
    assert again["status"] == "already_applied"
    await _send(async_session, transport, known, structure)
    assert await _totals(async_session, known.project_id) == (1, 1, 1)


async def test_same_person_in_second_project(async_session, known, transport) -> None:
    """Человек из пула телефона в другом проекте — тот же исполнитель, добавлена лишь связь."""
    executor = {"id": known.executor_id, "full_name": NAME}
    await _send(async_session, transport, known, _roster(known, executor))
    second = replace(known, project_id=_uuid())
    await _send(async_session, transport, second, _roster(second, executor))
    assert await _totals(async_session, second.project_id) == (1, 1, 1)


async def test_round_trip_creates_no_duplicates(async_session, known, transport) -> None:
    await _add_employee(async_session, known.project_id, name="Петров П.П.")
    linked = await _add_employee(async_session, known.project_id)
    await _add_alias(async_session, linked, known.device_id)
    before = await _totals(async_session, known.project_id)

    rows = await _receive(async_session, transport, known.project_id, known.device_id)
    # Телефон хранит только id, ФИО и должность — их и возвращает.
    back = [{k: r[k] for k in ("id", "full_name", "role")} for r in rows.values()]
    await _send(async_session, transport, known, _roster(known, *back))

    assert await _totals(async_session, known.project_id) == before == (2, 1, 2)
    assert await _receive(async_session, transport, known.project_id, known.device_id) == rows


async def test_same_name_is_not_merged(async_session, known, transport) -> None:
    """Однофамилец с незнакомым ID — отдельный pending-исполнитель, не склейка по ФИО."""
    await _add_employee(async_session, known.project_id)
    await _send(async_session, transport, known,
                _roster(known, {"id": known.executor_id, "full_name": NAME}))
    assert await _totals(async_session, known.project_id) == (2, 1, 2)


async def test_package_keeps_desktop_decisions(async_session, known, transport) -> None:
    """ФИО с десктопа не переписывается, исключённый из проекта не возвращается."""
    employee = await _add_employee(async_session, known.project_id)
    await async_session.execute(
        text("UPDATE project.project_employee SET removed_at = now() WHERE employee_id = :e"),
        {"e": employee})
    await _send(async_session, transport, known,
                _roster(known, {"id": employee, "full_name": "Другое имя"}))
    assert await _scalar(async_session, "SELECT full_name FROM project.employee WHERE id = :e",
                         e=employee) == NAME
    assert await _receive(async_session, transport, known.project_id, known.device_id) == {}


async def test_old_package_without_executors(async_session, known, transport) -> None:
    """Старый пакет format_v1 без секции исполнителей принимается, состав не меняется."""
    await _add_employee(async_session, known.project_id)
    structure = _roster(known)
    del structure["executors"]
    await _send(async_session, transport, known, structure)
    assert await _totals(async_session, known.project_id) == (1, 0, 1)


async def test_unknown_executor_device_is_accepted(async_session, known, transport) -> None:
    """Исполнитель с телефона, который сервер ещё не видел: принят, его телефон не потерян."""
    device = _uuid()
    await _send(async_session, transport, known, _roster(known, {
        "id": known.executor_id, "full_name": NAME, "role": "техник", "device_id": device}))
    row = (await async_session.execute(
        text("SELECT e.full_name, e.position, e.added_from_device::text, a.from_device::text "
             "FROM project.employee e JOIN project.employee_alias a ON a.employee_id = e.id "
             "WHERE a.alias_id = :a"), {"a": known.executor_id})).one()
    assert tuple(row) == (NAME, "техник", device, device)


# --- десктоп: ФИО по ID из полевых данных ---------------------------------------


async def test_desktop_resolves_executors_of_saved_routes(async_session, known, transport) -> None:
    """Маршруты подписаны тем `id`, что отдал пакет (alias), или `employee.id`: оба находятся."""
    linked = await _add_employee(async_session, known.project_id)
    alias = await _add_alias(async_session, linked, known.device_id)
    plain = await _add_employee(async_session, known.project_id, name="Петров П.П.")
    rows = await _receive(async_session, transport, known.project_id, known.device_id)
    assert rows[linked]["id"] == alias
    for no, signed in enumerate((rows[linked]["id"], linked, rows[plain]["id"])):
        await async_session.execute(
            text("INSERT INTO field_data.georoute "
                 "(id, project_id, route_no, route_date, executors, last_source) "
                 "VALUES (:id, :p, :no, '2026-01-01', ARRAY[CAST(:e AS uuid)], 'phone')"),
            {"id": _uuid(), "p": known.project_id, "no": str(no), "e": signed})

    r = await _request(async_session, "GET", f"/projects/{known.project_id}/employees")
    assert r.status_code == 200, r.text
    names = {i: e["full_name"] for e in r.json() for i in (e["id"], *e["alias_ids"])}
    routes = (await async_session.execute(
        text("SELECT executors[1]::text FROM field_data.georoute WHERE project_id = :p "
             "ORDER BY route_no"), {"p": known.project_id})).scalars()
    assert [names.get(e) for e in routes] == [NAME, NAME, "Петров П.П."]


# --- параллельный приём ----------------------------------------------------------


async def test_parallel_packages_share_new_executors(pg_url, engine, ids, monkeypatch) -> None:
    """Одни и те же новые люди сразу в нескольких пакетах (два проекта, разный порядок).

    Настоящие одновременные транзакции: своё соединение и коммит у каждого запроса, поэтому
    данные за собой удаляем сами.
    """
    eng = create_async_engine(pg_url, pool_size=10)
    maker = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(app_db, "_sessionmaker", maker)
    phones = [replace(ids, device_id=_uuid()) for _ in range(8)]
    second = replace(ids, project_id=_uuid())
    people = [{"id": _uuid(), "full_name": f"Параллельный {n}"} for n in range(3)]
    async with maker.begin() as session:
        before = await _scalar(session, "SELECT count(*) FROM project.employee")
        await _seed_project(session, ids)
        await _seed_project(session, second)

    async def send(client: httpx.AsyncClient, n: int, phone: PackageIds) -> httpx.Response:
        target = replace(phone, project_id=(ids, second)[n % 2].project_id)
        structure = _roster(target, *(people if n % 4 < 2 else reversed(people)))
        manifest = _manifest(replace(target, package_id=_uuid()), counts={"executor": 3})
        return await client.post("/api/v1/sync/package", files={
            "manifest": ("manifest.json", json.dumps(manifest), "application/json"),
            "structure": ("structure.json", json.dumps(structure), "application/json"),
        })

    try:
        asgi = httpx.ASGITransport(app=create_app(), raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=asgi, base_url="http://test") as client:
            replies = await asyncio.gather(*(send(client, n, p) for n, p in enumerate(phones)))
        assert [r.status_code for r in replies] == [200] * len(phones)
        async with maker() as session:
            employees, aliases, linked = await _totals(session, ids.project_id)
            assert (employees - before, aliases, linked) == (3, 3, 3)  # без осиротевших
            assert (await _totals(session, second.project_id))[2] == 3
    finally:
        async with maker.begin() as session:
            for sql in (
                "DELETE FROM sync.project_package WHERE device_id = ANY(CAST(:d AS uuid[]))",
                "DELETE FROM project.project WHERE id = ANY(CAST(:p AS uuid[]))",
                "DELETE FROM project.employee WHERE added_from_device = ANY(CAST(:d AS uuid[]))",
                "DELETE FROM accounts.device WHERE id = ANY(CAST(:d AS uuid[]))",
            ):
                params = {"d": [p.device_id for p in phones],
                          "p": [ids.project_id, second.project_id]}
                await session.execute(
                    text(sql), {k: v for k, v in params.items() if f":{k} " in sql})
        await eng.dispose()
