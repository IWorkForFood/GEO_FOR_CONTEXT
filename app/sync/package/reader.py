"""Чтение пакета проекта (§7, ADR-0002 §3).

Разбирает `multipart/form-data` в `PackageRequest`: части `manifest` (JSON),
`structure` (JSON, опц.), `field_data` (JSONL из `OutboxChange`, опц.) и мелкие файлы
`file:<sha256>` (складываются в blob-хранилище, чтобы `manifest.requires_files` сошлось).
Маршрутизация/запись — за `sync.services.import_package`; здесь только парсинг и
валидация формата (кривой пакет → `ValueError`, роутер превращает его в 422).
"""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from pydantic import ValidationError
from starlette.datastructures import FormData

from app.sync.blobs import BlobStore
from app.sync.v1.schemas import PackageRequest

_FILE_PREFIX = "file:"


async def read_package(form: FormData, blobs: BlobStore) -> PackageRequest:
    """`multipart/form-data` → `PackageRequest`; inline-файлы → blob-хранилище.

    Обязательна только часть `manifest`. `field_data` — JSONL: по одному `OutboxChange`
    на непустую строку. Отсутствие `manifest` или любой синтаксически кривой JSON —
    `ValueError` (роутер → 422). Семантика (идемпотентность, counts, FK) — уровнем выше.
    """
    manifest_raw = await _part_text(form, "manifest")
    if manifest_raw is None:
        raise ValueError("отсутствует обязательная часть 'manifest'")
    structure_raw = await _part_text(form, "structure")
    field_data_raw = await _part_text(form, "field_data")
    tracks_raw = await _part_text(form, "tracks")

    # Мелкие файлы едут частями `file:<sha256>` — кладём их в хранилище под РЕАЛЬНЫМ
    # хешем содержимого (finalize пересчитывает sha256), чтобы requires_files сошёлся.
    for key in {k for k in form.keys() if k.startswith(_FILE_PREFIX)}:
        data = await _part_bytes(form, key)
        blobs.append(key[len(_FILE_PREFIX):], 0, data)
        blobs.finalize(key[len(_FILE_PREFIX):])

    payload: dict[str, Any] = {
        "manifest": _json(manifest_raw, "manifest"),
        "structure": _json(structure_raw, "structure") if structure_raw else None,
        "field_data": _jsonl(field_data_raw, "field_data") if field_data_raw else [],
        "tracks": _jsonl(tracks_raw, "tracks") if tracks_raw else [],
    }
    try:
        return PackageRequest.model_validate(payload)
    except ValidationError as exc:
        raise ValueError(f"пакет не соответствует формату: {exc}") from exc


def read_package_zip(data: bytes, blobs: BlobStore) -> PackageRequest:
    """ZIP-пакет (офлайн/USB, ADR-0001 §3) → `PackageRequest`; файлы → blob-хранилище.

    Записи архива: `manifest.json` (обязателен), `structure.json` (опц.),
    `field_data.jsonl` (опц., по `OutboxChange` на строку), `files/<sha256>` (опц.).
    Та же семантика, что у multipart `read_package`, но одним файлом. Файлы кладём под
    РЕАЛЬНЫМ sha256 (`finalize` пересчитывает), чтобы `manifest.requires_files` сошёлся.
    Кривой ZIP/JSON → `ValueError` (роутер → 422). Маршрутизация/запись — `import_package`.
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise ValueError(f"не ZIP-архив: {exc}") from exc
    names = set(zf.namelist())
    if "manifest.json" not in names:
        raise ValueError("в ZIP нет обязательного manifest.json")

    for name in names:
        if name.startswith("files/") and not name.endswith("/"):
            sha = name[len("files/"):]
            blobs.append(sha, 0, zf.read(name))
            blobs.finalize(sha)

    def read_text(name: str) -> str | None:
        return zf.read(name).decode("utf-8") if name in names else None

    payload: dict[str, Any] = {
        "manifest": _json(read_text("manifest.json"), "manifest.json"),
        "structure": _json(read_text("structure.json"), "structure.json") if "structure.json" in names else None,
        "field_data": _jsonl(read_text("field_data.jsonl"), "field_data.jsonl") if "field_data.jsonl" in names else [],
        "tracks": _jsonl(read_text("tracks.jsonl"), "tracks.jsonl") if "tracks.jsonl" in names else [],
    }
    try:
        return PackageRequest.model_validate(payload)
    except ValidationError as exc:
        raise ValueError(f"пакет не соответствует формату: {exc}") from exc


def _json(raw: str, part: str) -> Any:
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"часть '{part}' — не JSON: {exc}") from exc


def _jsonl(raw: str, part: str) -> list[Any]:
    out: list[Any] = []
    for i, line in enumerate(raw.splitlines()):
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{part}, строка {i + 1}: не JSON: {exc}") from exc
    return out


async def _part_text(form: FormData, name: str) -> str | None:
    """Текст части формы (str-поле или загруженный файл); нет части — None."""
    if name not in form:
        return None
    value = form[name]
    if hasattr(value, "read"):                 # UploadFile (часть с filename)
        return (await value.read()).decode("utf-8")
    return str(value)


async def _part_bytes(form: FormData, name: str) -> bytes:
    value = form[name]
    if hasattr(value, "read"):
        return await value.read()
    return str(value).encode("utf-8")
