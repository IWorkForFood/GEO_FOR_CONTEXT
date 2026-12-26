"""Запись пакета проекта (§7, ADR-0002 §3) — зеркало `reader`.

Сериализует `PackageRequest` в `multipart/form-data`: части `manifest` (JSON),
`structure` (JSON, опц.), `field_data` (JSONL из `OutboxChange`, опц.) — те же имена
частей, что принимает `read_package`. Это даёт один `format_v1` для обоих направлений
и обоих транспортов: части multipart ↔ записи ZIP-файла (§2).

Сборку `PackageRequest` из БД (структура проекта) делает
`sync.services.build_export_package`; здесь — только формат, БД не трогаем.
"""

from __future__ import annotations

import io
import zipfile
from uuid import uuid4

from app.sync.v1.schemas import PackageRequest

# Имена частей и файлов совпадают с тем, что читает reader (manifest/structure/field_data).
_JSON = "application/json"
_JSONL = "application/jsonl"


def write_package(package: PackageRequest) -> tuple[bytes, str]:
    """`PackageRequest` → (тело `multipart/form-data`, значение `Content-Type` с boundary).

    Части с `filename` (как у заливки файлов) — чтобы `reader._part_text` читал их как
    загруженные файлы. `structure`/`field_data` опциональны: пустые секции не пишем.
    """
    boundary = "geofield-" + uuid4().hex
    parts: list[tuple[str, str, str, str]] = [
        ("manifest", "manifest.json", _JSON, package.manifest.model_dump_json())
    ]
    if package.structure is not None:
        parts.append(("structure", "structure.json", _JSON, package.structure.model_dump_json()))
    if package.field_data:
        jsonl = "\n".join(oc.model_dump_json() for oc in package.field_data)
        parts.append(("field_data", "field_data.jsonl", _JSONL, jsonl))

    body = bytearray()
    for name, filename, content_type, content in parts:
        body += f"--{boundary}\r\n".encode()
        body += (
            f'Content-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
        ).encode()
        body += f"Content-Type: {content_type}\r\n\r\n".encode()
        body += content.encode("utf-8")
        body += b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return bytes(body), f'multipart/form-data; boundary="{boundary}"'


def write_package_zip(package: PackageRequest) -> bytes:
    """`PackageRequest` → байты ZIP — зеркало `read_package_zip`, тот же `format_v1`.

    Записи архива совпадают с частями multipart (`manifest.json` + опц. `structure.json`
    / `field_data.jsonl`), поэтому один и тот же пакет одинаков по HTTP и в ZIP-файле (§2).
    Блобы (`files/<sha256>`) структура не несёт — экспорт отдаёт только структуру проекта.
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", package.manifest.model_dump_json())
        if package.structure is not None:
            zf.writestr("structure.json", package.structure.model_dump_json())
        if package.field_data:
            zf.writestr(
                "field_data.jsonl",
                "\n".join(oc.model_dump_json() for oc in package.field_data),
            )
    return buf.getvalue()
