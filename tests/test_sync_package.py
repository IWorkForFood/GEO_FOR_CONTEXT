"""Поведенческие тесты импорта пакета проекта — POST /api/v1/sync/package (ADR-0002 §3).

Сценарий «проект создан на телефоне»: пакет несёт структуру (project → form_definition →
contour → grid → profile → planned_point) + исполнителей + полевые данные, и всё это
принимается одной транзакцией. Обработчик делит её с проверками через
`app.dependency_overrides[get_session]` + `httpx.ASGITransport` (один event loop), как в
тестах push/pull; откат — фикстурой `async_session` (tests/conftest.py).

Покрываем: приём структуры + применение field_data (end-to-end, без внешнего seed
структуры); идемпотентность по `package_id`; `409 project_exists`; `409 missing_files`;
`422 counts_mismatch`; удовлетворение `requires_files` inline-частью `file:<sha256>`.
"""

from __future__ import annotations

import hashlib
import io
import json
import uuid
import zipfile
from dataclasses import dataclass, replace

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_session
from app.main import create_app


def _uuid() -> str:
    return str(uuid.uuid4())


@dataclass
class PackageIds:
    """Согласованные id, общие для пакета и проверок одного теста."""

    package_id: str
    project_id: str
    device_id: str
    form_definition_id: str
    contour_id: str
    grid_id: str
    profile_id: str
    planned_point_id: str
    executor_id: str
    change_id: str
    entity_id: str


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path))


@pytest.fixture
def ids() -> PackageIds:
    return PackageIds(*(_uuid() for _ in range(11)))


# -- seed: единственный внешний родитель — устройство (на него ссылаются manifest.device_id,
#    project_package, received_change, employee.added_from_device). Проект и всю структуру
#    создаёт сам пакет.


async def _seed_device(session: AsyncSession, ids: PackageIds) -> None:
    await session.execute(
        text("INSERT INTO accounts.device (id, label, token_hash) VALUES (:id, 'test', :tok)"),
        {"id": ids.device_id, "tok": ids.device_id},
    )


async def _seed_project(session: AsyncSession, ids: PackageIds) -> None:
    """Проект уже на сервере — для проверки ветки project_exists."""
    await session.execute(
        text(
            "INSERT INTO project.project (id, name, mode, site_name, timezone, utm_zone, created_on) "
            "VALUES (:id, 'proj', 'geochemical', 'site', 'UTC', 37, 'phone')"
        ),
        {"id": ids.project_id},
    )


# -- тело пакета (§3): структура + исполнители + field_data --------------------


def _structure(ids: PackageIds) -> dict:
    return {
        "project": {
            "id": ids.project_id, "name": "proj", "mode": "geochemical",
            "site_name": "site", "timezone": "UTC", "crs": "WGS84_UTM",
            "utm_zone": 37, "created_on": "phone", "structure_version": 1,
        },
        "form_definitions": [{
            "id": ids.form_definition_id, "project_id": ids.project_id,
            "scope": "sampling_point", "version_no": 1, "fields": [],
        }],
        "contours": [{
            "id": ids.contour_id, "project_id": ids.project_id, "source": "GPX",
            "geom": {"type": "MultiPolygon",
                     "coordinates": [[[[60, 55], [60, 56], [61, 56], [61, 55], [60, 55]]]]},
        }],
        "grids": [{
            "id": ids.grid_id, "project_id": ids.project_id, "contour_id": ids.contour_id,
            "profile_step_m": 10, "picket_step_m": 10, "azimuth_deg": 0,
            "start_point": {"type": "Point", "coordinates": [60, 55]}, "algorithm_version": "v1",
        }],
        "profiles": [{
            "id": ids.profile_id, "project_id": ids.project_id, "grid_id": ids.grid_id,
            "profile_no": 1, "name": "prof",
        }],
        "planned_points": [{
            "id": ids.planned_point_id, "profile_id": ids.profile_id, "project_id": ids.project_id,
            "name": "pp", "profile_no": 1, "picket_no": 1, "origin": "grid",
            "geom": {"type": "Point", "coordinates": [60, 55]},
        }],
        "executors": [{
            "id": ids.executor_id, "full_name": "Иванов И.И.", "device_id": ids.device_id,
        }],
    }


