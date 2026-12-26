"""Алгоритм построения сети, версия 1 (§5.2) — ЧИСТАЯ функция (Shapely допустим).

`algorithm_version = "v1"`. Вход — контур (Shapely) и параметры (profile_step_m,
picket_step_m, azimuth_deg, start_point, first_profile_no, first_picket_no,
number_digits). Выход — список проектных точек с именами `УЧАСТОК-ПРОФИЛЬ-ПИКЕТ`
(`naming.py`) и координатами WGS 84. Эту версию менять нельзя (общие эталонные
тесты с Kotlin — `tests/golden/grid_v1`). import-linter `pure-functions-are-pure`
держит модуль без sqlalchemy/fastapi/geoalchemy2.
"""

from __future__ import annotations

ALGORITHM_VERSION = "v1"

# TODO (next pass): def build(contour, params) -> list[PlannedPointResult].
