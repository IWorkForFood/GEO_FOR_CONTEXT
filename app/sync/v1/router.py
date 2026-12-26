"""API телефонов, версия v1 (§7). Версионируется: несовместимое изменение — новая
папка `v2/`, `v1/` остаётся. Логики нет — вызывает `sync/services.py`.

Эндпоинты и их контракт описаны в ADR-0002 (docs/adr/0002-sync-endpoint-contracts.md).
Общие правила: заголовки `Authorization: Bearer <token>`, `X-Device-Id`,
`X-Protocol-Version: 1`; ошибки — конверт `ErrorEnvelope`; порядок «сначала файлы,
потом данные»; `server_seq` только в ответах сервера.

Обработчики пока поднимают 501 — доменная логика за `sync.services` (TODO next pass).
Схемы определены (`schemas.py`), поэтому OpenAPI/`/docs` уже отражают контракт.
"""

from __future__ import annotations

import re
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.deps import Access, scoped_permission
from app.db import CommitBeforeSendRoute, get_session
from app.sync import services as sync_services
from app.sync.blobs import BlobStore, blob_store
from app.sync.package.reader import read_package, read_package_zip
from app.sync.package.writer import write_package, write_package_zip
from app.sync.v1.schemas import (
    ChangeResult,
    ConflictInfo,
    DeviceProjectBindRequest,
    DeviceProjectBound,
    DeviceProjectInfo,
    DeviceProjectsResponse,
    FileChunkAccepted,
    FilesMissingRequest,
    FilesMissingResponse,
    FileStored,
    PackageResponse,
    PullResponse,
    PullRow,
    PushRequest,
    PushResponse,
    PushResult,
)

router = APIRouter(prefix="/api/v1", tags=["sync"], route_class=CommitBeforeSendRoute)


def _parse_content_range(value: str | None) -> tuple[int, int, int] | None:
    """`Content-Range: bytes <start>-<end>/<total>` → (start, end, total). None — нет заголовка.

    `start`/`end` — границы чанка (для проверки его длины и позиции), `total` — итоговый
    размер файла (чтобы отличить «ещё не всё» от «готово»). Кривой формат/границы → 400.
    """
    if not value:
        return None
    m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", value.strip())
    if not m:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "bad Content-Range")
    start, end, total = (int(m.group(i)) for i in (1, 2, 3))
    if start > end or end >= total:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "bad Content-Range bounds")
    return start, end, total

_NOT_IMPLEMENTED = "not implemented yet (TODO next pass) — см. ADR-0002"


@router.post(
    "/sync/files/missing",
    response_model=FilesMissingResponse,
    summary="HAVE/NEED: какие файлы серверу ещё не известны",
)
async def files_missing(
    body: FilesMissingRequest, blobs: BlobStore = Depends(blob_store)
) -> FilesMissingResponse:
    """Клиент перечисляет `sha256` бинарников, которые собирается прислать; сервер
    возвращает подмножество `need` — те, которых у него нет. Вызывается **до** заливки
    файлов и импорта пакета, чтобы не гнать уже имеющееся (ADR-0001 → HAVE/NEED).

    Чистая операция без сайд-эффектов. Ошибки: `400 invalid_sha256`, `401`.
    """
    return FilesMissingResponse(need=[h for h in body.sha256 if not blobs.has(h)])


