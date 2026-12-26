"""Поведенческие тесты правки полевых данных на десктопе (app/field_data/*).

Сквозной путь через роутер → сервисы → БД на засеянной (откатываемой) транзакции:
обработчик делит её с seed через `dependency_overrides[get_session]` + ASGITransport
(как push/pull). Auth и роль подменяются `get_current_user`. Роли/права берутся из
посева схемы (миграция 0001): `geologist` (область own) и `senior_geologist` (all).

Покрываем: просмотр своих/всех карточек, правку с ростом record_version и записью в
историю, пересчёт статуса по форме, обязательность причины при not_sampled, перенос
точки (fact_source='map'); правку маршрута только в processing и переходы статусов;
приём медиа, дедуп по sha256, статус передачи и подпись.
"""

from __future__ import annotations

import json
import uuid

import httpx
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.deps import get_current_user
from app.accounts.schemas import UserDTO
from app.db import get_session
from app.main import create_app


def _uuid() -> str:
    return str(uuid.uuid4())


def _user(role_code: str, uid: str | None = None) -> UserDTO:
    return UserDTO(
        id=uuid.UUID(uid) if uid else uuid.uuid4(),
        login="geo", role_code=role_code, is_active=True, must_change_pw=False,
    )


def _client(async_session: AsyncSession, user: UserDTO):
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_current_user] = lambda: user
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


# --- seed ---------------------------------------------------------------------


async def _seed_project(session: AsyncSession, *, fields: list[dict], sampled_required: list[str]):
    """Проект + форма (sampling_point) + цепочка planning до planned_point. Возвращает id."""
    pid, fid, cid, gid, prof, ppid = (_uuid() for _ in range(6))
    await session.execute(
        text(
            "INSERT INTO project.project (id, name, mode, site_name, timezone, utm_zone, created_on) "
            "VALUES (:id, 'proj', 'geological', 'site', 'UTC', 37, 'desktop')"
        ),
        {"id": pid},
    )
    await session.execute(
        text(
            "INSERT INTO project.form_definition (id, project_id, scope, version_no, fields, sampled_rule) "
            "VALUES (:id, :pid, 'sampling_point', 1, CAST(:f AS jsonb), CAST(:sr AS jsonb))"
        ),
        {"id": fid, "pid": pid, "f": json.dumps(fields),
         "sr": json.dumps({"required": sampled_required})},
    )
    await session.execute(
        text(
            "INSERT INTO planning.contour (id, project_id, geom, source) VALUES "
            "(:id, :pid, ST_SetSRID(ST_GeomFromText("
            "'MULTIPOLYGON(((60 55,60 56,61 56,61 55,60 55)))'), 4326), 'GPX')"
        ),
        {"id": cid, "pid": pid},
    )
    await session.execute(
        text(
            "INSERT INTO planning.grid (id, project_id, contour_id, profile_step_m, picket_step_m, "
            "azimuth_deg, start_point, algorithm_version) "
            "VALUES (:id, :pid, :cid, 10, 10, 0, ST_SetSRID(ST_MakePoint(60,55),4326), 'v1')"
        ),
        {"id": gid, "pid": pid, "cid": cid},
    )
    await session.execute(
        text(
            "INSERT INTO planning.profile (id, project_id, grid_id, profile_no, name) "
            "VALUES (:id, :pid, :gid, 1, 'prof')"
        ),
        {"id": prof, "pid": pid, "gid": gid},
    )
    await session.execute(
        text(
            "INSERT INTO planning.planned_point (id, profile_id, project_id, name, profile_no, "
            "picket_no, origin, geom) "
            "VALUES (:id, :prof, :pid, 'UCH-1-1', 1, 1, 'grid', ST_SetSRID(ST_MakePoint(60,55),4326))"
        ),
        {"id": ppid, "prof": prof, "pid": pid},
    )
    return {"project_id": pid, "form_id": fid, "planned_point_id": ppid}


