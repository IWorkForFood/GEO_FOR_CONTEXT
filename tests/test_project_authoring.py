"""Поведенческие тесты `POST /projects` — создание проекта с десктопа (Вариант A).

Проверяют сквозной путь через DIP-проводку: роут в project → оркестрация
`project/structure.py` (зависит от порта) → `PlanningAdapter` из `app.state.planning_sink`
→ planning.services. Обработчик делит транзакцию с проверками через
`dependency_overrides[get_session]` + ASGITransport (как push/pull), всё откатывается.

Auth подменяется (`get_current_user`), blob-хранилище — фейковое (тайлы подложек).
"""

from __future__ import annotations

import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.deps import get_current_user
from app.accounts.schemas import UserDTO
from app.accounts.security import verify_password
from app.db import get_session
from app.main import create_app


def _uuid() -> str:
    return str(uuid.uuid4())


def _user() -> UserDTO:
    # Роль реальная (есть в сидах прав): `GET /projects` теперь проверяет область
    # права `project:read`. Старший геолог видит все проекты (scope=all).
    return UserDTO(
        id=uuid.uuid4(), login="geolog", role_code="senior_geologist",
        is_active=True, must_change_pw=False,
    )


class _FakeBlobs:
    """Минимальный BlobStore для теста: знает только, какие sha уже «залиты»."""

    def __init__(self, present: set[str] | None = None) -> None:
        self._present = present or set()

    def has(self, sha256: str) -> bool:
        return sha256 in self._present

    def received(self, sha256: str) -> int:
        return 0


_MULTIPOLYGON = {
    "type": "MultiPolygon",
    "coordinates": [[[[60, 55], [60, 56], [61, 56], [61, 55], [60, 55]]]],
}

_POINT = {"type": "Point", "coordinates": [60.5, 55.5]}

# Самопересекающийся («восьмёрка») контур — невалиден по OGC (ST_IsValid = false),
# БД отвергла бы его CHECK-ограничением contour_geom_check.
_BOWTIE = {
    "type": "MultiPolygon",
    "coordinates": [[[[60, 55], [61, 56], [61, 55], [60, 56], [60, 55]]]],
}


def _project_body(project_id: str, **overrides) -> dict:
    project = {
        "id": project_id,
        "name": "Участок Северный",
        "mode": "geochemical",
        "site_name": "Северный",
        "timezone": "Asia/Yekaterinburg",
        "crs": "WGS84_UTM",
        "utm_zone": 41,
    }
    project.update(overrides.pop("project", {}))
    body = {"project": project}
    body.update(overrides)
    return body


async def _post_projects(
    async_session: AsyncSession,
    body: dict,
    *,
    blobs: _FakeBlobs | None = None,
    repair: bool = False,
) -> httpx.Response:
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_current_user] = _user
    if blobs is not None:
        app.state.blobs = blobs

    params = {"repair_geometry": "true"} if repair else None
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        return await ac.post("/projects", json=body, params=params)


async def _get_projects(async_session: AsyncSession) -> httpx.Response:
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_current_user] = _user

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        return await ac.get("/projects")


async def _post_employee(async_session: AsyncSession, project_id: str, body: dict) -> httpx.Response:
    app = create_app()

    async def _override_session():
        yield async_session

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_current_user] = _user

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as ac:
        return await ac.post(f"/projects/{project_id}/employees", json=body)


async def _scalar(session: AsyncSession, sql: str, **params):
    return (await session.execute(text(sql), params)).first()


# --- создание ----------------------------------------------------------------


async def test_create_minimal_project(async_session) -> None:
    """Только шапка → 201, строка project.project с created_on=desktop."""
    pid = _uuid()
    r = await _post_projects(async_session, _project_body(pid))

    assert r.status_code == 201, r.text
    assert r.json() == {"project_id": pid, "status": "created"}
    row = await _scalar(
        async_session,
        "SELECT name, created_on::text, site_name FROM project.project WHERE id = :id",
        id=pid,
    )
    assert row is not None
    assert row[0] == "Участок Северный"
    assert row[1] == "desktop"
    assert row[2] == "Северный"


