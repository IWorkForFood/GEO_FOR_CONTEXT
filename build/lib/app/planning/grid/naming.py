"""Имена проектных точек `УЧАСТОК-ПРОФИЛЬ-ПИКЕТ` (§5.2). Только stdlib.

Например `UCH-010-056`; ширина номера профиля и пикета — `grid.number_digits`.
import-linter `pure-functions-are-pure` держит модуль без sqlalchemy/fastapi.
"""

from __future__ import annotations

# TODO (next pass):
# def point_name(site: str, profile_no: int, picket_no: int, number_digits: int) -> str:
#     return f"{site}-{profile_no:0{number_digits}d}-{picket_no:0{number_digits}d}"