async def _seed_record(session, ids, *, values: dict, executors: list[str], sample_no: int = 1,
                       status: str = "in_progress", version: int = 1) -> str:
    rid = _uuid()
    await session.execute(
        text(
            "INSERT INTO field_data.sampling_record "
            "(id, project_id, planned_point_id, sample_no, form_definition_id, status, values, "
            " executors, documented_at, last_source, record_version) "
            "VALUES (:id, :pid, :ppid, :sn, :fid, :st, CAST(:v AS jsonb), CAST(:ex AS uuid[]), "
            " now(), 'phone', :ver)"
        ),
        {"id": rid, "pid": ids["project_id"], "ppid": ids["planned_point_id"], "sn": sample_no,
         "fid": ids["form_id"], "st": status, "v": json.dumps(values),
         "ex": executors, "ver": version},
    )
    return rid


async def _seed_employee(session, pid: str, user_id: str) -> str:
    """Исполнитель, связанный с веб-пользователем (для области own)."""
    emp = _uuid()
    # employee.user_id → accounts.user_account (FK) — заводим учётку геолога.
    await session.execute(
        text(
            "INSERT INTO accounts.user_account (id, login, password_hash, role_id) "
            "SELECT :uid, :login, 'x', r.id FROM accounts.role r WHERE r.code='geologist'"
        ),
        {"uid": user_id, "login": f"geo-{user_id[:8]}"},
    )
    await session.execute(
        text("INSERT INTO project.employee (id, full_name, user_id) VALUES (:id, 'Геолог', :uid)"),
        {"id": emp, "uid": user_id},
    )
    await session.execute(
        text("INSERT INTO project.project_employee (project_id, employee_id) VALUES (:pid, :eid)"),
        {"pid": pid, "eid": emp},
    )
    return emp


_NUMBER_FORM = [{"id": "depth", "name": "Глубина", "type": "number", "required": True, "order": 1}]


# --- карточки: правка, статус, причина неотбора, перенос ----------------------


async def test_senior_edit_bumps_version_and_history(async_session) -> None:
    """Старший геолог правит карточку → record_version растёт, снимок уходит в историю."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=["depth"])
    rid = await _seed_record(async_session, ids, values={}, executors=[], version=1)
    await async_session.flush()

    user = _user("senior_geologist")
    async with _client(async_session, user) as ac:
        r = await ac.patch(f"/field-data/records/{rid}", json={"values": {"depth": 2.5}})

    assert r.status_code == 200, r.text
    assert r.json()["status"] == "sampled"          # sampled_rule выполнен
    row = (await async_session.execute(
        text("SELECT record_version, last_source FROM field_data.sampling_record WHERE id=:i"),
        {"i": rid})).first()
    assert row[0] == 2 and row[1] == "desktop"
    hist = (await async_session.execute(
        text("SELECT count(*), max(user_id::text) FROM field_data.record_history "
             "WHERE entity='sampling_record' AND entity_id=:i"), {"i": rid})).first()
    assert hist[0] >= 1
    assert hist[1] == str(user.id)                  # автор правки записан триггером


async def test_edit_validation_error_422(async_session) -> None:
    """Обязательное поле не заполнено (и статус не not_sampled) → 422 card_invalid."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=["depth"])
    rid = await _seed_record(async_session, ids, values={"depth": 1}, executors=[])
    await async_session.flush()

    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.patch(f"/field-data/records/{rid}", json={"values": {}})

    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "card_invalid"
    assert detail["errors"][0]["field"] == "depth"
    assert detail["errors"][0]["code"] == "required"


