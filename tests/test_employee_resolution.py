"""Разбор исполнителей с телефона: «создать нового» / «объединить с имеющимся» (ADR-0002 §3).

Проверяем перенос ссылок и память о решении на настоящих пакетах обоих транспортов, права
старшего геолога и геолога и одновременные решения (настоящие параллельные транзакции).
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

import app.db as app_db
from app.accounts.deps import get_current_user
from app.accounts.schemas import UserDTO
from app.db import get_session
from app.main import create_app
from test_sync_executors import (  # noqa: F401 — known/ids/transport нужны pytest как фикстуры
    NAME,
    PackageIds,
    _add_alias,
    _add_employee,
    _receive,
    _roster,
    _scalar,
    _seed_device,
    _seed_project,
    _send,
    _totals,
    _uuid,
    ids,
    known,
    transport,
)


async def _seed_user(session: AsyncSession, role: str) -> UserDTO:
    user_id = await _scalar(
        session,
        "INSERT INTO accounts.user_account (login, password_hash, role_id) "
        "SELECT :l, 'x', id FROM accounts.role WHERE code = :r RETURNING id",
        l=f"{role}-{_uuid()}", r=role)
    return UserDTO(id=user_id, login=role, role_code=role, is_active=True, must_change_pw=False)


@pytest.fixture
async def senior(async_session) -> UserDTO:
    return await _seed_user(async_session, "senior_geologist")


@pytest.fixture
async def geologist(async_session) -> UserDTO:
    return await _seed_user(async_session, "geologist")


async def _call(session: AsyncSession, user: UserDTO, method: str, path: str,
                **kwargs) -> httpx.Response:
    app = create_app()

    async def _override_session():
        yield session

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_current_user] = lambda: user
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as ac:
        return await ac.request(method, path, **kwargs)


async def _merge(session, user, employee_id: str, target_id: str) -> httpx.Response:
    return await _call(session, user, "POST", f"/employees/{employee_id}/merge",
                       json={"target_id": target_id})


async def _confirm(session, user, employee_id: str) -> httpx.Response:
    return await _call(session, user, "POST", f"/employees/{employee_id}/confirm")


async def _pending(session, user, **params) -> list[dict]:
    r = await _call(session, user, "GET", "/employees/pending", params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def _arrive(session: AsyncSession, ids: PackageIds, *, transport: str = "zip",
                  alias: str | None = None, name: str = NAME) -> str:
    """Незнакомый исполнитель приходит пакетом с телефона → id pending-исполнителя."""
    alias = alias or _uuid()
    await _send(session, transport, ids, _roster(ids, {"id": alias, "full_name": name}))
    return str(await _scalar(
        session, "SELECT employee_id FROM project.employee_alias WHERE alias_id = :a", a=alias))


async def _add_pending(session: AsyncSession, project_id: str) -> str:
    employee = await _add_employee(session, project_id)
    await session.execute(
        text("UPDATE project.employee SET status = 'pending' WHERE id = :e"), {"e": employee})
    return employee


async def _links(session: AsyncSession, employee_id: str) -> dict[str, bool]:
    """Проекты исполнителя: id → действует ли связь."""
    rows = await session.execute(
        text("SELECT project_id::text, removed_at IS NULL FROM project.project_employee "
             "WHERE employee_id = :e"), {"e": employee_id})
    return {p: active for p, active in rows}


# --- решение и его память --------------------------------------------------------


async def test_merge_is_remembered(async_session, known, transport, senior) -> None:
    """После объединения и старый alias, и выданный телефону employee_id ведут к выбранному."""
    target = await _add_employee(async_session, known.project_id)
    alias = _uuid()
    source = await _arrive(async_session, known, transport=transport, alias=alias)

    r = await _merge(async_session, senior, source, target)
    assert (r.status_code, r.json()) == (200, {"employee_id": target}), r.text
    after = await _totals(async_session, known.project_id)
    assert after == (1, 2, 1)

    for old_id in (alias, source):
        await _send(async_session, transport, known,
                    _roster(known, {"id": old_id, "full_name": NAME}))
    assert await _totals(async_session, known.project_id) == after
    assert await _pending(async_session, senior) == []

    rows = await _receive(async_session, transport, known.project_id, known.device_id)
    assert list(rows) == [target]
    assert rows[target]["id"] == alias
    assert set(rows[target]["alias_ids"]) == {alias, source}


async def test_confirm_is_remembered(async_session, known, transport, senior) -> None:
    alias = _uuid()
    source = await _arrive(async_session, known, transport=transport, alias=alias)
    r = await _confirm(async_session, senior, source)
    assert (r.status_code, r.json()) == (200, {"employee_id": source}), r.text
    await _send(async_session, transport, known, _roster(known, {"id": alias, "full_name": NAME}))
    assert await _totals(async_session, known.project_id) == (1, 1, 1)
    assert await _pending(async_session, senior) == []


async def test_merge_moves_references(async_session, known, senior) -> None:
    """Проекты без дублей, учётка и вход по QR — у выбранного; полевые записи не тронуты."""
    projects = [known] + [replace(known, project_id=_uuid()) for _ in range(3)]
    for p in projects[1:]:
        await _seed_project(async_session, p)
    shared, only_source, excluded, reactivated = (p.project_id for p in projects)

    target = await _add_employee(async_session, shared)
    source = await _arrive(async_session, known)
    for project_id, employee, removed in (
        (only_source, source, False), (excluded, source, True),
        (reactivated, source, False), (reactivated, target, True),
    ):
        await async_session.execute(
            text("INSERT INTO project.project_employee (project_id, employee_id, removed_at) "
                 "VALUES (:p, :e, CASE WHEN :r THEN now() END)"),
            {"p": project_id, "e": employee, "r": removed})
    await async_session.execute(
        text("UPDATE project.employee SET user_id = :u WHERE id = :e"),
        {"u": senior.id, "e": source})
    await async_session.execute(
        text("INSERT INTO accounts.login_qr (nonce_hash, expires_at, employee_id) "
             "VALUES (:n, now(), :e)"), {"n": _uuid(), "e": source})
    route = _uuid()
    await async_session.execute(
        text("INSERT INTO field_data.georoute "
             "(id, project_id, route_no, route_date, executors, last_source) "
             "VALUES (:id, :p, '1', '2026-01-01', ARRAY[CAST(:e AS uuid)], 'phone')"),
        {"id": route, "p": shared, "e": source})

    async def field_state():
        return (await async_session.execute(
            text("SELECT to_jsonb(g), (SELECT jsonb_agg(h ORDER BY h.record_version) "
                 "FROM field_data.record_history h WHERE h.entity_id = g.id) "
                 "FROM field_data.georoute g WHERE id = :r"), {"r": route})).one()

    before = await field_state()
    r = await _merge(async_session, senior, source, target)
    assert r.status_code == 200, r.text

    assert await _links(async_session, target) == {
        shared: True, only_source: True, excluded: False, reactivated: True}
    assert await _links(async_session, source) == {}
    assert await field_state() == before
    assert str(await _scalar(async_session,
                             "SELECT employee_id FROM accounts.login_qr")) == target
    assert await _scalar(async_session, "SELECT user_id FROM project.employee WHERE id = :e",
                         e=target) == senior.id

    # Запись, подписанная прежним id, читается как выбранный исполнитель.
    listed = (await _call(async_session, senior, "GET", f"/projects/{shared}/employees")).json()
    assert [e["id"] for e in listed if source in e["alias_ids"]] == [target]
    routes = await _call(async_session, _as_role(senior, "geologist"), "GET",
                         f"/field-data/projects/{shared}/georoutes")
    assert [x["id"] for x in routes.json()] == [route]

    event = (await async_session.execute(
        text("SELECT user_id, old_value, new_value FROM platform.audit_event "
             "WHERE event_type = 'employee_merged' AND entity_id = :e"), {"e": source})).one()
    assert event.user_id == senior.id
    assert event.old_value["full_name"] == NAME
    assert set(event.old_value["project_ids"]) == {p.project_id for p in projects}
    assert event.new_value == {"employee_id": target}


def _as_role(user: UserDTO, role: str) -> UserDTO:
    return user.model_copy(update={"role_code": role})


async def test_pending_list_suggests_same_name(async_session, known, senior) -> None:
    same = await _add_employee(async_session, known.project_id, name="иванов  и и")
    await _add_employee(async_session, known.project_id, name="Петров П.П.")
    source = await _arrive(async_session, known)
    other = replace(known, project_id=_uuid())
    await _seed_project(async_session, other)

    (row,) = await _pending(async_session, senior, project_id=known.project_id)
    assert (row["id"], row["same_name_ids"]) == (source, [same])
    assert [p["id"] for p in row["projects"]] == [known.project_id]
    assert (row["can_confirm"], row["can_merge"], row["reason"]) == (True, True, None)
    assert await _pending(async_session, senior, project_id=other.project_id) == []


# --- недопустимые и повторные решения ----------------------------------------------


async def test_bad_decisions_change_nothing(async_session, known, senior) -> None:
    target = await _add_employee(async_session, known.project_id)
    source = await _arrive(async_session, known)
    other_pending = await _arrive(async_session, known, name="Сидоров С.С.")
    before = await _totals(async_session, known.project_id)

    for employee, to, expected in (
        (source, source, (422, "same_employee")),
        (source, _uuid(), (404, "target_not_found")),
        (source, other_pending, (409, "target_pending")),
        (_uuid(), target, (404, "employee_not_found")),
        (target, source, (409, "already_resolved")),
    ):
        r = await _merge(async_session, senior, employee, to)
        assert (r.status_code, r.json()["detail"]["code"]) == expected
        assert r.json()["detail"]["message"]
    assert (await _confirm(async_session, senior, _uuid())).status_code == 404
    assert await _totals(async_session, known.project_id) == before


async def test_second_decision_is_rejected(async_session, known, senior) -> None:
    target = await _add_employee(async_session, known.project_id)
    merged = await _arrive(async_session, known)
    confirmed = await _arrive(async_session, known, name="Сидоров С.С.")
    assert (await _merge(async_session, senior, merged, target)).status_code == 200
    assert (await _confirm(async_session, senior, confirmed)).status_code == 200
    for employee in (merged, confirmed):
        for r in (await _merge(async_session, senior, employee, target),
                  await _confirm(async_session, senior, employee)):
            assert (r.status_code, r.json()["detail"]["code"]) == (409, "already_resolved")


async def test_two_accounts_are_not_lost(async_session, known, senior, geologist) -> None:
    target = await _add_employee(async_session, known.project_id)
    source = await _arrive(async_session, known)
    for user, employee in ((senior, target), (geologist, source)):
        await async_session.execute(
            text("UPDATE project.employee SET user_id = :u WHERE id = :e"),
            {"u": user.id, "e": employee})
    r = await _merge(async_session, senior, source, target)
    assert (r.status_code, r.json()["detail"]["code"]) == (409, "user_conflict")


# --- права -------------------------------------------------------------------------


async def test_geologist_without_known_device_is_refused(async_session, known, geologist) -> None:
    """Данные, которые телефон сообщает о себе сам, владельца устройства не доказывают."""
    target = await _add_employee(async_session, known.project_id)
    await async_session.execute(
        text("UPDATE project.employee SET user_id = :u, added_from_device = :d WHERE id = :e"),
        {"u": geologist.id, "d": known.device_id, "e": target})
    await _add_alias(async_session, target, known.device_id)
    source = await _arrive(async_session, known)

    (row,) = await _pending(async_session, geologist)
    assert (row["id"], row["can_confirm"], row["can_merge"]) == (source, False, False)
    assert "старшим геологом" in row["reason"]
    for r in (await _merge(async_session, geologist, source, target),
              await _confirm(async_session, geologist, source)):
        assert (r.status_code, r.json()["detail"]["code"]) == (403, "resolve_forbidden")
    assert len(await _pending(async_session, geologist)) == 1


@pytest.fixture
async def own_phone(async_session, known, geologist) -> PackageIds:
    """Телефон, закреплённый за геологом. Токена нет, как у всех телефонов до входа по QR."""
    await async_session.execute(
        text("UPDATE accounts.device SET user_id = :u, token_hash = NULL WHERE id = :d"),
        {"u": geologist.id, "d": known.device_id})
    return known


async def test_geologist_resolves_people_of_own_phone(async_session, own_phone, geologist) -> None:
    target = await _add_employee(async_session, own_phone.project_id)
    merged = await _arrive(async_session, own_phone)
    confirmed = await _arrive(async_session, own_phone, name="Сидоров С.С.")
    rows = await _pending(async_session, geologist)
    assert [(r["can_confirm"], r["can_merge"], r["reason"]) for r in rows] == [
        (True, True, None)] * 2
    assert (await _merge(async_session, geologist, merged, target)).status_code == 200
    assert (await _confirm(async_session, geologist, confirmed)).status_code == 200


@pytest.mark.parametrize("who", ["source", "target"])
@pytest.mark.parametrize("excluded", [False, True])
async def test_geologist_refused_for_foreign_project(
    async_session, own_phone, geologist, senior, who, excluded
) -> None:
    """Любой из двоих есть (или был) в проекте не с этого телефона → решает старший."""
    foreign = replace(own_phone, project_id=_uuid())
    await _seed_project(async_session, foreign)
    target = await _add_employee(async_session, own_phone.project_id)
    source = await _arrive(async_session, own_phone)
    await async_session.execute(
        text("INSERT INTO project.project_employee (project_id, employee_id, removed_at) "
             "VALUES (:p, :e, CASE WHEN :x THEN now() END)"),
        {"p": foreign.project_id, "e": {"source": source, "target": target}[who], "x": excluded})

    assert (await _merge(async_session, geologist, source, target)).status_code == 403
    if who == "source":
        assert (await _confirm(async_session, geologist, source)).status_code == 403
        (row,) = await _pending(async_session, geologist)
        assert row["can_merge"] is False and row["reason"]
        assert foreign.project_id not in {p["id"] for p in row["projects"]}
    assert (await _merge(async_session, senior, source, target)).status_code == 200


async def test_geologist_refused_for_person_without_projects(
    async_session, own_phone, geologist
) -> None:
    target = await _add_employee(async_session, own_phone.project_id)
    await async_session.execute(
        text("DELETE FROM project.project_employee WHERE employee_id = :e"), {"e": target})
    source = await _arrive(async_session, own_phone)
    assert (await _merge(async_session, geologist, source, target)).status_code == 403


# --- добавление в проект не даёт права на объединение ---------------------------------


async def _add(session, user, project_id: str, **body) -> httpx.Response:
    return await _call(session, user, "POST", f"/projects/{project_id}/employees", json=body)


def _assert_add_forbidden(r: httpx.Response) -> None:
    assert (r.status_code, r.json()["detail"]["code"]) == (403, "add_forbidden"), r.text
    assert "старший геолог" in r.json()["detail"]["message"]


@pytest.mark.parametrize("where", ["nowhere", "foreign", "both", "excluded_here"])
async def test_geologist_cannot_gain_merge_right_by_adding(
    async_session, own_phone, geologist, senior, where
) -> None:
    """Чужого исполнителя геолог в свой проект не добавит, и объединение остаётся закрытым."""
    foreign = replace(own_phone, project_id=_uuid())
    await _seed_project(async_session, foreign)
    source = await _arrive(async_session, own_phone)
    target = await _add_employee(async_session, foreign.project_id)
    if where == "nowhere":
        await async_session.execute(
            text("DELETE FROM project.project_employee WHERE employee_id = :e"), {"e": target})
    elif where != "foreign":
        await async_session.execute(
            text("INSERT INTO project.project_employee (project_id, employee_id, removed_at) "
                 "VALUES (:p, :e, CASE WHEN :x THEN now() END)"),
            {"p": own_phone.project_id, "e": target, "x": where == "excluded_here"})
    before = await _links(async_session, target)

    _assert_add_forbidden(
        await _add(async_session, geologist, own_phone.project_id, employee_id=target))
    assert await _links(async_session, target) == before
    assert (await _merge(async_session, geologist, source, target)).status_code == 403

    r = await _add(async_session, senior, own_phone.project_id, employee_id=target)
    assert (r.status_code, r.json()["employee_id"]) == (201, target), r.text
    assert (await _links(async_session, target))[own_phone.project_id] is True


async def test_geologist_adds_people_of_own_phone(async_session, own_phone, geologist) -> None:
    """Исполнитель целиком из проектов своих телефонов: в другой такой проект и обратно."""
    second = replace(own_phone, project_id=_uuid())
    await _seed_project(async_session, second)
    await _arrive(async_session, own_phone)
    await _arrive(async_session, second, name="Сидоров С.С.")
    person = await _add_employee(async_session, own_phone.project_id)
    await async_session.execute(
        text("UPDATE project.project_employee SET removed_at = now() WHERE employee_id = :e"),
        {"e": person})
    for project_id in (second.project_id, own_phone.project_id):
        r = await _add(async_session, geologist, project_id, employee_id=person)
        assert (r.status_code, r.json()["employee_id"]) == (201, person), r.text
    assert await _links(async_session, person) == {
        own_phone.project_id: True, second.project_id: True}
    r = await _add(async_session, geologist, second.project_id, employee_id=_uuid())
    assert (r.status_code, r.json()["detail"]["code"]) == (404, "employee_not_found")


async def test_geologist_adds_only_to_available_projects(
    async_session, own_phone, geologist
) -> None:
    """Нового — в проект своего телефона или своего исполнителя; в чужой — никого."""
    listed, foreign = (replace(own_phone, project_id=_uuid()) for _ in range(2))
    for p in (listed, foreign):
        await _seed_project(async_session, p)
    await _arrive(async_session, own_phone)
    person = await _add_employee(async_session, own_phone.project_id)
    me = await _add_employee(async_session, listed.project_id)
    await async_session.execute(
        text("UPDATE project.employee SET user_id = :u WHERE id = :e"),
        {"u": geologist.id, "e": me})

    for project_id in (own_phone.project_id, listed.project_id):
        r = await _add(async_session, geologist, project_id, full_name="Новый Н.Н.")
        assert r.status_code == 201, r.text
        assert await _links(async_session, r.json()["employee_id"]) == {project_id: True}
    for body in ({"full_name": "Новый Н.Н."}, {"employee_id": person}):
        _assert_add_forbidden(await _add(async_session, geologist, foreign.project_id, **body))
    assert await _links(async_session, person) == {own_phone.project_id: True}


async def test_geologist_creates_new_person_in_project(
    async_session, own_phone, geologist
) -> None:
    """Новый — одним запросом, даже при тёзке без проектов; на самого тёзку прав не прибавилось."""
    source = await _arrive(async_session, own_phone)
    r = await _call(async_session, geologist, "POST", "/employees", json={"full_name": NAME})
    namesake = r.json()["employee_id"]

    r = await _add(async_session, geologist, own_phone.project_id,
                   full_name=NAME, position="техник")
    assert r.status_code == 201, r.text
    created = r.json()["employee_id"]
    assert created != namesake
    for path in (f"/projects/{own_phone.project_id}/employees", "/employees"):
        people = (await _call(async_session, geologist, "GET", path)).json()
        assert [(e["full_name"], e["position"], e["status"]) for e in people
                if e["id"] == created] == [(NAME, "техник", "confirmed")]

    _assert_add_forbidden(
        await _add(async_session, geologist, own_phone.project_id, employee_id=namesake))
    assert await _links(async_session, namesake) == {}
    assert (await _merge(async_session, geologist, source, namesake)).status_code == 403
    assert (await _merge(async_session, geologist, source, created)).status_code == 200


@pytest.mark.parametrize("change", ["revoked_at = now()", "user_id = NULL"])
async def test_untrusted_phone_gives_no_rights(async_session, own_phone, geologist, change) -> None:
    """Отозванный телефон и телефон без владельца прав не дают."""
    source = await _arrive(async_session, own_phone)
    await async_session.execute(
        text(f"UPDATE accounts.device SET {change} WHERE id = :d"), {"d": own_phone.device_id})
    assert (await _confirm(async_session, geologist, source)).status_code == 403


async def test_own_scope_does_not_depend_on_migration_0007(
    async_session, known, geologist, senior
) -> None:
    """До 0007 у геолога в БД `all`: решать по любым исполнителям он всё равно не может."""
    await async_session.execute(
        text("UPDATE accounts.access_rule ar SET scope = 'all' FROM accounts.role r "
             "WHERE r.id = ar.role_id AND r.code = 'geologist'"))
    target = await _add_employee(async_session, known.project_id)
    source = await _arrive(async_session, known)
    (row,) = await _pending(async_session, geologist)
    assert (row["can_confirm"], row["can_merge"]) == (False, False)
    assert (await _confirm(async_session, geologist, source)).status_code == 403
    assert (await _merge(async_session, geologist, source, target)).status_code == 403
    assert (await _merge(async_session, senior, source, target)).status_code == 200


async def test_registry_shows_only_available_projects(
    async_session, own_phone, geologist, senior
) -> None:
    """Тёзок различают по проектам; о проекте не со своего телефона геолог не узнаёт."""
    foreign = replace(own_phone, project_id=_uuid())
    await _seed_project(async_session, foreign)
    here = await _add_employee(async_session, own_phone.project_id)
    there = await _add_employee(async_session, foreign.project_id)
    arrived = await _arrive(async_session, own_phone)     # привязывает проект к телефону

    async def shown(user: UserDTO) -> dict[str, list[str]]:
        r = await _call(async_session, user, "GET", "/employees")
        assert r.status_code == 200, r.text
        return {e["id"]: [p["id"] for p in e["projects"]] for e in r.json()}

    own = {here: [own_phone.project_id], arrived: [own_phone.project_id]}
    assert await shown(senior) == {**own, there: [foreign.project_id]}
    assert await shown(geologist) == {**own, there: []}


async def test_chain_of_merges_keeps_every_old_id(
    async_session, known, transport, senior
) -> None:
    """A и B → C, затем C → D: любой прежний ID ведёт к D напрямую, дублей нет."""
    middle = await _add_employee(async_session, known.project_id, name="Средний С.С.")
    final = await _add_employee(async_session, known.project_id, name="Итоговый И.И.")
    old_ids = {middle}
    for name in ("Первый П.П.", "Второй В.В."):
        alias = _uuid()
        source = await _arrive(async_session, known, transport=transport, alias=alias, name=name)
        assert (await _merge(async_session, senior, source, middle)).status_code == 200
        old_ids |= {alias, source}
    # Объединять можно только ждущего решения — возвращаем C в это состояние.
    await async_session.execute(
        text("UPDATE project.employee SET status = 'pending' WHERE id = :e"), {"e": middle})
    async_session.expire_all()
    assert (await _merge(async_session, senior, middle, final)).status_code == 200

    after = await _totals(async_session, known.project_id)
    assert after == (1, len(old_ids), 1)
    await _send(async_session, transport, known,
                _roster(known, *({"id": i, "full_name": NAME} for i in old_ids)))
    assert await _totals(async_session, known.project_id) == after
    rows = await _receive(async_session, transport, known.project_id, known.device_id)
    assert list(rows) == [final]
    assert set(rows[final]["alias_ids"]) == old_ids


# --- одновременные решения ------------------------------------------------------------


async def test_parallel_decisions_and_import(pg_url, engine, ids, monkeypatch) -> None:
    """Два объединения с разными людьми, подтверждение, приём того же человека пакетом и
    добавление его в проект — разом: принято одно решение, остальным понятный отказ."""
    eng = create_async_engine(pg_url, pool_size=12)
    maker = async_sessionmaker(eng, expire_on_commit=False)
    monkeypatch.setattr(app_db, "_sessionmaker", maker)
    second = replace(ids, project_id=_uuid())
    alias, employees = _uuid(), []
    async with maker.begin() as session:
        senior = await _seed_user(session, "senior_geologist")
        await _seed_device(session, ids)
        await _seed_project(session, ids)
        await _seed_project(session, second)
        targets = [await _add_employee(session, ids.project_id) for _ in range(2)]
        source = await _add_pending(session, ids.project_id)
        employees += [*targets, source]
        await session.execute(
            text("INSERT INTO project.employee_alias (alias_id, employee_id, alias_name) "
                 "VALUES (:a, :e, 'x')"), {"a": alias, "e": source})

    app = create_app()
    app.dependency_overrides[get_current_user] = lambda: senior

    def package(executor_id: str) -> dict:
        manifest = {"package_id": _uuid(), "format_version": "1", "direction": "import",
                    "project_id": second.project_id, "device_id": ids.device_id,
                    "counts": {"executor": 1}, "requires_files": []}
        structure = _roster(second, {"id": executor_id, "full_name": NAME})
        return {"manifest": ("m.json", json.dumps(manifest), "application/json"),
                "structure": ("s.json", json.dumps(structure), "application/json")}

    try:
        asgi = httpx.ASGITransport(app=app, raise_app_exceptions=False)
        async with httpx.AsyncClient(transport=asgi, base_url="http://test") as client:
            replies = await asyncio.gather(
                client.post(f"/employees/{source}/merge", json={"target_id": targets[0]}),
                client.post(f"/employees/{source}/merge", json={"target_id": targets[1]}),
                client.post(f"/employees/{source}/confirm"),
                client.post("/api/v1/sync/package", files=package(alias)),
                client.post("/api/v1/sync/package", files=package(source)),
                client.post(f"/projects/{second.project_id}/employees",
                            json={"employee_id": source}),
            )
        codes = [r.status_code for r in replies]
        assert sorted(codes[:3]) == [200, 409, 409], [r.text for r in replies]
        assert codes[3:5] == [200, 200]
        assert codes[5] in (201, 404)
        winner = next(r for r in replies[:3] if r.status_code == 200).json()["employee_id"]
        async with maker() as session:
            assert str(await _scalar(
                session, "SELECT employee_id FROM project.employee_alias WHERE alias_id = :a",
                a=alias)) == winner
            assert await _links(session, winner) == {ids.project_id: True, second.project_id: True}
            assert await _scalar(session, "SELECT count(*) FROM project.employee "
                                          "WHERE status = 'pending'") == 0
    finally:
        async with maker.begin() as session:
            for sql, value in (
                ("DELETE FROM platform.audit_event WHERE user_id = ANY(CAST(:v AS uuid[]))",
                 [str(senior.id)]),
                ("DELETE FROM project.project WHERE id = ANY(CAST(:v AS uuid[]))",
                 [ids.project_id, second.project_id]),
                ("DELETE FROM project.employee WHERE id = ANY(CAST(:v AS uuid[])) "
                 "OR added_from_device = '" + ids.device_id + "'", employees),
                ("DELETE FROM accounts.device WHERE id = ANY(CAST(:v AS uuid[]))",
                 [ids.device_id]),
                ("DELETE FROM accounts.user_account WHERE id = ANY(CAST(:v AS uuid[]))",
                 [str(senior.id)]),
            ):
                await session.execute(text(sql), {"v": value})
        await eng.dispose()