@router.put(
    "/sync/files/{sha256}",
    response_model=FileStored,
    status_code=status.HTTP_201_CREATED,
    summary="Заливка крупного файла по содержимому (resumable)",
    # Тело — сырые байты файла, читаются потоково из `Request` (для крупных файлов не
    # буферим в памяти). Поэтому requestBody описываем для OpenAPI/Swagger вручную:
    # иначе `Request` «прячет» тело из схемы и codegen (Kotlin) про него не узнает.
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/octet-stream": {
                    "schema": {"type": "string", "format": "binary"}
                }
            },
        }
    },
    responses={
        308: {"model": FileChunkAccepted, "description": "Чанк принят, ждём продолжения"},
        422: {"description": "Посчитанный sha256 не совпал с путём (checksum_mismatch)"},
    },
)
async def put_file(
    sha256: str, request: Request, blobs: BlobStore = Depends(blob_store)
) -> FileStored | JSONResponse:
    """Заливает бинарник, адресуемый по `sha256` содержимого (подложка карты `basemap`,
    медиа, исходники профилей). **Тело запроса — сами байты файла** (`application/
    octet-stream`), читаются потоково из `Request`; имя поля отсутствует — весь body и
    есть файл. Докачка — через заголовок `Content-Range`: промежуточно `308`
    (`FileChunkAccepted`), по завершении `201` (`FileStored`), если посчитанный sha256
    сошёлся с путём (ADR-0002 → §2).

    Идемпотентно: повторный PUT существующего sha256 → сразу `201`. Текущее смещение —
    `HEAD /sync/files/{sha256}`. Ошибки: `413 too_large`, `422 checksum_mismatch`.
    """
    # Уже есть целиком → повторную заливку не делаем (идемпотентность).
    if blobs.has(sha256):
        return FileStored(sha256=sha256, size_bytes=blobs.received(sha256))

    content_range = _parse_content_range(request.headers.get("Content-Range"))
    chunk = await request.body()
    if content_range:
        start, end, total = content_range
        # Защита от усечённого чанка: байт пришло ровно столько, сколько обещано в Range.
        if len(chunk) != end - start + 1:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"chunk length {len(chunk)} != declared {end - start + 1}",
            )
    else:
        start, total = 0, len(chunk)  # без Content-Range — весь файл одним запросом
    received = blobs.append(sha256, start, chunk)

    # Пришла ещё не вся: просим следующий кусок с позиции `received`.
    if received < total:
        return JSONResponse(
            FileChunkAccepted(received=received, next_offset=received).model_dump(),
            status_code=308,
        )

    # Собрали целиком → сверяем посчитанный хеш с заявленным в пути.
    computed, size = blobs.finalize(sha256)
    if computed != sha256:
        raise HTTPException(422, f"checksum_mismatch: {computed}")  # Unprocessable Content
    return FileStored(sha256=computed, size_bytes=size)


@router.head(
    "/sync/files/{sha256}",
    summary="Сколько байт блоба уже получено (точка докачки)",
    # Тело у HEAD пустое, прогресс едет в заголовке `Upload-Offset`. FastAPI не выводит
    # заголовки ответа из сырого `Response(headers=...)`, поэтому объявляем их для
    # OpenAPI/Swagger вручную — иначе codegen (Kotlin) про `Upload-Offset` не узнает
    # (так же, как requestBody у put_file). `response_class=Response` убирает ложный
    # пустой `application/json` из схемы.
    response_class=Response,
    responses={
        200: {
            "description": "Текущее смещение докачки (тело пустое)",
            "headers": {
                "Upload-Offset": {
                    "description": "Сколько байт блоба уже принято; 0 — начинать сначала, "
                    "равно total — блоб собран целиком.",
                    "schema": {"type": "integer"},
                }
            },
        }
    },
)
async def head_file(
    sha256: str, blobs: BlobStore = Depends(blob_store)
) -> Response:
    """После обрыва связи клиент спрашивает, с какой позиции продолжать `PUT`. Смещение
    возвращается в заголовке `Upload-Offset` (тело пустое — это `HEAD`). `0` — ничего не
    получено, начинать сначала; равно `total` — блоб уже собран, можно не слать (ADR-0002).

    `Upload-Offset` — единственный источник правды о прогрессе: сетевой обрыв не двигает
    его (сервер коммитит только целые чанки), поэтому докачка всегда безопасна.
    """
    return Response(
        status_code=status.HTTP_200_OK,
        headers={"Upload-Offset": str(blobs.received(sha256))},
    )


def _parse_range(value: str | None, total: int) -> tuple[int, int] | None:
    """`Range: bytes=<start>-[<end>]` → (start, end) включительно. None — нет заголовка.

    `end` может отсутствовать («до конца») и обрезается по `total - 1`. Невалидный
    формат или `start` за пределами блоба → 416 (Range Not Satisfiable)."""
    if not value:
        return None
    m = re.fullmatch(r"bytes=(\d+)-(\d*)", value.strip())
    if not m:
        raise HTTPException(status.HTTP_416_RANGE_NOT_SATISFIABLE, "bad Range")
    start = int(m.group(1))
    end = int(m.group(2)) if m.group(2) else total - 1
    end = min(end, total - 1)
    if start > end:
        raise HTTPException(status.HTTP_416_RANGE_NOT_SATISFIABLE, "range out of bounds")
    return start, end


