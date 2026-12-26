"""FastAPI-роутер модуля reports (§4). Логики нет — вызывает `services`."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/reports", tags=["reports"])

# TODO (next pass): выгрузки и лента «Журнал».