async def test_work_day_start_default_and_custom(async_session) -> None:
    """work_day_start: по умолчанию 07:00, иначе берётся из тела (настраиваемое начало дня)."""
    pid_default = _uuid()
    assert (await _post_projects(async_session, _project_body(pid_default))).status_code == 201
    row = await _scalar(
        async_session,
        "SELECT work_day_start::text FROM project.project WHERE id=:id",
        id=pid_default,
    )
    assert row[0] == "07:00:00"

    pid_custom = _uuid()
    r = await _post_projects(
        async_session, _project_body(pid_custom, project={"work_day_start": "06:30"})
    )
    assert r.status_code == 201, r.text
    row = await _scalar(
        async_session,
        "SELECT work_day_start::text FROM project.project WHERE id=:id",
        id=pid_custom,
    )
    assert row[0] == "06:30:00"


async def test_add_new_employee_to_project(async_session) -> None:
    """POST /employees с full_name → новый confirmed-исполнитель + действующая связь с проектом."""
    pid = _uuid()
    assert (await _post_projects(async_session, _project_body(pid))).status_code == 201

    r = await _post_employee(async_session, pid, {"full_name": "Иванов И.И.", "position": "геолог"})
    assert r.status_code == 201, r.text
    emp_id = r.json()["employee_id"]
    assert r.json()["status"] == "added"

    emp = await _scalar(
        async_session,
        "SELECT full_name, position, status::text FROM project.employee WHERE id=:i",
        i=emp_id,
    )
    assert emp == ("Иванов И.И.", "геолог", "confirmed")
    link = await _scalar(
        async_session,
        "SELECT removed_at FROM project.project_employee WHERE project_id=:p AND employee_id=:e",
        p=pid, e=emp_id,
    )
    assert link is not None and link[0] is None     # связь действующая


async def test_add_existing_employee_is_idempotent(async_session) -> None:
    """Повторное добавление того же employee_id не плодит связи и не падает."""
    pid = _uuid()
    assert (await _post_projects(async_session, _project_body(pid))).status_code == 201
    emp_id = (await _post_employee(async_session, pid, {"full_name": "Петров П.П."})).json()["employee_id"]

    r = await _post_employee(async_session, pid, {"employee_id": emp_id})
    assert r.status_code == 201, r.text
    cnt = await _scalar(
        async_session,
        "SELECT count(*) FROM project.project_employee WHERE project_id=:p AND employee_id=:e",
        p=pid, e=emp_id,
    )
    assert cnt[0] == 1


async def test_add_employee_unknown_project_404(async_session) -> None:
    """Исполнитель на несуществующий проект → 404 project_not_found."""
    r = await _post_employee(async_session, _uuid(), {"full_name": "Кто-то"})
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "project_not_found"


async def test_add_employee_unknown_employee_404(async_session) -> None:
    """Связать с несуществующим employee_id → 404 employee_not_found."""
    pid = _uuid()
    assert (await _post_projects(async_session, _project_body(pid))).status_code == 201
    r = await _post_employee(async_session, pid, {"employee_id": _uuid()})
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "employee_not_found"


async def test_add_employee_requires_name_or_id_422(async_session) -> None:
    """Пустое тело (ни full_name, ни employee_id) → 422 (валидация схемы)."""
    pid = _uuid()
    assert (await _post_projects(async_session, _project_body(pid))).status_code == 201
    r = await _post_employee(async_session, pid, {})
    assert r.status_code == 422