@router.get(
    "/sync/files/{sha256}",
    summary="Скачивание блоба по содержимому (resumable)",
    response_class=Response,
    responses={
        200: {"content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
              "description": "Блоб целиком"},
        206: {"description": "Частичный ответ на запрошенный Range"},
        404: {"description": "Блоба с таким sha256 нет"},
    },
)
async def get_file(
    sha256: str, request: Request, blobs: BlobStore = Depends(blob_store)
) -> Response:
    """Отдаёт байты целиком залитого блоба (подложка `basemap`, медиа, исходники
    профилей) — обратная сторона `PUT`. Телефон узнаёт нужные `sha256` из `server_files`
    в ответе `pull`. Докачка — через заголовок `Range: bytes=start-[end]`: сервер
    отвечает `206` с `Content-Range`, иначе `200` целиком (ADR-0002 §5 → §2).

    Нет такого блоба → `404`; запрошенный Range вне блоба → `416`.
    """
    if not blobs.has(sha256):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown blob")
    data = blobs.read(sha256)
    total = len(data)
    rng = _parse_range(request.headers.get("Range"), total)
    headers = {"Accept-Ranges": "bytes"}
    if rng is None:
        return Response(data, media_type="application/octet-stream", headers=headers)
    start, end = rng
    headers["Content-Range"] = f"bytes {start}-{end}/{total}"
    return Response(
        data[start : end + 1],
        status_code=status.HTTP_206_PARTIAL_CONTENT,
        media_type="application/octet-stream",
        headers=headers,
    )


# Примеры содержимого частей пакета для Swagger (`format: binary`). Согласованы между
# собой: один `project_id`/`device_id`, `counts` сходятся с числом строк в `structure`
# и `field_data` (иначе сервер вернул бы `422 counts_mismatch`), FK-цепочка целая.
_EX_PROJECT_ID = "3f2a1c90-0001-4e00-8a00-000000000001"
_EX_PACKAGE_ID = "3f2a1c90-0002-4e00-8a00-000000000002"
_EX_DEVICE_ID = "3f2a1c90-0003-4e00-8a00-000000000003"

_MANIFEST_EXAMPLE = {
    "package_id": _EX_PACKAGE_ID,
    "format_version": "1",
    "direction": "import",
    "project_id": _EX_PROJECT_ID,
    "device_id": _EX_DEVICE_ID,
    "counts": {
        "form_definition": 1,
        "contour": 1,
        "grid": 1,
        "profile": 1,
        "planned_point": 1,
        "executor": 1,
        "sampling_record": 1,
    },
    "requires_files": [],
}

_STRUCTURE_EXAMPLE = {
    "project": {
        "id": _EX_PROJECT_ID,
        "name": "Участок Северный",
        "mode": "geochemical",
        "site_name": "Северный",
        "timezone": "Asia/Yekaterinburg",
        "crs": "WGS84_UTM",
        "utm_zone": 41,
        "created_on": "phone",
        "structure_version": 1,
    },
    "form_definitions": [
        {
            "id": "3f2a1c90-0010-4e00-8a00-000000000010",
            "project_id": _EX_PROJECT_ID,
            "scope": "sampling_point",
            "version_no": 1,
            "fields": [{"key": "lithology", "type": "text", "label": "Литология"}],
            "sampled_rule": {"required": ["lithology"]},
        }
    ],
    "contours": [
        {
            "id": "3f2a1c90-0020-4e00-8a00-000000000020",
            "project_id": _EX_PROJECT_ID,
            "geom": {
                "type": "MultiPolygon",
                "coordinates": [
                    [[[60.60, 56.80], [60.62, 56.80], [60.62, 56.82], [60.60, 56.82], [60.60, 56.80]]]
                ],
            },
            "source": "GPX",
            "source_file": "contour.gpx",
        }
    ],
    "grids": [
        {
            "id": "3f2a1c90-0030-4e00-8a00-000000000030",
            "project_id": _EX_PROJECT_ID,
            "contour_id": "3f2a1c90-0020-4e00-8a00-000000000020",
            "profile_step_m": 100.0,
            "picket_step_m": 20.0,
            "azimuth_deg": 45.0,
            "start_point": {"type": "Point", "coordinates": [60.60, 56.80]},
            "algorithm_version": "1",
        }
    ],
    "profiles": [
        {
            "id": "3f2a1c90-0040-4e00-8a00-000000000040",
            "project_id": _EX_PROJECT_ID,
            "grid_id": "3f2a1c90-0030-4e00-8a00-000000000030",
            "upload_id": None,
            "profile_no": 1,
            "name": "Профиль 1",
        }
    ],
    "planned_points": [
        {
            "id": "3f2a1c90-0050-4e00-8a00-000000000050",
            "profile_id": "3f2a1c90-0040-4e00-8a00-000000000040",
            "project_id": _EX_PROJECT_ID,
            "name": "1/1",
            "profile_no": 1,
            "picket_no": 1,
            "origin": "grid",
            "geom": {"type": "Point", "coordinates": [60.601, 56.801]},
        }
    ],
    "executors": [
        {
            "id": "3f2a1c90-0060-4e00-8a00-000000000060",
            "full_name": "Иванов Иван Иванович",
            "device_id": _EX_DEVICE_ID,
        }
    ],
}

