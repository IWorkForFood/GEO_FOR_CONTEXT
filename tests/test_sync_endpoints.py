"""Контрактные («моковые») тесты эндпоинтов sync (ADR-0002, ADR-0003).

БД не нужна: обработчики v1 пока возвращают 501 (логика — `# TODO next pass`),
поэтому проверяем КОНТРАКТ, а не поведение:
  * маршруты существуют и видны в OpenAPI;
  * валидный вход доходит до заглушки (501) — значит роутинг и схемы прошли;
  * кривой вход отсекается схемой до заглушки (422).
Единственный реализованный эндпоинт — `GET /api/version`.

Когда появится доменная логика (`sync/services.py`), 501-проверки заменяются на
проверки реального поведения, а 422-проверки остаются как есть.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import uuid

import httpx
from fastapi.testclient import TestClient

from app.db import get_session
from app.main import create_app

import pytest

import hashlib

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


# Фикстуры БД (pg_url / engine / db / async_session) — в tests/conftest.py (общие
# для поведенческих тестов push / pull / package).

# ==== тестовый клиент ====

from app.sync.blobs import InMemoryBlobStore

client = TestClient(create_app())
client.app.state.blobs = InMemoryBlobStore()


def _uuid() -> str:
    return str(uuid.uuid4())


# --- GET /api/version — реализован -----------------------------------------


def test_version_ok() -> None:
    r = client.get("/api/version")
    assert r.status_code == 200
    body = r.json()
    assert body["protocol_versions"] == ["1"]
    assert body["package_formats"] == ["1"]
    assert isinstance(body["server_build"], str) and body["server_build"]


# --- OpenAPI: весь контракт виден ------------------------------------------


def test_all_sync_endpoints_in_openapi() -> None:
    spec = client.app.openapi()
    present = {(m, p) for p, methods in spec["paths"].items() for m in methods}
    expected = {
        ("post", "/api/v1/sync/files/missing"),
        ("put", "/api/v1/sync/files/{sha256}"),
        ("get", "/api/v1/sync/files/{sha256}"),
        ("post", "/api/v1/sync/package"),
        ("get", "/api/v1/sync/package"),
        ("get", "/api/v1/sync/projects"),
        ("post", "/api/v1/sync/push"),
        ("get", "/api/v1/sync/pull"),
        ("get", "/api/version"),
    }
    assert expected <= present


# --- v1: валидный вход доходит до заглушки (501) ----------------------------


# проверка, определяем ли ручка, что какие-то файлы еще недокачены

def test_files_missing_valid_reaches_stub() -> None:
    r = client.post("/api/v1/sync/files/missing", json={"sha256": ["ab" * 32]})

    assert r.status_code == 200
    assert r.json() == {"need": ["ab" * 32]}


# ==== загрузка одним целым

def test_put_file_reaches_stub() -> None:

    large_payload = b"x" * (1024 * 1024 * 10)

    payload_hash = hashlib.sha256(large_payload).hexdigest()

    r = client.put(f"/api/v1/sync/files/{payload_hash}", content=large_payload)

    assert r.status_code == 201


# ==== тест отправки файла по кускам ====

def test_put_file_chunked_upload_success() -> None:
    # 1. Подготавливаем тестовые данные (например, 20 байт)
    full_data = b"A" * 10 + b"B" * 10
    total_size = len(full_data)
    file_hash = hashlib.sha256(full_data).hexdigest()

    # 2. Отправляем ПЕРВЫЙ чанк (байты 0-9)
    chunk1 = full_data[0:10]
    headers1 = {
        "Content-Range": f"bytes 0-9/{total_size}",
        "Content-Type": "application/octet-stream"
    }

    r1 = client.put(f"/api/v1/sync/files/{file_hash}", content=chunk1, headers=headers1)

    # Проверяем штатный ответ 308
    assert r1.status_code == 308
    assert r1.json() == {"received": 10, "next_offset": 10}

    # 3. Эмулируем докачку (проверка HEAD)
    r_head = client.head(f"/api/v1/sync/files/{file_hash}")
    assert r_head.status_code == 200
    assert r_head.headers["Upload-Offset"] == "10"

    # 4. Отправляем ВТОРОЙ чанк (байты 10-19)
    chunk2 = full_data[10:20]
    headers2 = {
        "Content-Range": f"bytes 10-19/{total_size}",
        "Content-Type": "application/octet-stream"
    }

    r2 = client.put(f"/api/v1/sync/files/{file_hash}", content=chunk2, headers=headers2)

    # Проверяем успешное завершение сборки файла
    assert r2.status_code == 201
    assert r2.json() == {"sha256": file_hash, "size_bytes": total_size}


def test_package_missing_manifest_422() -> None:
    # Пакет реализован (tests/test_sync_package.py — поведение). Контракт: без обязательной
    # части `manifest` пакет отклоняется ещё до доменной логики (ADR-0002 §3).
    r = client.post("/api/v1/sync/package")
    assert r.status_code == 422


# --- POST /api/v1/sync/push — параметризированный контракт (ADR-0002 §4) -----
#
# Доменная логика уже есть (app/sync/services.py), поэтому push — не заглушка:
#   * валидный конверт в любой из форм §4 проходит схему PushRequest/FieldChange,
#     роутинг и доходит до обработчика → 200 + построчный `results` (один на изменение);
#   * кривой конверт отсекается схемой ещё до обработчика → 422 (без БД, ниже).
#
# Бизнес-итог каждого изменения (accepted/merged/rejected по base_version) проверяет
# `test_push_applies_changes` на засеянном состоянии. Здесь — что ЛЮБАЯ валидная форма
# доходит до обработчика и даёт корректный по форме ответ. Конверты строим из засеянных
# id (device/project): push пишет в `sync.received_change` (FK device_id → accounts.device)
# даже на reject, поэтому нужна реальная (откатываемая) транзакция, а не module-level client.


def _change(**overrides) -> dict:
    """Один OutboxChange: `change_id` + валидный FieldChange (app/field_data/schemas.py).

    Любое поле вложенного `change` переопределяется kwargs — так из одной формы
    собираются все кейсы §4 (create/edit/merge, типы сущностей, источник).
    """
    change = {
        "entity": "sampling_record",   # sampling_record|observation_point|georoute|media|track
        "entity_id": _uuid(),
        "project_id": _uuid(),
        "base_version": 3,
        "values": {"status": "sampled", "values": {"depth_m": 1.5}},
        "source": "phone",             # phone | desktop
        "device_id": _uuid(),
    }
    change.update(overrides)
    return {"change_id": _uuid(), "change": change}


def _push_body(changes: list[dict], *, device_id: str | None = None) -> dict:
    return {"device_id": device_id or _uuid(), "changes": changes}


def _change_missing(field: str) -> dict:
    """OutboxChange, у которого в `change` выкинуто обязательное поле FieldChange."""
    oc = _change()
    del oc["change"][field]
    return oc


async def _push(async_session: AsyncSession, body: dict) -> httpx.Response:
    """POST /sync/push на засеянной транзакции: обработчик делит её через
    dependency_overrides[get_session] + httpx.ASGITransport (один event loop). В override
    нет коммита, фикстура откатывает — тестовые данные в БД не остаются (не как module-level
    client, который ходил бы в реальную БД настоящим get_session с коммитом)."""
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        return await ac.post("/api/v1/sync/push", json=body)


def _env_change(ids: "ContractIds", **overrides) -> dict:
    """Валидный OutboxChange с device/project из засеянной структуры; любое поле `change`
    переопределяется kwargs — так из одной формы собираются все формы §4."""
    change = {
        "entity": "sampling_record",   # sampling_record|observation_point|georoute|media|track
        "entity_id": _uuid(),
        "project_id": ids.project_id,
        "base_version": 3,
        "values": {"status": "sampled", "values": {"depth_m": 1.5}},
        "source": "phone",             # phone | desktop
        "device_id": ids.device_id,
    }
    change.update(overrides)
    return {"change_id": _uuid(), "change": change}


def _env_body(ids: "ContractIds", changes: list[dict]) -> dict:
    return {"device_id": ids.device_id, "changes": changes}


# Валидный конверт в разных формах §4 → схема+роутинг пройдены → обработчик → 200.
# `build(ids)` собирает тело из засеянных id (lambda — чтобы отложить обращение к
# create_payload/_env_* до вызова, т.к. часть из них определена ниже в файле).
@pytest.mark.parametrize(
    "build",
    [
        pytest.param(lambda ids: create_payload(ids),                                            id="create_base_version_0"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids, base_version=4)]),             id="clean_edit_base_version_eq_current"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids, base_version=2)]),             id="stale_edit_triggers_merge"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids, source="desktop")]),           id="source_desktop"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids, entity="observation_point")]), id="entity_observation_point"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids, entity="georoute")]),          id="entity_georoute"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids, entity="media")]),             id="entity_media"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids, entity="track")]),             id="entity_track"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids, device_id=None)]),             id="change_device_id_optional"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids, values={})]),                  id="change_empty_values"),
        pytest.param(lambda ids: _env_body(ids, [_env_change(ids), _env_change(ids)]),           id="batch_multiple_changes"),
        pytest.param(lambda ids: _env_body(ids, []),                                             id="empty_changes_list"),
    ],
)
async def test_push_valid_envelope_accepted(async_session, ids, build) -> None:
    """Любая валидная форма конверта §4 доходит до обработчика → 200 и по одному результату
    на изменение (корректному по форме). Бизнес-итог — в test_push_applies_changes. Делит
    транзакцию с seed, всё откатывается — тестовые данные в БД не оседают."""
    await _seed_structure(async_session, ids)
    await async_session.flush()
    body = build(ids)

    r = await _push(async_session, body)

    assert r.status_code == 200, r.text
    results = r.json()["results"]
    assert len(results) == len(body["changes"])
    for res, oc in zip(results, body["changes"]):
        assert res["change_id"] == oc["change_id"]
        assert res["result"] in {"accepted", "merged", "rejected"}
        if res["result"] != "rejected":
            assert isinstance(res["server_seq"], int) and res["server_seq"] > 0


# Кривой конверт → отсекается схемой до заглушки → 422.
@pytest.mark.parametrize(
    "body",
    [
        pytest.param({}, id="empty_body"),
        pytest.param({"changes": [_change()]}, id="missing_device_id"),
        pytest.param({"device_id": _uuid()}, id="missing_changes"),
        pytest.param({"device_id": _uuid(), "changes": "notalist"}, id="changes_not_a_list"),
        pytest.param({"device_id": "not-a-uuid", "changes": []}, id="device_id_not_uuid"),
        pytest.param(_push_body([{"change": _change()["change"]}]), id="change_without_change_id"),
        pytest.param(_push_body([_change_missing("base_version")]), id="change_without_base_version"),
        pytest.param(_push_body([_change_missing("entity_id")]), id="change_without_entity_id"),
        pytest.param(_push_body([_change_missing("entity")]), id="change_without_entity"),
        pytest.param(_push_body([_change_missing("source")]), id="change_without_source"),
        pytest.param(_push_body([_change(entity_id="not-a-uuid")]), id="entity_id_not_uuid"),
        pytest.param(_push_body([_change(base_version="three")]), id="base_version_not_int"),
        pytest.param(_push_body([_change(source="tablet")]), id="source_not_in_enum"),
    ],
)
def test_push_invalid_envelope_rejected_by_schema(body) -> None:
    r = client.post("/api/v1/sync/push", json=body)
    assert r.status_code == 422


# --- POST /api/v1/sync/push — поведенческая таблица §4 --------------------------
#
# Пары «вход → ожидаемый `results`» выведены прямо из §4 ADR-0002. Случаи accepted /
# merged / rejected(already_exists) / rejected(unknown_base) различаются ТОЛЬКО
# серверным состоянием (есть ли запись и какой у неё record_version), поэтому оно
# задаётся `seed` в БД, а не входом. Обработчик делит транзакцию с seed через
# dependency_overrides[get_session] + httpx.ASGITransport (один event loop), всё
# откатывается фикстурой `async_session`.


@dataclass
class ContractIds:
    """Согласованные id, общие для seed, запроса и ожидаемого ответа одного кейса."""

    change_id: str
    entity_id: str
    project_id: str
    device_id: str
    planned_point_id: str
    form_definition_id: str
    profile_id: str
    contour_id: str
    grid_id: str


@pytest.fixture
def ids() -> ContractIds:
    return ContractIds(*(_uuid() for _ in range(9)))


# -- seed: требуемое состояние сервера ДО push ---------------------------------


async def _seed_structure(session: AsyncSession, ids: ContractIds) -> None:
    """FK-родители карточки: device → project → form_definition / contour → grid →
    profile → planned_point (минимальная цепочка, проходящая CHECK-и схемы)."""
    await session.execute(
        text("INSERT INTO accounts.device (id, label, token_hash) VALUES (:id, 'test', :tok)"),
        {"id": ids.device_id, "tok": ids.device_id},
    )
    # utm_zone обязателен при crs = WGS84_UTM (CHECK utm_zone_required).
    await session.execute(
        text(
            "INSERT INTO project.project (id, name, mode, site_name, timezone, utm_zone, created_on) "
            "VALUES (:id, 'proj', 'geochemical', 'site', 'UTC', 37, 'phone')"
        ),
        {"id": ids.project_id},
    )
    await session.execute(
        text(
            "INSERT INTO project.form_definition (id, project_id, scope, version_no, fields) "
            "VALUES (:id, :pid, 'sampling_point', 1, '[]'::jsonb)"
        ),
        {"id": ids.form_definition_id, "pid": ids.project_id},
    )
    await session.execute(
        text(
            "INSERT INTO planning.contour (id, project_id, geom, source) VALUES "
            "(:id, :pid, ST_SetSRID(ST_GeomFromText("
            "'MULTIPOLYGON(((60 55,60 56,61 56,61 55,60 55)))'), 4326), 'GPX')"
        ),
        {"id": ids.contour_id, "pid": ids.project_id},
    )
    await session.execute(
        text(
            "INSERT INTO planning.grid "
            "(id, project_id, contour_id, profile_step_m, picket_step_m, azimuth_deg, "
            " start_point, algorithm_version) "
            "VALUES (:id, :pid, :cid, 10, 10, 0, ST_SetSRID(ST_MakePoint(60, 55), 4326), 'v1')"
        ),
        {"id": ids.grid_id, "pid": ids.project_id, "cid": ids.contour_id},
    )
    # profile: ровно один из grid_id/upload_id (CHECK num_nonnulls = 1) → берём grid.
    await session.execute(
        text(
            "INSERT INTO planning.profile (id, project_id, grid_id, profile_no, name) "
            "VALUES (:id, :pid, :gid, 1, 'prof')"
        ),
        {"id": ids.profile_id, "pid": ids.project_id, "gid": ids.grid_id},
    )
    await session.execute(
        text(
            "INSERT INTO planning.planned_point "
            "(id, profile_id, project_id, name, profile_no, picket_no, origin, geom) "
            "VALUES (:id, :prof, :pid, 'pp', 1, 1, 'grid', ST_SetSRID(ST_MakePoint(60, 55), 4326))"
        ),
        {"id": ids.planned_point_id, "prof": ids.profile_id, "pid": ids.project_id},
    )


async def _insert_record(
    session: AsyncSession, ids: ContractIds, *, version: int, values: dict, source: str
) -> None:
    await session.execute(
        text(
            "INSERT INTO field_data.sampling_record "
            "(id, project_id, planned_point_id, form_definition_id, status, values, "
            " documented_at, last_source, record_version) "
            "VALUES (:id, :pid, :ppid, :fid, 'in_progress', CAST(:vals AS jsonb), now(), :src, :ver)"
        ),
        {"id": ids.entity_id, "pid": ids.project_id, "ppid": ids.planned_point_id,
         "fid": ids.form_definition_id, "vals": json.dumps(values), "src": source, "ver": version},
    )


async def _update_record(
    session: AsyncSession, ids: ContractIds, *, version: int, values: dict, source: str
) -> None:
    await session.execute(
        text(
            "UPDATE field_data.sampling_record "
            "SET record_version = :ver, values = CAST(:vals AS jsonb), last_source = :src WHERE id = :id"
        ),
        {"id": ids.entity_id, "ver": version, "vals": json.dumps(values), "src": source},
    )


async def seed_none(session: AsyncSession, ids: ContractIds) -> None:
    """Записи с таким entity_id нет (структура проекта есть, карточки — нет)."""
    await _seed_structure(session, ids)


async def seed_record_v3(session: AsyncSession, ids: ContractIds) -> None:
    """На сервере sampling_record(entity_id) с record_version = 3."""
    await _seed_structure(session, ids)
    await _insert_record(session, ids, version=3, values={"depth_m": 1.0}, source="phone")


async def seed_record_v4_conflict(session: AsyncSession, ids: ContractIds) -> None:
    """v4: десктоп поменял depth_m 1.0→1.4 (база телефона — v2). Ожидается конфликт."""
    await _seed_structure(session, ids)
    await _insert_record(session, ids, version=2, values={"depth_m": 1.0}, source="phone")
    await _update_record(session, ids, version=4, values={"depth_m": 1.4}, source="desktop")


async def seed_record_v4_clean(session: AsyncSession, ids: ContractIds) -> None:
    """v4: десктоп поменял note, не depth_m. Слияние depth_m без конфликта."""
    await _seed_structure(session, ids)
    await _insert_record(session, ids, version=2, values={"depth_m": 1.0, "note": "a"}, source="phone")
    await _update_record(session, ids, version=4, values={"depth_m": 1.0, "note": "b"}, source="desktop")


async def seed_applied_v1(session: AsyncSession, ids: ContractIds) -> None:
    """change_id уже принят ранее (received_change), запись есть на v1 — идемпотентность."""
    await _seed_structure(session, ids)
    await _insert_record(session, ids, version=1, values={"depth_m": 1.0}, source="phone")
    await session.execute(
        text(
            "INSERT INTO sync.received_change (change_id, device_id, entity, result) "
            "VALUES (:cid, :did, 'sampling_record', 'accepted')"
        ),
        {"cid": ids.change_id, "did": ids.device_id},
    )


# -- payload: запрос телефона (§4) ---------------------------------------------


def _body(ids: ContractIds, change_values: dict, *, base_version: int) -> dict:
    return {
        "device_id": ids.device_id,
        "changes": [{
            "change_id": ids.change_id,
            "change": {
                "entity": "sampling_record",
                "entity_id": ids.entity_id,
                "project_id": ids.project_id,
                "base_version": base_version,
                "values": change_values,
                "source": "phone",
                "device_id": ids.device_id,
            },
        }],
    }


def create_payload(ids: ContractIds) -> dict:
    # Создание несёт обязательные колонки карточки (их нет в примере §4, но БД требует).
    return _body(ids, {
        "planned_point_id": ids.planned_point_id,
        "form_definition_id": ids.form_definition_id,
        "documented_at": "2026-01-01T00:00:00+00:00",
        "status": "sampled",
        "values": {"depth_m": 1.5},
    }, base_version=0)


def desktop_create_payload(ids: ContractIds) -> dict:
    body = create_payload(ids)
    body["changes"][0]["change"]["source"] = "desktop"
    return body


def edit_payload(ids: ContractIds) -> dict:
    return _body(ids, {"values": {"depth_m": 1.5}}, base_version=3)   # == current (v3)


def stale_payload(ids: ContractIds) -> dict:
    return _body(ids, {"values": {"depth_m": 1.5}}, base_version=2)   # < current (v4)


# -- expected: построчный `results` (server_seq сверяется отдельно) ------------


def _result(ids: ContractIds, *, result, new_version=None, reason=None, conflicts=None) -> dict:
    return {
        "change_id": ids.change_id,
        "entity_id": ids.entity_id,
        "result": result,
        "new_version": new_version,
        "reason": reason,
        "conflicts": conflicts or [],
    }


def create_response(ids: ContractIds) -> list[dict]:
    return [_result(ids, result="accepted", new_version=1)]


def edit_response(ids: ContractIds) -> list[dict]:
    return [_result(ids, result="accepted", new_version=4)]


def merged_conflict_response(ids: ContractIds) -> list[dict]:
    return [_result(ids, result="merged", new_version=5, conflicts=[
        {"field": "depth_m", "kept": 1.5, "kept_source": "phone",
         "lost": 1.4, "lost_source": "desktop"}])]


def merged_clean_response(ids: ContractIds) -> list[dict]:
    return [_result(ids, result="merged", new_version=5)]


def already_exists_response(ids: ContractIds) -> list[dict]:
    return [_result(ids, result="rejected", reason="already_exists")]


def unknown_base_response(ids: ContractIds) -> list[dict]:
    return [_result(ids, result="rejected", reason="unknown_base")]


@pytest.mark.parametrize(
    "seed, payload, expected",
    [
        pytest.param(seed_none,               create_payload, create_response,          id="accepted_create"),
        pytest.param(seed_record_v3,          edit_payload,   edit_response,            id="accepted_clean_edit"),
        pytest.param(seed_record_v4_conflict, stale_payload,  merged_conflict_response, id="merged_with_conflict"),
        pytest.param(seed_record_v4_clean,    stale_payload,  merged_clean_response,    id="merged_no_conflict"),
        pytest.param(seed_record_v3,          create_payload, edit_response,            id="accepted_create_over_existing"),
        pytest.param(seed_record_v3,          desktop_create_payload, already_exists_response, id="rejected_already_exists"),
        pytest.param(seed_none,               edit_payload,   unknown_base_response,    id="rejected_unknown_base"),
        pytest.param(seed_applied_v1,         create_payload, create_response,          id="idempotent_replay"),
    ],
)
async def test_push_applies_changes(async_session, ids, seed, payload, expected) -> None:
    """§4: один change → один результат; поведение задаётся `seed` (серверным
    состоянием), а не входом. `server_seq` серверный и недетерминированный, поэтому
    сверяется отдельно (целое > 0), а не в равенстве тел.
    """
    await seed(async_session, ids)
    await async_session.flush()

    r = await _push(async_session, payload(ids))

    assert r.status_code == 200, r.text
    results = r.json()["results"]
    for res in results:
        server_seq = res.pop("server_seq", None)
        if res["result"] != "rejected":
            assert isinstance(server_seq, int) and server_seq > 0
    assert results == expected(ids)


# --- media: приём фото/аудио тем же sync-путём (entity == "media") ------------
#
# Медиа принимается через push/пакет как `FieldChange.entity == "media"`; байты едут
# отдельно через `PUT /sync/files/{sha256}`, здесь создаётся лишь строка `field_data.media`
# со `storage_path = files/<sha256>` и `upload = complete` (см. field_data.services).


def _media_change(ids: ContractIds, media_id: str, sha256: str, **overrides) -> dict:
    """OutboxChange с созданием медиа, привязанного к засеянной карточке (ids.entity_id)."""
    values = {
        "sampling_record_id": ids.entity_id,
        "kind": "photo",
        "seq_no": 1,
        "file_name": "IMG_001.jpg",
        "sha256": sha256,
        "size_bytes": 2048,
        "taken_at": "2026-01-01T00:00:00+00:00",
        "caption": "скол в стенке",
    }
    values.update(overrides)
    return {
        "change_id": _uuid(),
        "change": {
            "entity": "media",
            "entity_id": media_id,
            "project_id": ids.project_id,
            "base_version": 0,
            "values": values,
            "source": "phone",
            "device_id": ids.device_id,
        },
    }


async def test_push_creates_media_from_sync(async_session, ids) -> None:
    """Валидное медиа-изменение → accepted + строка media со storage_path/upload по соглашению."""
    await _seed_structure(async_session, ids)
    await _insert_record(async_session, ids, version=1, values={"depth_m": 1.0}, source="phone")
    await async_session.flush()

    media_id = _uuid()
    sha256 = hashlib.sha256(b"photo-bytes").hexdigest()
    body = {"device_id": ids.device_id,
            "changes": [_media_change(ids, media_id, sha256)]}

    r = await _push(async_session, body)

    assert r.status_code == 200, r.text
    (res,) = r.json()["results"]
    assert res["result"] == "accepted", res
    assert isinstance(res["server_seq"], int) and res["server_seq"] > 0

    row = (await async_session.execute(
        text("SELECT sampling_record_id, kind, file_name, sha256, size_bytes, "
             "storage_path, upload FROM field_data.media WHERE id = :id"),
        {"id": media_id},
    )).one()
    assert str(row.sampling_record_id) == ids.entity_id
    assert row.kind == "photo"
    assert row.file_name == "IMG_001.jpg"
    assert row.sha256 == sha256
    assert row.size_bytes == 2048
    assert row.storage_path == f"files/{sha256}"   # соглашение blob-хранилища (как basemap)
    assert row.upload == "complete"                # байты залиты заранее через /sync/files


async def test_push_media_missing_fields_rejected(async_session, ids) -> None:
    """Медиа без обязательных полей (нет sha256/kind/...) → мягкий rejected, не 500."""
    await _seed_structure(async_session, ids)
    await async_session.flush()

    media_id = _uuid()
    body = {"device_id": ids.device_id, "changes": [{
        "change_id": _uuid(),
        "change": {
            "entity": "media", "entity_id": media_id, "project_id": ids.project_id,
            "base_version": 0, "values": {"kind": "photo"},   # нет sha256/seq_no/file_name/...
            "source": "phone", "device_id": ids.device_id,
        },
    }]}

    r = await _push(async_session, body)

    assert r.status_code == 200, r.text
    (res,) = r.json()["results"]
    assert res["result"] == "rejected"
    assert res["reason"].startswith("invalid_media")


async def test_push_media_two_bindings_rejected(async_session, ids) -> None:
    """Привязка не к одной сущности (и карточка, и точка наблюдения) → invalid_media."""
    await _seed_structure(async_session, ids)
    await _insert_record(async_session, ids, version=1, values={}, source="phone")
    await async_session.flush()

    sha256 = hashlib.sha256(b"x").hexdigest()
    body = {"device_id": ids.device_id,
            "changes": [_media_change(ids, _uuid(), sha256,
                                      observation_point_id=_uuid())]}  # + sampling_record_id из дефолта

    r = await _push(async_session, body)

    assert r.status_code == 200, r.text
    (res,) = r.json()["results"]
    assert res["result"] == "rejected"
    assert res["reason"].startswith("invalid_media")


# --- v1: кривой вход отсекается схемой до заглушки (422) --------------------


def test_files_missing_wrong_type_422() -> None:
    r = client.post("/api/v1/sync/files/missing", json={"sha256": "notalist"})
    assert r.status_code == 422


def test_pull_missing_cursor_422() -> None:
    r = client.get("/api/v1/sync/pull")  # нет обязательного since
    assert r.status_code == 422


def test_projects_missing_device_401() -> None:
    assert client.get("/api/v1/sync/projects").status_code == 401


def test_get_file_roundtrip_and_range() -> None:
    """GET /files (download) — обратная сторона PUT: отдаёт блоб целиком и по Range;
    неизвестный sha256 → 404 (ADR-0002 §5 → §2). БД не нужна — хранилище in-memory."""
    payload = b"basemap-tiles-0123456789"
    sha = hashlib.sha256(payload).hexdigest()
    assert client.put(f"/api/v1/sync/files/{sha}", content=payload).status_code == 201

    full = client.get(f"/api/v1/sync/files/{sha}")
    assert full.status_code == 200 and full.content == payload
    assert full.headers.get("accept-ranges") == "bytes"

    part = client.get(f"/api/v1/sync/files/{sha}", headers={"Range": "bytes=8-15"})
    assert part.status_code == 206 and part.content == payload[8:16]
    assert part.headers.get("content-range") == f"bytes 8-15/{len(payload)}"

    assert client.get("/api/v1/sync/files/" + "0" * 64).status_code == 404


async def test_export_package_roundtrips_through_reader() -> None:
    """Экспорт собирает `format_v1`-пакет, который читается ТЕМ ЖЕ `read_package`, что и
    импорт: `writer` ↔ `reader` симметричны (один формат оба направления). БД не нужна —
    строим `PackageRequest` руками, сериализуем в multipart и парсим обратно."""
    from starlette.requests import Request

    from app.sync.blobs import InMemoryBlobStore
    from app.sync.package.format_v1 import FORMAT_VERSION, ContourV1, ProjectStructureV1, ProjectV1
    from app.sync.package.reader import read_package
    from app.sync.package.writer import write_package
    from app.sync.v1.schemas import PackageManifest, PackageRequest

    pid, did, cid = (uuid.uuid4() for _ in range(3))
    original = PackageRequest(
        manifest=PackageManifest(
            package_id=uuid.uuid4(), format_version=FORMAT_VERSION, direction="export",
            project_id=pid, device_id=did,
            counts={"contour": 1, "sampling_record": 0}, requires_files=[],
        ),
        structure=ProjectStructureV1(
            project=ProjectV1(id=pid, name="N", mode="geochemical", site_name="s",
                              timezone="UTC", crs="WGS84_UTM", utm_zone=41,
                              created_on="desktop", structure_version=3),
            contours=[ContourV1(id=cid, project_id=pid, source="GPX",
                                geom={"type": "MultiPolygon",
                                      "coordinates": [[[[60, 55], [60, 56], [61, 56], [60, 55]]]]})],
        ),
        field_data=[],
    )

    body, content_type = write_package(original)
    assert content_type.startswith("multipart/form-data; boundary=")

    scope = {"type": "http", "method": "POST",
             "headers": [(b"content-type", content_type.encode())]}

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    form = await Request(scope, receive).form()
    parsed = await read_package(form, InMemoryBlobStore())

    assert parsed == original                               # один формат туда-обратно
    assert parsed.manifest.direction == "export"
    assert parsed.structure.project.structure_version == 3


# --- GET /api/v1/sync/pull — поведенческая таблица (ADR-0002 §5) ----------------
#
# Поведение задаётся серверным состоянием (device_project + засеянные карточки), как
# и в push: обработчик делит транзакцию с seed через dependency_overrides[get_session]
# + httpx.ASGITransport (один event loop), всё откатывается фикстурой async_session.
#
# server_seq недетерминирован (его ставит триггер sync.touch, из Python выставлять
# запрещено — app/db.py), поэтому фактические значения читаем из БД после seed и
# сверяем относительно (> курсора, по возрастанию, без дублей), а не по равенству чисел.


async def _link_device_project(session: AsyncSession, ids: ContractIds) -> None:
    """Устройство видит проект только если есть строка sync.device_project (ADR-0002 §5)."""
    await session.execute(
        text("INSERT INTO sync.device_project (device_id, project_id) VALUES (:d, :p)"),
        {"d": ids.device_id, "p": ids.project_id},
    )


async def _insert_sampling_record(
    session: AsyncSession, ids: ContractIds, *, record_id: str, sample_no: int,
    version: int, source: str = "desktop",
) -> None:
    """Ещё одна карточка того же проекта. Делят planned_point, но с разным sample_no
    (UniqueConstraint(planned_point_id, sample_no) в field_data.sampling_record)."""
    await session.execute(
        text(
            "INSERT INTO field_data.sampling_record "
            "(id, project_id, planned_point_id, form_definition_id, status, sample_no, values, "
            " documented_at, last_source, record_version) "
            "VALUES (:id, :pid, :ppid, :fid, 'in_progress', :sn, '{}'::jsonb, now(), :src, :ver)"
        ),
        {"id": record_id, "pid": ids.project_id, "ppid": ids.planned_point_id,
         "fid": ids.form_definition_id, "sn": sample_no, "src": source, "ver": version},
    )


async def _project_sampling_rows(session: AsyncSession, ids: ContractIds) -> list:
    """(id, server_seq, record_version) карточек проекта по возрастанию server_seq.
    В рамках отката-транзакции теста это ровно засеянные строки."""
    res = await session.execute(
        text(
            "SELECT id::text, server_seq, record_version FROM field_data.sampling_record "
            "WHERE project_id = :pid ORDER BY server_seq"
        ),
        {"pid": ids.project_id},
    )
    return res.all()


async def _seed_pull(
    async_session: AsyncSession, ids: ContractIds, *, n: int = 3
) -> list:
    """Структура + привязка device_project + n карточек. Возвращает их фактические
    (id, server_seq, record_version) по возрастанию server_seq (record_version = i,
    чтобы версии в строках были различимы)."""
    await _seed_structure(async_session, ids)
    await _link_device_project(async_session, ids)
    for i in range(1, n + 1):
        await _insert_sampling_record(
            async_session, ids, record_id=_uuid(), sample_no=i, version=i
        )
    await async_session.flush()
    return await _project_sampling_rows(async_session, ids)


async def _pull(async_session: AsyncSession, device_id, *, since: int, limit=None):
    """GET /sync/pull на засеянной транзакции: обработчик делит её через
    dependency_overrides[get_session] + ASGITransport (один event loop), как в push."""
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    params: dict = {"since": since}
    if limit is not None:
        params["limit"] = limit
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        return await ac.get(
            "/api/v1/sync/pull", params=params, headers={"X-Device-Id": str(device_id)}
        )


async def test_pull_returns_changes_after_cursor(async_session, ids) -> None:
    """since=0 → все дельты проектов устройства: каждая строка несёт свой server_seq,
    record_version и deleted=false; строки по возрастанию server_seq; курсор (next_seq)
    сдвинут на максимум, продолжения нет."""
    seeded = await _seed_pull(async_session, ids, n=3)

    r = await _pull(async_session, ids.device_id, since=0)
    assert r.status_code == 200, r.text
    body = r.json()

    by_id = {row["data"].get("id"): row for row in body["rows"] if row["entity"] == "sampling_record"}
    for rid, seq, ver in seeded:
        assert rid in by_id, f"карточка {rid} не приехала в pull"
        row = by_id[rid]
        assert row["server_seq"] == seq
        assert row["record_version"] == ver
        assert row["deleted"] is False

    got = [row["server_seq"] for row in body["rows"]]
    assert got == sorted(got)                       # строго по возрастанию server_seq
    assert body["has_more"] is False
    assert body["next_seq"] == max(s for _, s, _ in seeded)


async def test_pull_since_skips_already_seen(async_session, ids) -> None:
    """Курсор строгий: возвращаются только строки с server_seq > since."""
    seeded = await _seed_pull(async_session, ids, n=3)
    _, mid_seq, _ = seeded[1]                        # второй по порядку server_seq

    r = await _pull(async_session, ids.device_id, since=mid_seq)
    assert r.status_code == 200, r.text
    body = r.json()

    assert all(row["server_seq"] > mid_seq for row in body["rows"])
    seen = {row["data"].get("id") for row in body["rows"] if row["entity"] == "sampling_record"}
    assert seeded[2][0] in seen                      # третья карточка новее курсора
    assert seeded[0][0] not in seen                  # первая уже видена
    assert seeded[1][0] not in seen                  # вторая == курсор, строго > не включает


async def test_pull_paginates_by_limit(async_session, ids) -> None:
    """has_more + next_seq: страницы по limit, повтор с since=next_seq до has_more=false;
    карточки собираются целиком, без пропусков и дублей на стыках."""
    seeded = await _seed_pull(async_session, ids, n=3)
    seeded_ids = {rid for rid, _, _ in seeded}

    collected: list = []
    since, pages = 0, 0
    while True:
        r = await _pull(async_session, ids.device_id, since=since, limit=1)
        assert r.status_code == 200, r.text
        body = r.json()
        assert len(body["rows"]) <= 1               # limit соблюдён
        collected.extend(body["rows"])
        pages += 1
        assert pages < 50, "пагинация не сходится (нет has_more=false)"
        if not body["has_more"]:
            break
        assert body["next_seq"] > since             # курсор строго растёт между страницами
        since = body["next_seq"]

    seqs = [row["server_seq"] for row in collected]
    assert seqs == sorted(seqs)                      # общий порядок сохранён
    assert len(seqs) == len(set(seqs))              # без дублей на стыках страниц
    got_ids = {row["data"].get("id") for row in collected if row["entity"] == "sampling_record"}
    assert seeded_ids <= got_ids                     # все карточки собраны по страницам


async def test_pull_empty_when_cursor_at_head(async_session, ids) -> None:
    """Курсор на максимуме → пусто, has_more=false, next_seq не двигается."""
    seeded = await _seed_pull(async_session, ids, n=2)
    head = max(s for _, s, _ in seeded)

    r = await _pull(async_session, ids.device_id, since=head)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["rows"] == []
    assert body["has_more"] is False
    assert body["next_seq"] == head


# --- GET /api/v1/sync/package: экспорт структуры десктоп-проекта ----------------


async def _export(async_session: AsyncSession, project_id, device_id):
    """GET /sync/package на засеянной транзакции (ASGITransport + overrides, как _pull)."""
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        return await ac.get(
            "/api/v1/sync/package",
            params={"project_id": str(project_id)},
            headers={"X-Device-Id": str(device_id)},
        )


async def test_export_package_delivers_project_structure(async_session, ids) -> None:
    """После создания проекта на десктопе структура уезжает телефону export-пакетом:
    GET /sync/package отдаёт `multipart/form-data` формата `format_v1`, который читается
    тем же `read_package`, что и импорт; структура и counts соответствуют засеянному."""
    from starlette.requests import Request

    from app.sync.blobs import InMemoryBlobStore
    from app.sync.package.reader import read_package

    await _seed_structure(async_session, ids)
    await async_session.flush()

    r = await _export(async_session, ids.project_id, ids.device_id)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("multipart/form-data")

    content_type, body = r.headers["content-type"], r.content
    scope = {"type": "http", "method": "POST",
             "headers": [(b"content-type", content_type.encode())]}

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    form = await Request(scope, receive).form()
    pkg = await read_package(form, InMemoryBlobStore())

    assert pkg.manifest.direction == "export"
    assert str(pkg.structure.project.id) == str(ids.project_id)
    assert len(pkg.structure.contours) == 1
    assert len(pkg.structure.grids) == 1
    assert len(pkg.structure.planned_points) == 1
    assert pkg.manifest.counts["planned_point"] == 1


async def test_export_package_unknown_project_404(async_session, ids) -> None:
    """Экспорт несуществующего проекта → 404 (project_not_found)."""
    r = await _export(async_session, uuid.uuid4(), ids.device_id)
    assert r.status_code == 404, r.text


# --- GET /api/v1/sync/projects: каталог проектов устройства ---------------------


async def _list_projects(async_session: AsyncSession, device_id):
    """GET /sync/projects на засеянной транзакции (ASGITransport + overrides)."""
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        return await ac.get("/api/v1/sync/projects", headers={"X-Device-Id": str(device_id)})


async def test_projects_lists_bound_projects(async_session, ids) -> None:
    """Каталог отдаёт проекты устройства (из device_project) с их structure_version."""
    await _seed_structure(async_session, ids)
    await _link_device_project(async_session, ids)
    await async_session.flush()

    r = await _list_projects(async_session, ids.device_id)
    assert r.status_code == 200, r.text
    projects = r.json()["projects"]
    assert len(projects) == 1
    assert projects[0]["project_id"] == str(ids.project_id)
    assert projects[0]["structure_version"] == 1


async def test_projects_empty_without_binding(async_session, ids) -> None:
    """Проект есть, но device_project нет → каталог пуст (скоуп по привязке, как pull)."""
    await _seed_structure(async_session, ids)
    await async_session.flush()

    r = await _list_projects(async_session, ids.device_id)
    assert r.status_code == 200, r.text
    assert r.json()["projects"] == []


async def test_pull_excludes_projects_device_not_in(async_session, ids) -> None:
    """Проекты берутся из device_project: без привязки устройство не видит чужих строк."""
    await _seed_structure(async_session, ids)        # device_project НЕ создаём
    rid = _uuid()
    await _insert_sampling_record(async_session, ids, record_id=rid, sample_no=1, version=1)
    await async_session.flush()

    r = await _pull(async_session, ids.device_id, since=0)
    assert r.status_code == 200, r.text
    body = r.json()
    seen = {row["data"].get("id") for row in body["rows"]}
    assert rid not in seen


def test_pull_missing_device_header_401() -> None:
    """device_id — из X-Device-Id; без заголовка запрос не авторизован (ADR-0002 §5)."""
    r = client.get("/api/v1/sync/pull", params={"since": 0})  # нет X-Device-Id
    assert r.status_code == 401


@pytest.mark.xfail(
    reason="pull + миграция field_data.deleted_at (ADR-0005) ещё не сделаны",
    strict=False,
)
async def test_pull_marks_deleted_rows_as_tombstones(async_session, ids) -> None:
    """Удаление едет томбстоуном: строка приезжает с deleted=true (ADR-0002 §5, ADR-0005).
    Колонка field_data.sampling_record.deleted_at появится миграцией ADR-0005."""
    seeded = await _seed_pull(async_session, ids, n=1)
    rid = seeded[0][0]
    await async_session.execute(
        text("UPDATE field_data.sampling_record SET deleted_at = now() WHERE id = :id"),
        {"id": rid},
    )
    await async_session.flush()

    r = await _pull(async_session, ids.device_id, since=0)
    assert r.status_code == 200, r.text
    body = r.json()
    tomb = next(row for row in body["rows"] if row["data"].get("id") == rid)
    assert tomb["deleted"] is True