def _field_data(ids: PackageIds) -> list[dict]:
    """Одно создающее изменение (base_version=0), ссылается на структуру из этого же пакета."""
    return [{
        "change_id": ids.change_id,
        "change": {
            "entity": "sampling_record",
            "entity_id": ids.entity_id,
            "project_id": ids.project_id,
            "base_version": 0,
            "values": {
                "planned_point_id": ids.planned_point_id,
                "form_definition_id": ids.form_definition_id,
                "documented_at": "2026-01-01T00:00:00+00:00",
                "status": "sampled",
                "values": {"depth_m": 1.5},
            },
            "source": "phone",
            "device_id": ids.device_id,
        },
    }]


def _manifest(ids: PackageIds, *, counts: dict | None = None,
              requires_files: list[str] | None = None) -> dict:
    return {
        "package_id": ids.package_id,
        "format_version": "1",
        "direction": "import",
        "project_id": ids.project_id,
        "device_id": ids.device_id,
        "counts": counts or {},
        "requires_files": requires_files or [],
    }


def _files(manifest: dict, *, structure: dict | None = None,
           field_data: list[dict] | None = None, tracks: list[dict] | None = None,
           blobs: dict | None = None) -> dict:
    """multipart-части пакета: manifest (JSON), structure (JSON), field_data (JSONL),
    tracks (JSONL, GPS-треки), и опц. inline-бинарники `file:<sha256>` (bytes)."""
    parts = {"manifest": ("manifest.json", json.dumps(manifest), "application/json")}
    if structure is not None:
        parts["structure"] = ("structure.json", json.dumps(structure), "application/json")
    if field_data is not None:
        jsonl = "\n".join(json.dumps(c) for c in field_data)
        parts["field_data"] = ("field_data.jsonl", jsonl, "application/x-ndjson")
    if tracks is not None:
        jsonl = "\n".join(json.dumps(t) for t in tracks)
        parts["tracks"] = ("tracks.jsonl", jsonl, "application/x-ndjson")
    for sha, data in (blobs or {}).items():
        parts[f"file:{sha}"] = (sha, data, "application/octet-stream")
    return parts


async def _post(async_session: AsyncSession, parts: dict) -> httpx.Response:
    """POST пакета на засеянной транзакции (обработчик делит её через override get_session)."""
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        return await ac.post("/api/v1/sync/package", files=parts)


# -- scalar-хелперы для проверки состояния БД после импорта --------------------


async def _scalar(session: AsyncSession, sql: str, **params):
    return (await session.execute(text(sql), params)).scalar_one_or_none()


# --- сам импорт: структура + полевые данные (end-to-end) -----------------------


async def test_import_creates_structure_and_applies_field_data(async_session, ids) -> None:
    """Пакет с телефона создаёт весь проект и применяет карточку, ссылающуюся на свежую
    структуру, — без внешнего seed. Ответ: applied + accepted(new_version=1)."""
    await _seed_device(async_session, ids)
    await async_session.flush()

    parts = _files(
        _manifest(ids, counts={"planned_point": 1, "sampling_record": 1}),
        structure=_structure(ids), field_data=_field_data(ids),
    )
    r = await _post(async_session, parts)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "applied"
    assert body["results"] == [{
        "change_id": ids.change_id, "entity_id": ids.entity_id,
        "result": "accepted", "new_version": 1, "reason": None,
    }]

    # структура материализовалась
    assert await _scalar(async_session, "SELECT name FROM project.project WHERE id = :id",
                         id=ids.project_id) == "proj"
    assert await _scalar(async_session,
                         "SELECT name FROM planning.planned_point WHERE id = :id",
                         id=ids.planned_point_id) == "pp"
    # карточка записана и ссылается на точку из пакета
    assert await _scalar(async_session,
                         "SELECT planned_point_id::text FROM field_data.sampling_record WHERE id = :id",
                         id=ids.entity_id) == ids.planned_point_id
    # исполнитель заведён как pending + алиас на его телефонный UUID
    assert await _scalar(async_session,
                         "SELECT status FROM project.employee "
                         "WHERE id = (SELECT employee_id FROM project.employee_alias WHERE alias_id = :a)",
                         a=ids.executor_id) == "pending"


