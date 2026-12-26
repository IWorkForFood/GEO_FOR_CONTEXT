"""Сценарии модуля planning (§7): контур, сеть, профили, точки, назначения, треки.

Работают с ORM напрямую (`planning/models.py`). Построение сети — `build_grid()`:
зовёт чистый `grid/algorithm_v<N>.py` и сохраняет точки. После `grid.confirmed_at`
параметры сети не меняются. Проектную точку с записями отбора удалить нельзя — это
держит внешний ключ `sampling_record.planned_point_id` (§7).

ОБЪЁМ ЭТОГО ЗАХОДА: создание структуры из пакета (`sync.services.import_package`) —
contour / grid / profile / planned_point. Геометрия приходит GeoJSON и кладётся через
`geoalchemy2.shape.from_shape(... srid=4326)`. Построение сети и импорт из файлов — дальше.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Any
from uuid import UUID

from geoalchemy2.elements import WKBElement
from geoalchemy2.shape import from_shape
from shapely.geometry import shape
import json

from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.planning.models import (
    BasemapORM,
    ContourORM,
    ContourSource,
    GridORM,
    PlannedPointORM,
    PointOrigin,
    ProfileORM,
    TrackORM,
    TrackPointORM,
    TrackSource,
)

# TODO (next pass): build_grid (algorithm_v<N>.build + сохранение точек); import_contour
# (importers.read_contour); get_planned_point; list_points; list_assigned.

# Сущности planning, которые показываем в обзоре проекта (тип → ORM, [фильтр «не удалён»]).
# У contour/grid/basemap нет мягкого удаления; у profile/planned_point/track — есть.
_OVERVIEW_ENTITIES: tuple[tuple[str, type, Any], ...] = (
    ("contour", ContourORM, None),
    ("grid", GridORM, None),
    ("profile", ProfileORM, ProfileORM.deleted_at),
    ("planned_point", PlannedPointORM, PlannedPointORM.deleted_at),
    ("basemap", BasemapORM, None),
    ("track", TrackORM, TrackORM.deleted_at),
)


async def list_project_entities(
    session: AsyncSession, project_ids: Sequence[UUID]
) -> dict[UUID, list[tuple[str, UUID]]]:
    """Сущности planning по каждому проекту: project_id → [(тип, id), ...] (порт PlanningSink).

    По одному запросу на тип (project_id IN ...), мягко удалённые строки пропускаем.
    """
    result: dict[UUID, list[tuple[str, UUID]]] = {pid: [] for pid in project_ids}
    if not project_ids:
        return result
    for entity_type, orm, deleted_col in _OVERVIEW_ENTITIES:
        stmt = select(orm.project_id, orm.id).where(orm.project_id.in_(project_ids))
        if deleted_col is not None:
            stmt = stmt.where(deleted_col.is_(None))
        for project_id, entity_id in await session.execute(stmt):
            result[project_id].append((entity_type, entity_id))
    return result


def _geom(geojson: Mapping[str, Any]) -> WKBElement:
    """GeoJSON-геометрия → WKBElement(srid=4326) для вставки в столбец geometry (§6.6)."""
    return from_shape(shape(geojson), srid=4326)


async def create_contour(session: AsyncSession, data: Mapping[str, Any]) -> None:
    """Создать planning.contour из `ContourV1` (geom — GeoJSON MultiPolygon)."""
    session.add(
        ContourORM(
            id=data["id"],
            project_id=data["project_id"],
            geom=_geom(data["geom"]),
            source=ContourSource(data["source"]),
            source_file=data.get("source_file"),
        )
    )


async def create_grid(session: AsyncSession, data: Mapping[str, Any]) -> None:
    """Создать planning.grid из `GridV1` (start_point — GeoJSON Point)."""
    session.add(
        GridORM(
            id=data["id"],
            project_id=data["project_id"],
            contour_id=data["contour_id"],
            profile_step_m=data["profile_step_m"],
            picket_step_m=data["picket_step_m"],
            azimuth_deg=data["azimuth_deg"],
            start_point=_geom(data["start_point"]),
            algorithm_version=data["algorithm_version"],
        )
    )


async def create_profile(session: AsyncSession, data: Mapping[str, Any]) -> None:
    """Создать planning.profile из `ProfileV1` (ровно один из grid_id/upload_id)."""
    session.add(
        ProfileORM(
            id=data["id"],
            project_id=data["project_id"],
            grid_id=data.get("grid_id"),
            upload_id=data.get("upload_id"),
            profile_no=data["profile_no"],
            name=data["name"],
        )
    )


async def create_basemap(session: AsyncSession, data: Mapping[str, Any]) -> None:
    """Создать planning.basemap (подложка). Файл тайлов адресуется по `sha256` и должен
    быть залит заранее (`PUT /sync/files/{sha256}`); `storage_path` — путь-соглашение блоба.
    `extent` — опциональный GeoJSON Polygon (охват подложки), `id` генерит БД."""
    session.add(
        BasemapORM(
            project_id=data["project_id"],
            name=data["name"],
            format=data["format"],
            storage_path=data["storage_path"],
            sha256=data["sha256"],
            size_bytes=data["size_bytes"],
            extent=_geom(data["extent"]) if data.get("extent") else None,
        )
    )


async def create_planned_point(session: AsyncSession, data: Mapping[str, Any]) -> None:
    """Создать planning.planned_point из `PlannedPointV1` (geom — GeoJSON Point)."""
    session.add(
        PlannedPointORM(
            id=data["id"],
            profile_id=data["profile_id"],
            project_id=data["project_id"],
            name=data["name"],
            profile_no=data["profile_no"],
            picket_no=data["picket_no"],
            origin=PointOrigin(data["origin"]),
            geom=_geom(data["geom"]),
        )
    )


async def create_track(session: AsyncSession, data: Mapping[str, Any]) -> None:
    """Создать planning.track + track_point из `TrackV1` (Этап 2, GPS-трек маршрута).

    При повторе дополняем только отсутствующие границы времени (например, после завершения
    маршрута, отправленного в процессе работы), точки — `ON CONFLICT (track_id, recorded_at) DO
    NOTHING` (повторные засечки отбрасываются). `id` трека = `georoute.id`, поэтому линия
    пути находится по id маршрута. Геометрия точки — POINT(srid=4326) из lon/lat (WGS 84).
    `executors` — alias-id (резолв на чтении, как у field_data). `source` всегда из набора
    `TrackSource` (phone/upload). Пустой список точек допустим (трек без засечек).
    """
    await session.execute(
        pg_insert(TrackORM.__table__)
        .values(
            id=data["id"],
            project_id=data["project_id"],
            device_id=data.get("device_id"),
            work_date=date.fromisoformat(data["work_date"]),
            executors=[UUID(str(e)) for e in data.get("executors", [])],
            name=data.get("name"),
            source=TrackSource(data.get("source", "phone")).value,
            started_at=_dt(data.get("started_at")),
            ended_at=_dt(data.get("ended_at")),
        )
        .on_conflict_do_update(
            index_elements=["id"],
            set_={
                "started_at": func.coalesce(TrackORM.started_at, _dt(data.get("started_at"))),
                "ended_at": func.coalesce(TrackORM.ended_at, _dt(data.get("ended_at"))),
            },
            where=(TrackORM.project_id == data["project_id"]) & (
                (TrackORM.started_at.is_(None) & (data.get("started_at") is not None))
                | (TrackORM.ended_at.is_(None) & (data.get("ended_at") is not None))
            ),
        )
    )
    points = data.get("points", [])
    if points:
        await session.execute(
            pg_insert(TrackPointORM.__table__)
            .values(
                [
                    {
                        "track_id": data["id"],
                        "recorded_at": _dt(p["recorded_at"]),
                        "geom": _geom({"type": "Point", "coordinates": [p["lon"], p["lat"]]}),
                        "altitude_m": p.get("altitude_m"),
                        "h_accuracy_m": p.get("h_accuracy_m"),
                    }
                    for p in points
                ]
            )
            .on_conflict_do_nothing(index_elements=["track_id", "recorded_at"])
        )


def _dt(value: str | None) -> datetime | None:
    """ISO-datetime → datetime; None → None (для started_at/ended_at/recorded_at)."""
    return datetime.fromisoformat(value) if value else None


async def list_planned_points(
    session: AsyncSession, project_id: UUID
) -> list[PlannedPointORM]:
    """Проектные точки проекта (не удалённые), по профилю и пикету — для экрана просмотра."""
    rows = await session.scalars(
        select(PlannedPointORM)
        .where(PlannedPointORM.project_id == project_id, PlannedPointORM.deleted_at.is_(None))
        .order_by(PlannedPointORM.profile_no, PlannedPointORM.picket_no)
    )
    return list(rows)


async def project_geojson(session: AsyncSession, project_id: UUID) -> dict[str, Any]:
    """FeatureCollection проекта для карты: контур(ы) + проектные точки (геометрия в GeoJSON).

    Геометрия отдаётся через `ST_AsGeoJSON` (WGS 84). `kind` в properties различает
    `contour`/`point`. Используется экраном просмотра проекта (MapLibre).
    """
    features: list[dict[str, Any]] = []
    contours = await session.execute(
        select(ContourORM.id, func.ST_AsGeoJSON(ContourORM.geom)).where(
            ContourORM.project_id == project_id
        )
    )
    for cid, gj in contours:
        features.append(
            {"type": "Feature", "properties": {"kind": "contour", "id": str(cid)},
             "geometry": json.loads(gj)}
        )
    # Статус точки берём из её карточки опробования (field_data.sampling_record) raw-SQL
    # join'ом — чтобы planning не импортировал field_data (кросс-доменная связь только по SQL).
    # Приоритет при нескольких карточках: sampled → not_sampled → in_progress; нет карточки → planned.
    points = await session.execute(
        text(
            """
            SELECT pp.id::text AS id, pp.name AS name, ST_AsGeoJSON(pp.geom) AS gj,
                   COALESCE((
                     SELECT sr.status::text FROM field_data.sampling_record sr
                     WHERE sr.planned_point_id = pp.id
                     ORDER BY (CASE sr.status WHEN 'sampled' THEN 0 WHEN 'not_sampled' THEN 1 ELSE 2 END)
                     LIMIT 1), 'planned') AS status
            FROM planning.planned_point pp
            WHERE pp.project_id = :pid AND pp.deleted_at IS NULL
            """
        ),
        {"pid": str(project_id)},
    )
    for row in points:
        features.append(
            {"type": "Feature",
             "properties": {"kind": "point", "id": row.id, "name": row.name, "status": row.status},
             "geometry": json.loads(row.gj)}
        )
    return {"type": "FeatureCollection", "features": features}


async def update_planned_point(
    session: AsyncSession, point_id: UUID, fields: Mapping[str, Any]
) -> PlannedPointORM | None:
    """Частичная правка проектной точки на десктопе (`name` и/или координаты `lon`/`lat`).
    None → точки нет / удалена.

    Перенос точки: `lon`+`lat` (WGS 84) → новый `geom` POINT(srid=4326). Томбстоун
    (`deleted_at`) не правим. `server_seq`/`updated_at` поднимает триггер `sync.touch`
    (изменение уедет на телефоны) — перечитываем после flush.
    """
    point = await session.get(PlannedPointORM, point_id)
    if point is None or point.deleted_at is not None:
        return None
    if fields.get("name") is not None:
        point.name = fields["name"]
    if fields.get("lon") is not None and fields.get("lat") is not None:
        point.geom = _geom({"type": "Point", "coordinates": [fields["lon"], fields["lat"]]})
    await session.flush()
    await session.refresh(point, ["server_seq", "updated_at"])
    return point
