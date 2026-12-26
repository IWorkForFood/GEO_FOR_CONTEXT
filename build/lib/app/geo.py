"""Работа с геометрией (AGENT_MODELS §6.6).

Геометрия в БД — всегда WGS 84 (`Geometry("POINT"/"POLYGON", srid=4326)`).
В сервисы и чистые функции передаётся как Shapely-объект. UTM и ГСК-2011 в БД
НЕ хранятся (§11); пересчёт WGS 84 → UTM/ГСК-2011 делается здесь только при
выводе (`project.crs` говорит, в какой системе показывать и выгружать).
"""

from __future__ import annotations

# TODO: to_shapely(wkb) -> shapely.geometry.base.BaseGeometry
# TODO: from_shapely(geom) -> WKBElement (srid=4326)
# TODO: wgs84_to_utm(geom), wgs84_to_gsk2011(geom) -> shapely (вычисление при выводе, не хранение)