async def test_import_projects_fact_point_into_geom_fact(async_session, ids) -> None:
    """Фактическую координату карточки приём проецирует в колонку `geom_fact` (карту десктоп
    рисует по ней), а не оставляет только в JSONB. Телефон (SamplingRecordWire.encode) кладёт
    её служебным ключом `_prognoz` — поля формы с таким типом нет. Без проекции точка висела
    бы на плановом месте. Регрессия на перенос точек с телефона на десктоп."""
    await _seed_device(async_session, ids)
    await async_session.flush()

    structure = _structure(ids)  # обычная форма, без поля-геоточки (как шлёт текущий клиент)
    field_data = _field_data(ids)
    field_data[0]["change"]["values"]["values"] = {
        "_prognoz": {
            "description": "", "executor": "Дима",
            "longitude": 92.79687599457424, "latitude": 55.99584595620152,
            "altitude": None, "accuracy": None, "photos": [],
        }
    }

    parts = _files(
        _manifest(ids, counts={"planned_point": 1, "sampling_record": 1}),
        structure=structure, field_data=field_data,
    )
    r = await _post(async_session, parts)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "applied"

    lon = await _scalar(async_session,
                        "SELECT ST_X(geom_fact) FROM field_data.sampling_record WHERE id = :id",
                        id=ids.entity_id)
    lat = await _scalar(async_session,
                        "SELECT ST_Y(geom_fact) FROM field_data.sampling_record WHERE id = :id",
                        id=ids.entity_id)
    source = await _scalar(async_session,
                           "SELECT fact_source FROM field_data.sampling_record WHERE id = :id",
                           id=ids.entity_id)
    assert lon == pytest.approx(92.79687599457424)
    assert lat == pytest.approx(55.99584595620152)
    assert source == "map"


async def test_phone_zip_crew_photo_and_reimport(async_session, ids):
    """Офлайн-пакет телефона → карточка и фото, в том числе после перезапуска."""
    from app.field_data import records

    await _seed_device(async_session, ids)
    image = b"\xff\xd8\xffphone-jpeg\xff\xd9"
    digest = hashlib.sha256(image).hexdigest()
    photo = {"id": _uuid(), "name": "Точка_1.jpg", "sha256": digest, "takenAt": 1767200000123}
    data = _field_data(ids)
    payload = data[0]["change"]["values"]
    other = _uuid()
    payload["values"]["_prognoz"] = {
        "executor": f"{ids.executor_id}, {other}", "photos": [photo],
        "longitude": 60.25, "latitude": 55.125,
    }
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("manifest.json", json.dumps(_manifest(ids, requires_files=[digest])))
        z.writestr("structure.json", json.dumps(_structure(ids)))
        z.writestr("field_data.jsonl", json.dumps(data[0]))
        z.writestr(f"files/{digest}", image)

    async def override():
        yield async_session

    for expected in ["applied", "already_applied"]:
        app = create_app()
        app.dependency_overrides[get_session] = override
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as ac:
            if expected == "already_applied":
                assert (await ac.get(f"/api/v1/sync/files/{digest}")).content == image
            res = await ac.post("/api/v1/sync/package.zip", content=archive.getvalue(),
                                headers={"Content-Type": "application/zip"})
            assert res.status_code == 200, res.text
            assert res.json()["status"] == expected

    pid, emp = uuid.UUID(ids.project_id), uuid.UUID(ids.executor_id)
    record, = await records.list_records(async_session, pid, [emp])
    assert record.executors == [emp, uuid.UUID(other)]
    assert (record.lon, record.lat) == (60.25, 55.125)
    assert record.values["_prognoz"]["photos"] == [photo]
    assert await _scalar(async_session, "SELECT count(*) FROM field_data.media "
                         "WHERE sampling_record_id = :id AND sha256 = :sha AND size_bytes = :size",
                         id=ids.entity_id, sha=digest, size=len(image)) == 1

    # Правка состава экипажа с телефона не возвращает точку на прежнее место.
    from app.field_data.schemas import MovePoint

    await records.move_point(async_session, record.id, MovePoint(lon=61.1, lat=55.2), None, None)
    # Следующий экспорт явно меняет экипаж; старый конверт не должен его переопределять.
    data[0]["change_id"] = _uuid()
    payload["executors"] = [other]
    res = await _post(async_session, _files(_manifest(replace(ids, package_id=_uuid())), field_data=data))
    assert res.status_code == 200, res.text
    assert not await records.list_records(async_session, pid, [emp])
    updated, = await records.list_records(async_session, pid, None)
    assert updated.executors == [uuid.UUID(other)]
    assert (updated.lon, updated.lat) == (61.1, 55.2)
    assert "executors" not in updated.values