async def test_not_sampled_requires_reason(async_session) -> None:
    """Статус not_sampled: без причины → 422, с причиной → статус и причина сохранены."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=["depth"])
    rid = await _seed_record(async_session, ids, values={}, executors=[])
    await async_session.flush()

    async with _client(async_session, _user("senior_geologist")) as ac:
        bad = await ac.patch(f"/field-data/records/{rid}", json={"status": "not_sampled"})
        assert bad.status_code == 422, bad.text
        assert bad.json()["detail"]["errors"][0]["code"] == "required"

        ok = await ac.patch(f"/field-data/records/{rid}",
                            json={"status": "not_sampled", "not_sampled_reason": "скальный выход"})
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "not_sampled"
    assert ok.json()["not_sampled_reason"] == "скальный выход"


async def test_move_point_sets_map_source(async_session) -> None:
    """Перенос точки: geom_fact обновлён, fact_source='map', версия выросла."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=[])
    rid = await _seed_record(async_session, ids, values={}, executors=[])
    await async_session.flush()

    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.post(f"/field-data/records/{rid}/move", json={"lon": 60.5, "lat": 55.5})

    assert r.status_code == 200, r.text
    assert r.json()["lon"] == 60.5 and r.json()["lat"] == 55.5
    row = (await async_session.execute(
        text("SELECT fact_source, record_version FROM field_data.sampling_record WHERE id=:i"),
        {"i": rid})).first()
    assert row[0] == "map" and row[1] == 2


# --- область видимости: геолог видит только свои -------------------------------


async def test_geologist_sees_only_own(async_session) -> None:
    """Геолог (область own): список — только свои карточки; чужая по id → 403."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=[])
    uid = _uuid()
    emp = await _seed_employee(async_session, ids["project_id"], uid)
    mine = await _seed_record(async_session, ids, values={}, executors=[emp], sample_no=1)
    other = await _seed_record(async_session, ids, values={}, executors=[], sample_no=2)
    await async_session.flush()

    async with _client(async_session, _user("geologist", uid)) as ac:
        lst = await ac.get(f"/field-data/projects/{ids['project_id']}/records")
        assert lst.status_code == 200, lst.text
        got = {row["id"] for row in lst.json()}
        assert got == {mine}

        forbidden = await ac.get(f"/field-data/records/{other}")
        assert forbidden.status_code == 403, forbidden.text
        assert forbidden.json()["detail"]["code"] == "not_own_record"


# --- геомаршруты: правка только в processing, переходы статусов ----------------


async def _seed_route(session, pid: str, *, route_no: str = "M-1",
                      status: str = "processing", executors=None) -> str:
    rid = _uuid()
    await session.execute(
        text(
            "INSERT INTO field_data.georoute (id, project_id, executors, route_no, route_date, status) "
            "VALUES (:id, :pid, CAST(:ex AS uuid[]), :rno, '2026-01-01', :st)"
        ),
        {"id": rid, "pid": pid, "ex": executors or [], "rno": route_no, "st": status},
    )
    return rid


async def test_route_edit_only_in_processing(async_session) -> None:
    """Правка маршрута: в processing — ок (версия растёт); в moderation — 409."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=[])
    proc = await _seed_route(async_session, ids["project_id"], route_no="M-1", status="processing")
    mod = await _seed_route(async_session, ids["project_id"], route_no="M-2", status="moderation")
    await async_session.flush()

    async with _client(async_session, _user("senior_geologist")) as ac:
        ok = await ac.patch(f"/field-data/georoutes/{proc}", json={"weather": "ясно"})
        assert ok.status_code == 200, ok.text
        assert ok.json()["weather"] == "ясно"
        assert ok.json()["record_version"] == 2

        blocked = await ac.patch(f"/field-data/georoutes/{mod}", json={"weather": "дождь"})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "route_not_editable"