# JSONL: по одному `OutboxChange` на непустую строку (здесь — одна запись).
_FIELD_DATA_EXAMPLE = (
    '{"change_id": "3f2a1c90-0080-4e00-8a00-000000000080", "change": '
    '{"entity": "sampling_record", "entity_id": "3f2a1c90-0070-4e00-8a00-000000000070", '
    f'"project_id": "{_EX_PROJECT_ID}", "base_version": 0, '
    '"values": {"sample_no": 1, "status": "sampled", '
    '"planned_point_id": "3f2a1c90-0050-4e00-8a00-000000000050", '
    '"executors": ["3f2a1c90-0060-4e00-8a00-000000000060"], '
    '"lon": 60.601, "lat": 56.801, "values": {"lithology": "гранит"}}, '
    f'"source": "phone", "device_id": "{_EX_DEVICE_ID}"}}}}\n'
)


@router.post(
    "/sync/package",
    response_model=PackageResponse,
    summary="Импорт проекта-пакета (одна транзакция)",
    # Тело читается из `request.form()` напрямую (нужны динамические части
    # `file:<sha256>`), поэтому FastAPI не выводит его в схему — как и у `put_file`,
    # описываем `multipart/form-data` вручную, иначе Swagger/Kotlin-codegen про части
    # не узнают. Части-документы едут файлами (`format: binary`): ридер читает их через
    # `UploadFile.read()`, а JSON/JSONL естественнее приложить файлом, чем form-полем.
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["manifest"],
                        "properties": {
                            "manifest": {
                                "type": "string",
                                "format": "binary",
                                "description": "JSON `PackageManifest` — шапка пакета (обязательна).",
                                "example": _MANIFEST_EXAMPLE,
                            },
                            "structure": {
                                "type": "string",
                                "format": "binary",
                                "description": "JSON `ProjectStructureV1` — структура проекта "
                                "(опц.; без неё проект уже должен быть на сервере).",
                                "example": _STRUCTURE_EXAMPLE,
                            },
                            "field_data": {
                                "type": "string",
                                "format": "binary",
                                "description": "JSONL из `OutboxChange` — по одному изменению "
                                "на непустую строку (опц.).",
                                "example": _FIELD_DATA_EXAMPLE,
                            },
                        },
                        # Мелкие файлы inline: части с именем `file:<sha256>` (опц., 0..N).
                        # Крупные файлы заливаются заранее через `PUT /sync/files/{sha256}`.
                        "additionalProperties": {"type": "string", "format": "binary"},
                    }
                }
            },
        }
    },
)
async def import_package(
    request: Request,
    session: AsyncSession = Depends(get_session),
    blobs: BlobStore = Depends(blob_store),
) -> PackageResponse:
    """Принимает `multipart/form-data`: часть `manifest` (`PackageManifest`), часть
    `field_data` (JSONL из `OutboxChange`), опц. `structure` и мелкие файлы `file:<sha256>`.
    Крупные файлы должны быть залиты заранее через `PUT /sync/files/{sha256}`.

    Вся запись — одна транзакция; порядок разбора `structure → executors → field_data`
    (ADR-0002 → §3, `sync/services.py`). Идемпотентно по `manifest.package_id`: повтор →
    `status: already_applied` с сохранённым итогом. Недостающие файлы → `409` +
    `missing_files`. Ошибки: `409 project_exists`, `422 counts_mismatch`, кривой пакет → `422`.
    """
    try:
        form = await request.form()
    except Exception as exc:                       # не multipart / битое тело
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"bad multipart: {exc}")
    try:
        package = await read_package(form, blobs)  # разбор + inline-файлы в blob-хранилище
    except ValueError as exc:                       # кривой формат пакета
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    try:
        result = await sync_services.import_package(session, package, blobs)
    except sync_services.PackageRejected as exc:    # 409 / 422 с машинным телом
        raise HTTPException(exc.status_code, exc.detail)

    return PackageResponse(
        package_id=package.manifest.package_id,
        status=result["status"],
        results=[ChangeResult(**row) for row in result["results"]],
        missing_files=[],
    )


