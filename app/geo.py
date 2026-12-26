"""Работа с геометрией (AGENT_MODELS §6.6).

Геометрия в БД — всегда WGS 84 (`Geometry("POINT"/"POLYGON", srid=4326)`).
В сервисы и чистые функции передаётся как Shapely-объект. UTM и ГСК-2011 в БД
НЕ хранятся (§11); пересчёт WGS 84 → UTM/ГСК-2011 делается здесь только при
выводе (`project.crs` говорит, в какой системе показывать и выгружать).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from shapely.geometry import MultiPolygon, mapping, shape
from shapely.geometry.base import BaseGeometry
from shapely.validation import explain_validity, make_valid

# TODO: to_shapely(wkb) -> shapely.geometry.base.BaseGeometry
# TODO: from_shapely(geom) -> WKBElement (srid=4326)
# TODO: wgs84_to_utm(geom), wgs84_to_gsk2011(geom) -> shapely (вычисление при выводе, не хранение)


class GeometryRepairError(ValueError):
    """Геометрию не удалось привести к валидному полигону (нет полигональной части)."""


def invalid_reason(geom_geojson: Mapping[str, Any]) -> str | None:
    """`None`, если геометрия валидна по OGC; иначе человекочитаемая причина.

    Проверка идёт через GEOS (`shapely.is_valid`) — тем же движком, что и
    `ST_IsValid` в PostGIS, поэтому согласуется с CHECK-ограничением на `contour.geom`
    (schema_v4.sql): что отвергнет БД, то же забракует и здесь — до вставки.
    """
    geom = shape(geom_geojson)
    if geom.is_valid:
        return None
    return explain_validity(geom)


def repair_to_multipolygon(geom_geojson: Mapping[str, Any]) -> dict[str, Any]:
    """Починить невалидную геометрию до валидного `MultiPolygon` (GeoJSON).

    Использует GEOS `MakeValid` (как `ST_MakeValid`): самопересечение «восьмёрки»
    распадается на несколько простых полигонов, после чего собираем из полигональных
    частей `MultiPolygon` (тип колонки `contour.geom`). Непригодные для контура части
    (линии/точки, возникающие при починке) отбрасываем. Если полигональной части не
    осталось — `GeometryRepairError` (чинить нечего).
    """
    fixed = make_valid(shape(geom_geojson))
    polygons = _polygon_parts(fixed)
    if not polygons:
        raise GeometryRepairError("после починки не осталось полигональной части")
    return mapping(MultiPolygon(polygons))


def _polygon_parts(geom: BaseGeometry) -> list[Any]:
    """Все непустые Polygon из geom (Polygon/MultiPolygon/GeometryCollection)."""
    if geom.is_empty:
        return []
    kind = geom.geom_type
    if kind == "Polygon":
        return [geom]
    if kind == "MultiPolygon":
        return [p for p in geom.geoms if not p.is_empty]
    if kind == "GeometryCollection":
        parts: list[Any] = []
        for part in geom.geoms:
            parts.extend(_polygon_parts(part))
        return parts
    return []