async def test_import_applies_georoute_and_observation(async_session, ids) -> None:
    """Приём истории геомаршрута: `georoute` (шапка, несколько исполнителей) + `observation_point`
    (что отбирал, с фактической координатой). Маршрут применяется раньше точки (FK georoute_id),
    координата наблюдения проецируется в `observation_point.geom`. Этап 1 фичи маршрутов."""
    await _seed_device(async_session, ids)
    await async_session.flush()

    route_id, obs_id, exec2 = _uuid(), _uuid(), _uuid()
    photo = {"id": _uuid(), "name": "Точка.jpg", "sha256": hashlib.sha256(b"obs").hexdigest()}
    field_data = [
        {"change_id": _uuid(), "change": {
            "entity": "georoute", "entity_id": route_id, "project_id": ids.project_id,
            "base_version": 0, "source": "phone", "device_id": ids.device_id,
            "values": {
                "route_no": "2026-12-25 №1", "route_date": "2026-12-25", "status": "processing",
                "weather": "ясно", "goal": "съёмка", "conclusions": None,
                "started_at": "2026-12-25T08:30:00Z", "ended_at": "2026-12-25T11:00:00Z",
                "executors": [ids.executor_id, exec2],
            },
        }},
        {"change_id": _uuid(), "change": {
            "entity": "observation_point", "entity_id": obs_id, "project_id": ids.project_id,
            "base_version": 0, "source": "phone", "device_id": ids.device_id,
            "values": {
                "georoute_id": route_id, "point_no": 1,
                "form_definition_id": ids.form_definition_id,
                "documented_at": "2026-12-25T09:00:00+00:00", "description": "обнажение",
                "executors": [ids.executor_id],
                "values": {"_prognoz": {
                    "longitude": 92.81, "latitude": 56.02, "altitude": None, "accuracy": None,
                    "photos": [photo],
                }},
            },
        }},
    ]
    parts = _files(
        _manifest(ids, counts={"planned_point": 1, "georoute": 1, "observation_point": 1}),
        structure=_structure(ids), field_data=field_data, blobs={photo["sha256"]: b"obs"},
    )
    r = await _post(async_session, parts)
    assert r.status_code == 200, r.text
    assert [x["result"] for x in r.json()["results"]] == ["accepted", "accepted"]

    # маршрут: шапка + несколько исполнителей
    assert await _scalar(async_session,
                         "SELECT route_no FROM field_data.georoute WHERE id = :id",
                         id=route_id) == "2026-12-25 №1"
    assert await _scalar(async_session,
                         "SELECT array_length(executors, 1) FROM field_data.georoute WHERE id = :id",
                         id=route_id) == 2
    # точка наблюдения: привязана к маршруту, координата спроецирована в geom
    assert await _scalar(async_session,
                         "SELECT georoute_id::text FROM field_data.observation_point WHERE id = :id",
                         id=obs_id) == route_id
    assert await _scalar(async_session,
                         "SELECT description FROM field_data.observation_point WHERE id = :id",
                         id=obs_id) == "обнажение"
    lon = await _scalar(async_session,
                        "SELECT ST_X(geom) FROM field_data.observation_point WHERE id = :id",
                        id=obs_id)
    assert lon == pytest.approx(92.81)
    from app.field_data import georoutes

    pid = uuid.UUID(ids.project_id)
    assert await georoutes.list_routes(async_session, pid, [uuid.uuid4()]) == []
    route, = await georoutes.list_routes(async_session, pid, [uuid.UUID(exec2)])
    assert route.started_at.timestamp() == 1798187400
    assert route.ended_at.timestamp() - route.started_at.timestamp() == 9000
    point, = route.observations
    assert point.executors == [uuid.UUID(ids.executor_id)]
    assert point.documented_at.timestamp() - route.started_at.timestamp() == 1800
    assert point.description == "обнажение"
    assert (point.lon, point.lat) == (92.81, 56.02)
    # Без GPS точка не рисуется в GeoJSON, но остаётся в списке маршрута и проекта.
    no_gps = _uuid()
    second = {"change_id": _uuid(), "change": {
        **field_data[1]["change"], "entity_id": no_gps,
        "values": {**field_data[1]["change"]["values"], "point_no": 2,
                   "documented_at": "2026-12-25T10:00:00Z", "executors": [], "values": {}},
    }}
    response = await _post(async_session, _files(
        _manifest(replace(ids, package_id=_uuid())), field_data=[second]))
    assert response.status_code == 200, response.text
    route, = await georoutes.list_routes(async_session, pid, [uuid.UUID(exec2)])
    assert [str(p.id) for p in route.observations] == [obs_id, no_gps]
    assert route.observations[1].lon is None and route.observations[1].lat is None
    geo = await georoutes.route_geojson(async_session, uuid.UUID(route_id), None)
    observation, = geo["features"]
    assert observation["properties"]["photos"] == [photo]
    assert observation["properties"]["executors"] == [ids.executor_id]
    assert await _scalar(async_session, "SELECT observation_point_id::text FROM field_data.media "
                         "WHERE id = :id", id=photo["id"]) == obs_id