async def test_route_transitions(async_session) -> None:
    """processing →submit→ moderation →close→ closed; недопустимый переход → 409."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=[])
    rid = await _seed_route(async_session, ids["project_id"], status="processing")
    await async_session.flush()

    async with _client(async_session, _user("senior_geologist")) as ac:
        submit = await ac.post(f"/field-data/georoutes/{rid}/transition", json={"action": "submit"})
        assert submit.status_code == 200, submit.text
        assert submit.json()["status"] == "moderation"

        # из moderation нельзя снова submit
        bad = await ac.post(f"/field-data/georoutes/{rid}/transition", json={"action": "submit"})
        assert bad.status_code == 409
        assert bad.json()["detail"]["code"] == "invalid_transition"

        close = await ac.post(f"/field-data/georoutes/{rid}/transition", json={"action": "close"})
        assert close.status_code == 200
        assert close.json()["status"] == "closed"


# --- медиа: правка подписи на десктопе ----------------------------------------
#
# Приём медиа (метаданные + байты) идёт через sync (см. test_sync_endpoints), поэтому
# здесь сеем уже принятую запись напрямую в БД и проверяем десктоп-правку подписи —
# единственную оставшуюся ручку /field-data/media.


async def _seed_media(session, ids, rec: str, *, caption: str | None = None) -> str:
    """Уже принятая (через sync) запись медиа: байты адресуются по sha256, upload=complete."""
    mid = _uuid()
    sha = "ab" * 32
    await session.execute(
        text(
            "INSERT INTO field_data.media "
            "(id, project_id, sampling_record_id, kind, seq_no, file_name, sha256, "
            " size_bytes, storage_path, upload, caption) "
            "VALUES (:id, :pid, :rec, 'photo', 1, 'IMG_001.jpg', :sha, 2048, "
            " :path, 'complete', :cap)"
        ),
        {"id": mid, "pid": ids["project_id"], "rec": rec, "sha": sha,
         "path": f"files/{sha}", "cap": caption},
    )
    return mid


async def test_media_caption_edit(async_session) -> None:
    """Десктоп правит подпись у уже принятой (через sync) записи медиа."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=[])
    rec = await _seed_record(async_session, ids, values={}, executors=[])
    mid = await _seed_media(async_session, ids, rec, caption=None)
    await async_session.flush()

    async with _client(async_session, _user("senior_geologist")) as ac:
        cap = await ac.patch(f"/field-data/media/{mid}/caption", json={"caption": "обнажение"})

    assert cap.status_code == 200, cap.text
    assert cap.json()["caption"] == "обнажение"
    stored = (await async_session.execute(
        text("SELECT caption FROM field_data.media WHERE id=:i"), {"i": mid})).scalar_one()
    assert stored == "обнажение"


async def test_media_caption_unknown_404(async_session) -> None:
    """Подпись для несуществующего медиа → 404 media_not_found."""
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.patch(f"/field-data/media/{_uuid()}/caption", json={"caption": "x"})
    assert r.status_code == 404, r.text
    assert r.json()["detail"]["code"] == "media_not_found"


# --- редактирование структуры проекта (демо-сценарии фронта) ------------------


async def test_edit_project_header(async_session) -> None:
    """PATCH /projects/{id}: переименование проекта (name/site_name) с записью в БД."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=[])
    await async_session.flush()
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.patch(f"/projects/{ids['project_id']}",
                           json={"name": "Участок (ред.)", "site_name": "Лагерь (ред.)"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "Участок (ред.)"
    row = (await async_session.execute(
        text("SELECT name, site_name FROM project.project WHERE id=:i"),
        {"i": ids["project_id"]})).one()
    assert (row.name, row.site_name) == ("Участок (ред.)", "Лагерь (ред.)")


async def test_edit_project_unknown_404(async_session) -> None:
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.patch(f"/projects/{_uuid()}", json={"name": "x"})
    assert r.status_code == 404, r.text
    assert r.json()["detail"]["code"] == "project_not_found"


async def test_edit_planned_point(async_session) -> None:
    """PATCH /planning/planned-points/{id}: переименование проектной точки."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=[])
    await async_session.flush()
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.patch(f"/planning/planned-points/{ids['planned_point_id']}",
                           json={"name": "ПК-ред"})
    assert r.status_code == 200, r.text
    assert r.json()["name"] == "ПК-ред"
    name = (await async_session.execute(
        text("SELECT name FROM planning.planned_point WHERE id=:i"),
        {"i": ids["planned_point_id"]})).scalar_one()
    assert name == "ПК-ред"


