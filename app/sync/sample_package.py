"""Пример проекта и ZIP-пакета с полевыми данными (демо-сценарии фронта).

Назначение: дать воспроизводимый сквозной сценарий «создать проект → импортировать ZIP
с полевыми карточками → редактировать их». Все id ФИКСИРОВАНЫ, чтобы пример-ZIP и
демо-проект сходились по внешним ключам (`sampling_record.planned_point_id` → проектная
точка, `form_definition_id` → форма). Проект создаётся через `POST /projects` структурой
`sample_project_structure()`, затем `sample_package_zip_bytes()` даёт `.zip` для
`POST /api/v1/sync/package.zip` — он заводит карточку на точку `PP`.

ZIP содержит те же записи, что и части multipart-пакета (`format_v1`): `manifest.json`
(шапка) и `field_data.jsonl` (по `OutboxChange` на строку). Структуру в ZIP не кладём —
проект уже на сервере.
"""

from __future__ import annotations

import io
import json
import zipfile
from typing import Any
from uuid import uuid4

# Фиксированные id (demo) — чтобы пример-ZIP сходился по FK с демо-проектом. ИСКЛЮЧЕНИЕ:
# `package_id` генерируется случайно на каждую сборку ZIP (см. sample_package_manifest),
# иначе повторная загрузка примера трактуется как идемпотентный повтор по package_id и
# не применяется заново. `change`/`record` остаются фиксированными: field_data тоже
# идемпотентен (по change_id), а повторное создание той же записи — отдельный вопрос.
IDS = {
    "project": "aaaa1111-0000-4000-8000-000000000001",
    "form": "aaaa1111-0000-4000-8000-000000000002",
    "contour": "aaaa1111-0000-4000-8000-000000000003",
    "grid": "aaaa1111-0000-4000-8000-000000000004",
    "profile": "aaaa1111-0000-4000-8000-000000000005",
    "point": "aaaa1111-0000-4000-8000-000000000006",
    "device": "aaaa1111-0000-4000-8000-0000000000d0",
    "record": "aaaa1111-0000-4000-8000-0000000000e1",
    "change": "aaaa1111-0000-4000-8000-0000000000c9",
}


def sample_project_structure() -> dict[str, Any]:
    """`DesktopProjectStructure` демо-проекта (фикс. id) для `POST /projects`."""
    return {
        "project": {
            "id": IDS["project"], "name": "Демо: Участок Кедровый", "mode": "geochemical",
            "site_name": "Полевой лагерь 7", "timezone": "Asia/Krasnoyarsk",
            "crs": "WGS84_UTM", "utm_zone": 46, "edit_code": "1234",
        },
        "form_definitions": [{
            "id": IDS["form"], "scope": "sampling_point", "version_no": 1,
            # поле формы: id = ключ в values карточки, name = подпись (см. project/forms.py).
            "fields": [{"id": "depth_m", "name": "Глубина, м", "type": "number", "required": True}],
            "sampled_rule": {"required": ["depth_m"]},
        }],
        "contours": [{
            "id": IDS["contour"],
            "geom": {"type": "MultiPolygon", "coordinates": [[[
                [92.83, 55.91], [92.89, 55.92], [92.90, 55.88], [92.84, 55.87], [92.83, 55.91]
            ]]]},
            "source": "KML", "source_file": "kedroviy.kml",
        }],
        "grids": [{
            "id": IDS["grid"], "contour_id": IDS["contour"], "profile_step_m": 100.0,
            "picket_step_m": 20.0, "azimuth_deg": 30.0,
            "start_point": {"type": "Point", "coordinates": [92.84, 55.88]},
            "algorithm_version": "v1",
        }],
        "profiles": [{
            "id": IDS["profile"], "grid_id": IDS["grid"], "upload_id": None,
            "profile_no": 1, "name": "ПР-1",
        }],
        "planned_points": [{
            "id": IDS["point"], "profile_id": IDS["profile"], "name": "ПР1-ПК0",
            "profile_no": 1, "picket_no": 0, "origin": "grid",
            "geom": {"type": "Point", "coordinates": [92.84, 55.88]},
        }],
    }


def sample_package_manifest() -> dict[str, Any]:
    """Шапка пакета (`manifest.json`): одна карточка опробования, без внешних файлов.

    `package_id` — свежий `uuid4()` на каждый вызов: так каждая выгрузка примера даёт
    НОВЫЙ пакет и не упирается в идемпотентность по package_id (`sync.project_package`).
    """
    return {
        "package_id": str(uuid4()), "format_version": "1", "direction": "import",
        "project_id": IDS["project"], "device_id": IDS["device"],
        "counts": {"sampling_record": 1}, "requires_files": [],
    }


def sample_field_change() -> dict[str, Any]:
    """Одна строка `field_data.jsonl`: создание карточки (base_version=0) на точку PP."""
    return {
        "change_id": IDS["change"],
        "change": {
            "entity": "sampling_record", "entity_id": IDS["record"],
            "project_id": IDS["project"], "base_version": 0, "source": "phone",
            "device_id": IDS["device"],
            "values": {
                "planned_point_id": IDS["point"], "form_definition_id": IDS["form"],
                "documented_at": "2026-02-01T08:30:00+00:00", "status": "sampled",
                "values": {"depth_m": 2.5},
            },
        },
    }


def sample_package_zip_bytes() -> bytes:
    """Собрать `.zip` пакета: `manifest.json` + `field_data.jsonl` (для `POST /sync/package.zip`)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.json", json.dumps(sample_package_manifest(), ensure_ascii=False))
        zf.writestr("field_data.jsonl", json.dumps(sample_field_change(), ensure_ascii=False))
    return buf.getvalue()