async def test_import_applies_track_and_builds_route_line(async_session, ids) -> None:
    """Этап 2: GPS-трек маршрута едет частью `tracks.jsonl` (шапка + полный ряд точек,
    `track.id` = `georoute.id`). Трек материализуется в `planning.track`/`track_point`, а
    `route_geojson` строит линию пути из реального трека (а не из порядка наблюдений)."""
    await _seed_device(async_session, ids)
    await async_session.flush()

    route_id = _uuid()
    field_data = [
        {"change_id": _uuid(), "change": {
            "entity": "georoute", "entity_id": route_id, "project_id": ids.project_id,
            "base_version": 0, "source": "phone", "device_id": ids.device_id,
            "values": {
                "route_no": "2026-12-25 №1", "route_date": "2026-12-25", "status": "processing",
                "executors": [ids.executor_id],
            },
        }},
    ]
    tracks = [{
        "id": route_id, "project_id": ids.project_id, "device_id": ids.device_id,
        "work_date": "2026-12-25", "executors": [ids.executor_id], "source": "phone",
        "started_at": "2026-12-25T09:00:00+00:00", "ended_at": "2026-12-25T09:05:00+00:00",
        "points": [
            {"recorded_at": "2026-12-25T09:00:00+00:00", "lon": 92.80, "lat": 56.00},
            {"recorded_at": "2026-12-25T09:02:00+00:00", "lon": 92.81, "lat": 56.01,
             "altitude_m": 310.0, "h_accuracy_m": 4.0},
            {"recorded_at": "2026-12-25T09:04:00+00:00", "lon": 92.82, "lat": 56.02},
        ],
    }]
    parts = _files(
        _manifest(ids, counts={"planned_point": 1, "georoute": 1, "track": 1}),
        structure=_structure(ids), field_data=field_data, tracks=tracks,
    )
    r = await _post(async_session, parts)
    assert r.status_code == 200, r.text

    # трек и все засечки материализовались
    assert await _scalar(async_session,
                         "SELECT source FROM planning.track WHERE id = :id", id=route_id) == "phone"
    assert await _scalar(async_session,
                         "SELECT count(*) FROM planning.track_point WHERE track_id = :id",
                         id=route_id) == 3

    # route_geojson: линия пути берётся из реального трека (3 точки), а не из наблюдений (их 0)
    from app.field_data import georoutes
    fc = await georoutes.route_geojson(async_session, uuid.UUID(route_id), None)
    line = next(f for f in fc["features"] if f["properties"]["kind"] == "route")
    assert line["geometry"]["type"] == "LineString"
    assert len(line["geometry"]["coordinates"]) == 3
    assert line["geometry"]["coordinates"][0] == pytest.approx([92.80, 56.00])


async def test_import_track_is_idempotent_on_replay(async_session, ids) -> None:
    """Повторная заливка того же трека (другой package_id) не задваивает точки: трек
    `ON CONFLICT (id) DO NOTHING`, точки — по (track_id, recorded_at)."""
    await _seed_device(async_session, ids)
    await async_session.flush()

    route_id = _uuid()
    field_data = [{"change_id": _uuid(), "change": {
        "entity": "georoute", "entity_id": route_id, "project_id": ids.project_id,
        "base_version": 0, "source": "phone", "device_id": ids.device_id,
        "values": {"route_no": "R1", "route_date": "2026-12-25", "status": "processing",
                   "executors": [ids.executor_id]},
    }}]
    track = {
        "id": route_id, "project_id": ids.project_id, "work_date": "2026-12-25",
        "executors": [ids.executor_id], "source": "phone",
        "points": [{"recorded_at": "2026-12-25T09:00:00+00:00", "lon": 92.80, "lat": 56.00},
                   {"recorded_at": "2026-12-25T09:02:00+00:00", "lon": 92.81, "lat": 56.01}],
    }
    r1 = await _post(async_session, _files(
        _manifest(ids, counts={"planned_point": 1, "georoute": 1, "track": 1}),
        structure=_structure(ids), field_data=field_data, tracks=[track]))
    assert r1.status_code == 200, r1.text

    # второй пакет: тот же трек, новый package_id (структура уже известна → пропускается)
    ids2 = replace(ids, package_id=_uuid())
    track.update(started_at="2026-12-25T09:00:00Z", ended_at="2026-12-25T10:00:00Z")
    r2 = await _post(async_session, _files(
        _manifest(ids2, counts={"track": 1}), tracks=[track]))
    from app.field_data import georoutes

    route, = await georoutes.list_routes(async_session, uuid.UUID(ids.project_id), None)
    assert (route.ended_at - route.started_at).total_seconds() == 3600
    assert r2.status_code == 200, r2.text
    assert await _scalar(async_session,
                         "SELECT count(*) FROM planning.track_point WHERE track_id = :id",
                         id=route_id) == 2