async def test_create_full_structure(async_session) -> None:
    """Проект + форма + контур + подложка (тайл залит) → 201, все строки на месте.

    Контур/подложка идут через порт PlanningSink → PlanningAdapter (DIP-путь)."""
    pid = _uuid()
    sha = "ab" * 32
    body = _project_body(
        pid,
        form_definitions=[{"id": _uuid(), "scope": "sampling_point", "version_no": 1,
                           "fields": [{"key": "lithology", "type": "text"}]}],
        contours=[{"id": _uuid(), "geom": _MULTIPOLYGON, "source": "GPX"}],
        basemaps=[{"name": "Топо", "format": "MBTiles", "sha256": sha, "size_bytes": 123}],
    )

    r = await _post_projects(async_session, body, blobs=_FakeBlobs(present={sha}))

    assert r.status_code == 201, r.text
    assert (await _scalar(async_session,
            "SELECT count(*) FROM project.form_definition WHERE project_id=:p", p=pid))[0] == 1
    assert (await _scalar(async_session,
            "SELECT count(*) FROM planning.contour WHERE project_id=:p", p=pid))[0] == 1
    bm = await _scalar(async_session,
            "SELECT storage_path, sha256 FROM planning.basemap WHERE project_id=:p", p=pid)
    assert bm is not None
    assert bm[0] == f"files/{sha}"      # storage_path — путь-соглашение блоба
    assert bm[1] == sha


async def test_create_with_network_and_points(async_session) -> None:
    """Проект + контур + сеть + профиль + проектные точки → 201, все строки на месте.

    Точки задаются на десктопе и публикуются вместе со структурой (FK-цепочка
    planned_point → profile → grid → contour, одна транзакция)."""
    pid = _uuid()
    contour_id, grid_id, profile_id = _uuid(), _uuid(), _uuid()
    point_id = _uuid()
    body = _project_body(
        pid,
        contours=[{"id": contour_id, "geom": _MULTIPOLYGON, "source": "GPX"}],
        grids=[{"id": grid_id, "contour_id": contour_id, "profile_step_m": 100,
                "picket_step_m": 20, "azimuth_deg": 45, "start_point": _POINT,
                "algorithm_version": "v1"}],
        profiles=[{"id": profile_id, "grid_id": grid_id, "profile_no": 1, "name": "P1"}],
        planned_points=[{"id": point_id, "profile_id": profile_id, "name": "1/1",
                         "profile_no": 1, "picket_no": 1, "origin": "grid", "geom": _POINT}],
    )

    r = await _post_projects(async_session, body)

    assert r.status_code == 201, r.text
    for table, _id in (("planning.grid", grid_id), ("planning.profile", profile_id),
                        ("planning.planned_point", point_id)):
        row = await _scalar(async_session, f"SELECT 1 FROM {table} WHERE id=:i", i=_id)
        assert row is not None, table
    pt = await _scalar(
        async_session,
        "SELECT profile_id, project_id, picket_no FROM planning.planned_point WHERE id=:i",
        i=point_id,
    )
    assert str(pt[0]) == profile_id      # точка держит FK на свой профиль
    assert str(pt[1]) == pid             # project_id проставлен из project.id
    assert pt[2] == 1


async def test_edit_code_stored_hashed(async_session) -> None:
    """edit_code (право редактировать) сохраняется argon2-хешем, не plaintext."""
    pid = _uuid()
    r = await _post_projects(async_session, _project_body(pid, project={"edit_code": "7788"}))
    assert r.status_code == 201, r.text
    row = await _scalar(
        async_session, "SELECT edit_code_hash FROM project.project WHERE id=:id", id=pid
    )
    assert row[0] is not None
    assert row[0] != "7788"                    # не хранится в открытом виде
    assert verify_password("7788", row[0])     # но проверяется


# --- обзор --------------------------------------------------------------------


