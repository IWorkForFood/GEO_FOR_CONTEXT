"""Импорт входных файлов planning (§7): контур GPX/KML/KMZ и профили из XLSX.

Разбор файлов в Shapely/значения; сохранение — в `planning/services.py`.
"""

from __future__ import annotations

# TODO (next pass):
# def read_contour(data: bytes, source: Literal["GPX","KML","KMZ"]) -> MultiPolygon: ...
# def read_profiles_xlsx(data: bytes) -> list[...]: ...