async def test_import_is_idempotent_by_package_id(async_session, ids) -> None:
    """Повтор того же package_id не применяется заново: status already_applied, тот же итог,
    карточка не задваивается."""
    await _seed_device(async_session, ids)
    await async_session.flush()
    parts = _files(_manifest(ids), structure=_structure(ids), field_data=_field_data(ids))

    first = await _post(async_session, parts)
    assert first.status_code == 200, first.text
    assert first.json()["status"] == "applied"

    second = await _post(async_session, parts)
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "already_applied"
    assert second.json()["results"] == first.json()["results"]

    count = await _scalar(async_session,
                          "SELECT count(*) FROM field_data.sampling_record WHERE id = :id",
                          id=ids.entity_id)
    assert count == 1


async def test_import_rejects_when_project_known(async_session, ids) -> None:
    """Проект известен, но точек и форм из пакета в нём нет → 409."""
    await _seed_device(async_session, ids)
    await _seed_project(async_session, ids)
    await async_session.flush()

    r = await _post(async_session, _files(_manifest(ids), structure=_structure(ids)))
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "project_exists"


async def test_import_rejects_missing_files(async_session, ids) -> None:
    """requires_files, которых нет в blob-хранилище → 409 + список недостающих; данные не пишутся."""
    await _seed_device(async_session, ids)
    await async_session.flush()
    absent = "ab" * 32
    parts = _files(_manifest(ids, requires_files=[absent]),
                   structure=_structure(ids), field_data=_field_data(ids))

    r = await _post(async_session, parts)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "missing_files"
    assert r.json()["detail"]["missing_files"] == [absent]
    assert await _scalar(async_session,
                         "SELECT count(*) FROM field_data.sampling_record WHERE id = :id",
                         id=ids.entity_id) == 0


async def test_import_accepts_required_inline_file(async_session, ids) -> None:
    """requires_files, удовлетворённый inline-частью file:<sha256>, пропускает пакет."""
    await _seed_device(async_session, ids)
    await async_session.flush()
    data = b"basemap-bytes"
    sha = hashlib.sha256(data).hexdigest()
    parts = _files(_manifest(ids, requires_files=[sha]),
                   structure=_structure(ids), field_data=_field_data(ids),
                   blobs={sha: data})

    r = await _post(async_session, parts)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "applied"


async def test_import_rejects_counts_mismatch(async_session, ids) -> None:
    """manifest.counts, расходящийся с фактическим числом строк, → 422 (битый пакет)."""
    await _seed_device(async_session, ids)
    await async_session.flush()
    parts = _files(_manifest(ids, counts={"planned_point": 5}),  # в структуре их 1
                   structure=_structure(ids), field_data=_field_data(ids))

    r = await _post(async_session, parts)
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == "counts_mismatch"
    assert await _scalar(async_session,
                         "SELECT count(*) FROM project.project WHERE id = :id",
                         id=ids.project_id) == 0


# --- повторный пакет: телефон не знает, что прошлый ZIP приняли ----------------
#
# Ответ на импорт файла до телефона не доходит, поэтому каждый следующий ZIP снова несёт
# структуру и карточки с base_version=0, но с новыми package_id и change_id.


async def _send(session: AsyncSession, ids: PackageIds, values: dict,
                *, structure: dict | None = None, **top) -> httpx.Response:
    """Очередной ZIP с телефона: та же карточка с полями `values`, новые id пакета и изменения."""
    fresh = replace(ids, package_id=_uuid(), change_id=_uuid())
    field_data = _field_data(fresh)
    field_data[0]["change"]["values"].update({"values": values, **top})
    return await _post(session, _files(
        _manifest(fresh), structure=structure or _structure(ids), field_data=field_data,
    ))


