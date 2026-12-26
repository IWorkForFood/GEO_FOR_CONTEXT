"""Неверсионированный meta-эндпоинт синхронизации (ADR-0003).

`GET /api/version` живёт ВНЕ `v1/`, потому что именно по нему телефон узнаёт, какие
версии протокола и формата пакета сервер поддерживает — до начала обмена и до выбора
`v1`/`v2`. Поэтому `VersionInfo` определён здесь, а не в `v1/schemas.py`.
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

router = APIRouter(prefix="/api", tags=["sync-meta"])

# Единственный источник поддерживаемых версий. Пополнять при добавлении v2/.
_PROTOCOL_VERSIONS = ["1"]
_PACKAGE_FORMATS = ["1"]
_SERVER_BUILD = "0.1.0-dev"


class VersionInfo(BaseModel):
    """Возможности сервера для согласования версий при сопряжении (ADR-0003)."""

    model_config = ConfigDict(frozen=True)
    protocol_versions: list[str]       # какие v* поддерживает API (push/pull/package/files)
    package_formats: list[str]         # какие format_version понимает импорт пакета
    server_build: str                  # информационно; на совместимость НЕ влияет


@router.get(
    "/version",
    response_model=VersionInfo,
    summary="Версии протокола и формата пакета, поддерживаемые сервером",
)
async def version() -> VersionInfo:
    """Без авторизации — вызывается на этапе сопряжения (QR/mDNS, ADR-0001). Телефон
    сверяет свой `X-Protocol-Version` с `protocol_versions` **до** sync; не совпало →
    понятная ошибка «обнови», а не падение посреди обмена. Совместимость определяют
    только `protocol_versions`/`package_formats`, но не `server_build`.
    """
    return VersionInfo(
        protocol_versions=_PROTOCOL_VERSIONS,
        package_formats=_PACKAGE_FORMATS,
        server_build=_SERVER_BUILD,
    )