@router.post(
    "/sync/package.zip",
    response_model=PackageResponse,
    summary="Импорт проекта-пакета ZIP-файлом (офлайн/USB)",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def import_package_zip(
    request: Request,
    session: AsyncSession = Depends(get_session),
    blobs: BlobStore = Depends(blob_store),
) -> PackageResponse:
    """Тело запроса — сам ZIP (`manifest.json` + опц. `structure.json` / `field_data.jsonl` /
    `files/<sha256>`). Распаковывается в `PackageRequest` и применяется тем же
    `import_package`, что и multipart-вариант (одна транзакция, идемпотентность по
    `package_id`). Кривой ZIP/формат → `422`; `409 missing_files` / `409 project_exists`."""
    data = await request.body()
    try:
        package = read_package_zip(data, blobs)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc))
    try:
        result = await sync_services.import_package(session, package, blobs)
    except sync_services.PackageRejected as exc:
        raise HTTPException(exc.status_code, exc.detail)
    return PackageResponse(
        package_id=package.manifest.package_id,
        status=result["status"],
        results=[ChangeResult(**row) for row in result["results"]],
        missing_files=[],
    )


@router.get(
    "/sync/package",
    summary="Экспорт проекта-пакета (структура, format_v1) — зеркало импорта",
    response_class=Response,
    responses={
        200: {"content": {"multipart/form-data": {"schema": {"type": "string", "format": "binary"}}},
              "description": "Пакет `format_v1`: части `manifest` + `structure`"},
        404: {"description": "Проекта с таким id нет"},
    },
)
async def export_package(
    project_id: UUID,
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """Отдаёт структуру проекта пакетом `format_v1` (`PackageManifest` +
    `ProjectStructureV1`) как `multipart/form-data` — тем же форматом, что принимает
    импорт, чтобы структура выглядела одинаково по HTTP и в ZIP-файле (ADR-0002 §3→§2).

    `device_id` — из `X-Device-Id` (попадает в `manifest.device_id`). Нет проекта → `404`.
    """
    if not x_device_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing X-Device-Id")
    try:
        device_id = UUID(x_device_id)
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid X-Device-Id")
    try:
        package = await sync_services.build_export_package(session, project_id, device_id)
    except sync_services.PackageRejected as exc:
        raise HTTPException(exc.status_code, exc.detail)
    body, content_type = write_package(package)
    return Response(body, media_type=content_type)


@router.get(
    "/sync/package.zip",
    summary="Экспорт проекта-пакета ZIP-файлом — зеркало импорта (offline/USB)",
    response_class=Response,
    responses={
        200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
              "description": "Пакет `format_v1` ZIP-файлом: `manifest.json` + `structure.json`"},
        404: {"description": "Проекта с таким id нет"},
    },
)
async def export_package_zip(
    project_id: UUID,
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
    session: AsyncSession = Depends(get_session),
) -> Response:
    """То же, что `GET /sync/package`, но тело — сам ZIP (`manifest.json` + опц.
    `structure.json` / `field_data.jsonl`), как принимает `POST /sync/package.zip`.
    Один `format_v1` для обоих транспортов. `device_id` — из `X-Device-Id`; нет
    проекта → `404`, нет/битый `X-Device-Id` → `401`.
    """
    if not x_device_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing X-Device-Id")
    try:
        device_id = UUID(x_device_id)
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid X-Device-Id")
    try:
        package = await sync_services.build_export_package(session, project_id, device_id)
    except sync_services.PackageRejected as exc:
        raise HTTPException(exc.status_code, exc.detail)
    return Response(
        write_package_zip(package),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="project-{project_id}.zip"'},
    )


@router.get(
    "/sync/projects",
    response_model=DeviceProjectsResponse,
    summary="Каталог проектов устройства (для синхронизации структуры)",
)
async def device_projects(
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
    session: AsyncSession = Depends(get_session),
) -> DeviceProjectsResponse:
    """Список проектов, привязанных к устройству (из `device_project`), с `structure_version`.

    Телефон по нему решает, чью структуру тянуть: у кого `structure_version` вырос —
    перекачать `GET /sync/package?project_id=…`. `device_id` — из `X-Device-Id`. 401 без него.
    """
    if not x_device_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing X-Device-Id")
    try:
        device_id = UUID(x_device_id)
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid X-Device-Id")

    rows = await sync_services.list_device_projects(session, device_id)
    return DeviceProjectsResponse(
        projects=[
            DeviceProjectInfo(project_id=r.id, name=r.name, structure_version=r.structure_version)
            for r in rows
        ]
    )