async def _desktop_edit(session: AsyncSession, ids: PackageIds, values: dict) -> None:
    """Правка карточки на десктопе между двумя ZIP: новая версия, источник desktop."""
    await session.execute(
        text("UPDATE field_data.sampling_record SET values = CAST(:v AS jsonb), "
             "last_source = 'desktop', record_version = record_version + 1 WHERE id = :id"),
        {"v": json.dumps(values), "id": ids.entity_id},
    )
    session.expire_all()


async def _values(session: AsyncSession, ids: PackageIds) -> dict:
    return await _scalar(session, "SELECT values FROM field_data.sampling_record WHERE id = :id",
                         id=ids.entity_id)


def _only_result(r: httpx.Response) -> tuple[str, int]:
    assert r.status_code == 200, r.text
    (res,) = r.json()["results"]
    return res["result"], res["new_version"]


async def test_repeated_package_updates_record(async_session, ids) -> None:
    """Второй ZIP с той же структурой не отклоняется, а изменённая карточка обновляется."""
    await _seed_device(async_session, ids)
    assert _only_result(await _send(async_session, ids, {"depth_m": 1.5})) == ("accepted", 1)
    assert _only_result(await _send(async_session, ids, {"depth_m": 2.0})) == ("accepted", 2)
    assert await _values(async_session, ids) == {"depth_m": 2.0}


async def test_repeated_package_without_changes_keeps_version(async_session, ids) -> None:
    await _seed_device(async_session, ids)
    await _send(async_session, ids, {"depth_m": 1.5})
    assert _only_result(await _send(async_session, ids, {"depth_m": 1.5})) == ("accepted", 1)


async def test_repeated_package_returns_previous_value(async_session, ids) -> None:
    """Геолог поменял значение и вернул прежнее: это правка, а не «поле не трогали»."""
    await _seed_device(async_session, ids)
    for depth in (1.5, 2.0, 1.5):
        await _send(async_session, ids, {"depth_m": depth})
    assert await _values(async_session, ids) == {"depth_m": 1.5}


async def test_repeated_package_keeps_desktop_edit(async_session, ids) -> None:
    """Поле, которое меняли только на десктопе, остаётся десктопным и конфликта не даёт."""
    await _seed_device(async_session, ids)
    await _send(async_session, ids, {"depth_m": 1.5, "color": "Бурый"})
    await _desktop_edit(async_session, ids, {"depth_m": 1.5, "color": "Серый"})

    r = await _send(async_session, ids, {"depth_m": 2.0, "color": "Бурый"})
    assert _only_result(r) == ("accepted", 3)
    assert await _values(async_session, ids) == {"depth_m": 2.0, "color": "Серый"}
    # и следующий ZIP правку десктопа тоже не затирает
    await _send(async_session, ids, {"depth_m": 3.0, "color": "Бурый"})
    assert await _values(async_session, ids) == {"depth_m": 3.0, "color": "Серый"}


async def test_repeated_record_is_sent_back_by_pull(async_session, ids) -> None:
    """Телефон правок не внёс, но десктоп внёс: версия та же, а pull снова отдаёт карточку,
    иначе телефон правил бы её от текущей версии со старыми значениями."""
    seq_sql = "SELECT server_seq FROM field_data.sampling_record WHERE id = :id"
    await _seed_device(async_session, ids)
    await _send(async_session, ids, {"color": "Бурый"})
    await _desktop_edit(async_session, ids, {"color": "Серый"})
    seen = await _scalar(async_session, seq_sql, id=ids.entity_id)

    assert _only_result(await _send(async_session, ids, {"color": "Бурый"})) == ("accepted", 2)
    assert await _values(async_session, ids) == {"color": "Серый"}
    assert await _scalar(async_session, seq_sql, id=ids.entity_id) > seen


async def test_repeated_package_records_conflict(async_session, ids) -> None:
    """Одно поле меняли обе стороны: выигрывает телефон, значение десктопа — в конфликтах."""
    await _seed_device(async_session, ids)
    await _send(async_session, ids, {"depth_m": 1.5})
    await _desktop_edit(async_session, ids, {"depth_m": 1.8})

    assert _only_result(await _send(async_session, ids, {"depth_m": 2.0})) == ("merged", 3)
    assert await _values(async_session, ids) == {"depth_m": 2.0}
    assert await _scalar(async_session,
                         "SELECT lost_value FROM field_data.sync_conflict WHERE entity_id = :id "
                         "AND lost_source = 'desktop'", id=ids.entity_id) == 1.8