async def test_edit_planned_point_unknown_404(async_session) -> None:
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.patch(f"/planning/planned-points/{_uuid()}", json={"name": "x"})
    assert r.status_code == 404, r.text
    assert r.json()["detail"]["code"] == "planned_point_not_found"


async def test_card_form_maps_field_labels(async_session) -> None:
    """GET /projects/{id}/card-form отдаёт поля формы (id → name/type) для подписи значений."""
    ids = await _seed_project(
        async_session,
        fields=[
            {"id": "depth", "name": "Глубина", "type": "number", "order": 0},
            {"id": "litho", "name": "Литология", "type": "list",
             "options": ["Гранит", "Базальт"], "order": 1},
        ],
        sampled_required=[],
    )
    await async_session.flush()
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.get(f"/projects/{ids['project_id']}/card-form")
    assert r.status_code == 200, r.text
    fields = r.json()
    assert [(f["id"], f["name"], f["type"]) for f in fields] == [
        ("depth", "Глубина", "number"),
        ("litho", "Литология", "list"),
    ]
    assert fields[1]["options"] == ["Гранит", "Базальт"]


async def test_record_history_who_and_changed_fields(async_session) -> None:
    """История карточки: версии свежими сверху, автор правки с десктопа (логин) и что изменил;
    создание — первая версия без изменённых полей, источник phone."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=["depth"])
    rid = await _seed_record(async_session, ids, values={}, executors=[], version=1)
    uid = _uuid()
    await async_session.execute(
        text(
            "INSERT INTO accounts.user_account (id, login, password_hash, role_id) "
            "SELECT :uid, 'ivanova', 'x', r.id FROM accounts.role r WHERE r.code='senior_geologist'"
        ),
        {"uid": uid},
    )
    await async_session.flush()

    async with _client(async_session, _user("senior_geologist", uid)) as ac:
        edit = await ac.patch(f"/field-data/records/{rid}", json={"values": {"depth": 2.5}})
        assert edit.status_code == 200, edit.text
        r = await ac.get(f"/field-data/records/{rid}/history")

    assert r.status_code == 200, r.text
    hist = r.json()
    assert [h["record_version"] for h in hist] == [2, 1]        # свежие сверху
    top, created = hist
    assert top["source"] == "desktop" and top["user_login"] == "ivanova"
    assert top["device_label"] is None
    assert top["changed_fields"] == ["depth", "status"]        # depth задан, статус стал sampled
    assert created["source"] == "phone" and created["changed_fields"] == []


async def test_record_history_respects_own_scope(async_session) -> None:
    """Геолог не видит историю чужой карточки (область own, как и чтение) → 403."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=[])
    uid = _uuid()
    await _seed_employee(async_session, ids["project_id"], uid)
    other = await _seed_record(async_session, ids, values={}, executors=[], sample_no=2)
    await async_session.flush()
    async with _client(async_session, _user("geologist", uid)) as ac:
        r = await ac.get(f"/field-data/records/{other}/history")
    assert r.status_code == 403, r.text
    assert r.json()["detail"]["code"] == "not_own_record"


async def test_move_planned_point_updates_geom(async_session) -> None:
    """PATCH с lon/lat переносит проектную точку: обновляется geom (WGS 84)."""
    ids = await _seed_project(async_session, fields=_NUMBER_FORM, sampled_required=[])
    await async_session.flush()
    async with _client(async_session, _user("senior_geologist")) as ac:
        r = await ac.patch(f"/planning/planned-points/{ids['planned_point_id']}",
                           json={"lon": 61.25, "lat": 54.75})
    assert r.status_code == 200, r.text
    x, y = (await async_session.execute(
        text("SELECT ST_X(geom), ST_Y(geom) FROM planning.planned_point WHERE id=:i"),
        {"i": ids["planned_point_id"]})).one()
    assert round(x, 5) == 61.25 and round(y, 5) == 54.75