async def test_list_projects_overview(async_session) -> None:
    """GET /projects: шапка + плоский список сущностей (project + planning через порт)."""
    pid = _uuid()
    form_id = _uuid()
    contour_id = _uuid()
    sha = "ef" * 32
    body = _project_body(
        pid,
        form_definitions=[{"id": form_id, "scope": "sampling_point", "version_no": 1, "fields": []}],
        contours=[{"id": contour_id, "geom": _MULTIPOLYGON, "source": "GPX"}],
        basemaps=[{"name": "Топо", "format": "MBTiles", "sha256": sha, "size_bytes": 10}],
    )
    assert (await _post_projects(async_session, body, blobs=_FakeBlobs(present={sha}))).status_code == 201

    r = await _get_projects(async_session)
    assert r.status_code == 200, r.text

    overview = next(p for p in r.json() if p["id"] == pid)
    assert overview["name"] == "Участок Северный"
    assert overview["created_on"] == "desktop"

    entities = {(e["type"], e["id"]) for e in overview["entities"]}
    assert ("form_definition", form_id) in entities
    assert ("contour", contour_id) in entities
    # подложка (basemap) есть, её id генерит БД — проверяем по типу
    assert any(t == "basemap" for t, _ in entities)


async def test_list_projects_empty(async_session) -> None:
    """Пустой сервер → 200 и пустой список (без падений на пустом project_ids)."""
    r = await _get_projects(async_session)
    assert r.status_code == 200, r.text
    assert r.json() == []


# --- отказы ------------------------------------------------------------------


async def test_duplicate_project_409(async_session) -> None:
    """Повторный project.id → 409 project_exists (создание, не обновление)."""
    pid = _uuid()
    r1 = await _post_projects(async_session, _project_body(pid))
    assert r1.status_code == 201, r1.text

    r2 = await _post_projects(async_session, _project_body(pid))
    assert r2.status_code == 409
    assert r2.json()["detail"]["code"] == "project_exists"


async def test_missing_basemap_tile_409(async_session) -> None:
    """Тайл подложки не залит заранее → 409 missing_files со списком sha."""
    pid = _uuid()
    sha = "cd" * 32
    body = _project_body(
        pid, basemaps=[{"name": "T", "format": "PMTiles", "sha256": sha, "size_bytes": 1}]
    )

    r = await _post_projects(async_session, body, blobs=_FakeBlobs(present=set()))

    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["code"] == "missing_files"
    assert detail["missing_files"] == [sha]
    # проект не создан (одна транзакция откатилась на отказе)
    assert await _scalar(async_session, "SELECT 1 FROM project.project WHERE id=:id", id=pid) is None


async def test_invalid_contour_returns_422(async_session) -> None:
    """Самопересекающийся контур → 422 contour_invalid (а не 500 от CHECK в БД)."""
    pid = _uuid()
    contour_id = _uuid()
    body = _project_body(
        pid, contours=[{"id": contour_id, "geom": _BOWTIE, "source": "GPX"}]
    )

    r = await _post_projects(async_session, body)

    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert detail["code"] == "contour_invalid"
    assert detail["invalid_contours"][0]["contour_id"] == contour_id
    assert detail["invalid_contours"][0]["reason"]      # есть причина
    # проект не создан (fail-fast до вставки)
    assert await _scalar(async_session, "SELECT 1 FROM project.project WHERE id=:id", id=pid) is None


async def test_invalid_contour_repaired_with_opt_in(async_session) -> None:
    """С ?repair_geometry=true самопересекающийся контур чинится → 201, геометрия валидна в БД."""
    pid = _uuid()
    contour_id = _uuid()
    body = _project_body(
        pid, contours=[{"id": contour_id, "geom": _BOWTIE, "source": "GPX"}]
    )

    r = await _post_projects(async_session, body, repair=True)

    assert r.status_code == 201, r.text
    row = await _scalar(
        async_session,
        "SELECT ST_IsValid(geom) FROM planning.contour WHERE id=:id",
        id=contour_id,
    )
    assert row is not None and row[0] is True       # починенный контур валиден для БД


def test_requires_auth() -> None:
    """Без Bearer-токена ручка не пускает (HTTPBearer)."""
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    r = client.post("/projects", json=_project_body(_uuid()))
    assert r.status_code in (401, 403)