async def test_repeated_package_marks_not_sampled(async_session, ids) -> None:
    await _seed_device(async_session, ids)
    await _send(async_session, ids, {})
    r = await _send(async_session, ids, {}, status="not_sampled", not_sampled_reason="Скала")
    assert _only_result(r) == ("accepted", 2)
    assert await _scalar(async_session,
                         "SELECT not_sampled_reason FROM field_data.sampling_record "
                         "WHERE id = :id AND status = 'not_sampled'", id=ids.entity_id) == "Скала"


async def test_repeated_package_with_other_points_rejected(async_session, ids) -> None:
    """Сеть на телефоне перестроили: таких точек на сервере нет → 409, как и раньше."""
    await _seed_device(async_session, ids)
    await _send(async_session, ids, {"depth_m": 1.5})
    rebuilt = _structure(replace(ids, planned_point_id=_uuid()))

    r = await _send(async_session, ids, {"depth_m": 2.0}, structure=rebuilt)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "project_exists"


async def test_repeated_package_tolerates_form_change(async_session, ids) -> None:
    """Обновление приложения сменило представление формы (label/select → name/list). Повторный
    пакет того же проекта (те же точки) НЕ отклоняется — карточка применяется. Регресс к багу
    «импортировал проект, изменения не применились»."""
    await _seed_device(async_session, ids)
    old_form = _structure(ids)
    old_form["form_definitions"][0]["fields"] = [
        {"id": "color", "label": "Цвет", "type": "select", "options": ["Бурый"]}
    ]
    first = await _post(
        async_session, _files(_manifest(ids), structure=old_form, field_data=_field_data(ids))
    )
    assert first.status_code == 200, first.text

    new_form = _structure(ids)
    new_form["form_definitions"][0]["fields"] = [
        {"id": "color", "name": "Цвет", "type": "list", "options": ["Бурый"], "order": 0}
    ]
    r = await _send(async_session, ids, {"depth_m": 2.0}, structure=new_form)
    assert _only_result(r) == ("accepted", 2)
    assert (await _values(async_session, ids))["depth_m"] == 2.0


# --- ZIP-пакет (офлайн/USB): разбор примера read_package_zip -------------------


def test_read_package_zip_parses_sample() -> None:
    """Пример ZIP (sample_package) разбирается в PackageRequest: шапка + 1 полевая запись."""
    from app.sync.package.reader import read_package_zip
    from app.sync import sample_package as sp

    class _FakeBlobs:
        def append(self, *a):  # noqa: ANN001
            return 0
        def finalize(self, *a):  # noqa: ANN001
            return ("", 0)

    pkg = read_package_zip(sp.sample_package_zip_bytes(), _FakeBlobs())
    assert str(pkg.manifest.project_id) == sp.IDS["project"]
    assert pkg.manifest.counts.get("sampling_record") == 1
    assert len(pkg.field_data) == 1
    assert pkg.field_data[0].change.entity == "sampling_record"
    assert str(pkg.field_data[0].change.entity_id) == sp.IDS["record"]


def test_read_package_zip_rejects_non_zip() -> None:
    from app.sync.package.reader import read_package_zip
    import pytest
    with pytest.raises(ValueError):
        read_package_zip(b"not a zip", None)


def test_write_package_zip_roundtrips_through_reader() -> None:
    """`write_package_zip` → `read_package_zip` сохраняет шапку и полевые записи (format_v1)."""
    from app.sync.package.reader import read_package_zip
    from app.sync.package.writer import write_package_zip
    from app.sync import sample_package as sp

    class _FakeBlobs:
        def append(self, *a):  # noqa: ANN001
            return 0
        def finalize(self, *a):  # noqa: ANN001
            return ("", 0)

    original = read_package_zip(sp.sample_package_zip_bytes(), _FakeBlobs())
    roundtripped = read_package_zip(write_package_zip(original), _FakeBlobs())
    assert roundtripped.manifest.package_id == original.manifest.package_id
    assert str(roundtripped.manifest.project_id) == sp.IDS["project"]
    assert len(roundtripped.field_data) == 1
    assert str(roundtripped.field_data[0].change.entity_id) == sp.IDS["record"]