@router.post(
    "/sync/push",
    response_model=PushResponse,
    summary="Онлайн-дельты: изменения телефон → сервер",
)
async def push(
    body: PushRequest, session: AsyncSession = Depends(get_session),
    blobs: BlobStore = Depends(blob_store),
) -> PushResponse:
    """Пачка неотправленных изменений, у каждого свой `change_id`. Сервер возвращает
    построчный итог: `accepted | merged | rejected` + `new_version` (новый
    `record_version`) + `server_seq`; при `merged` — список `conflicts`.

    Семантика `base_version` (ADR-0002): `0` — создание; `== current` — правка;
    `< current` — слияние; запись отсутствует — `rejected`. Идемпотентно по `change_id`:
    повтор возвращает сохранённый итог, не применяя заново. Ошибки отдельных изменений
    едут в `result: rejected`, HTTP остаётся `200`.
    """
    outcomes = await sync_services.push(session, body.device_id, body.changes, blobs)
    return PushResponse(
        results=[
            PushResult(
                change_id=o.change_id,
                entity_id=o.entity_id,
                result=o.result,
                new_version=o.new_version,
                server_seq=o.server_seq,
                reason=o.reason,
                conflicts=[
                    ConflictInfo(
                        field=c.field,
                        kept=c.kept_value,
                        kept_source=c.kept_source,
                        lost=c.lost_value,
                        lost_source=c.lost_source,
                    )
                    for c in o.conflicts
                ],
            )
            for o in outcomes
        ]
    )


@router.get(
    "/sync/pull",
    response_model=PullResponse,
    summary="Онлайн-дельты: изменения сервер → телефон",
)
async def pull(
    since: int,
    limit: int = 500,
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
    session: AsyncSession = Depends(get_session),
) -> PullResponse:
    """Отдаёт строки с `server_seq > since` по проектам устройства (из `device_project`).
    Каждая строка несёт `server_seq` (двигает `last_pull_seq`), `record_version` (новый
    `base_version`) и `deleted` (томбстоун, ADR-0005). `next_seq` + `has_more` —
    пагинация: повторять с `since=next_seq`, пока `has_more`.

    `device_id` берётся из заголовка `X-Device-Id`. Ошибки: `400 invalid_cursor`, `401`.
    """
    if not x_device_id:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing X-Device-Id")
    try:
        device_id = UUID(x_device_id)
    except ValueError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid X-Device-Id")
    if since < 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "invalid_cursor")

    page = await sync_services.pull(session, device_id, since, limit)
    return PullResponse(
        rows=[
            PullRow(
                entity=r.entity,
                server_seq=r.server_seq,
                record_version=r.record_version,
                deleted=r.deleted,
                data=r.data,
            )
            for r in page.rows
        ],
        next_seq=page.next_seq,
        has_more=page.has_more,
        server_files=page.server_files,
    )


@router.post(
    "/sync/device-projects",
    response_model=DeviceProjectBound,
    summary="Привязать проект к устройству (открывает направление сервер → телефон)",
)
async def bind_device_project(
    body: DeviceProjectBindRequest,
    session: AsyncSession = Depends(get_session),
    _: Access = Depends(scoped_permission("device", "pair")),
) -> DeviceProjectBound:
    """Делает проект доступным конкретному устройству: пишет строку `sync.device_project`,
    по которой `GET /sync/pull` этого устройства начинает отдавать проект. Нужна для
    десктоп-проектов — сами они в `device_project` не попадают (её пишет только импорт
    пакета с телефона).

    Доступно `device:pair` (старший геолог): привязка даёт владельцу телефона право разбирать
    исполнителей проекта. `device_id` берётся из тела, а не из `X-Device-Id`.
    Идемпотентно по (device_id, project_id): повтор → `already_bound`. Ошибки:
    `404 project_not_found` / `device_not_found`, `409 device_revoked`, `401`, `403`.
    """
    try:
        outcome = await sync_services.bind_device_project(
            session, body.device_id, body.project_id
        )
    except sync_services.BindRejected as exc:
        raise HTTPException(exc.status_code, {"code": exc.code})
    return DeviceProjectBound(
        device_id=body.device_id, project_id=body.project_id, status=outcome
    )
