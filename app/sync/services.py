"""Сценарии модуля sync (§7): обмен с телефонами и пакет проекта.

`sync` только ДОСТАВЛЯЕТ: разбирает и проверяет пакет, отсекает повторы по
`received_change`, соблюдает порядок приёма и отдаёт изменения телефону. Слияние и
запись полевых данных — за `field_data.services.apply_change()`; `sync` про формы,
статусы и исполнителей не знает.

Порядок приёма пакета (одна транзакция, перед ней — резервная копия `before_operation`):
структура (только если проект неизвестен — `project.services.accepts_structure_from_package`)
→ исполнители (и для известного проекта: `project.services.sync_executor`, незнакомые →
pending) → полевые записи через `field_data.services.apply_change()` → итог в `project_package.result`.
Отдача на телефон: записи с `server_seq > device_state.last_pull_seq` по проектам из
`device_project`.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.accounts.models import DeviceORM
from app.field_data.models import (
    GeorouteORM,
    MediaORM,
    ObservationPointORM,
    SamplingRecordORM,
)
from app.field_data.schemas import FieldChange
from app.field_data.services import ChangeOutcome, apply_change
from app.sync.blobs import BlobStore
from app.planning import services as planning_services
from app.planning.models import BasemapORM, ContourORM, GridORM, PlannedPointORM, ProfileORM
from app.project import services as project_services
from app.project.models import (
    EmployeeAliasORM,
    EmployeeORM,
    FormDefinitionORM,
    ProjectEmployeeORM,
    ProjectORM,
)
from app.sync.package.format_v1 import (
    FORMAT_VERSION,
    ContourV1,
    ExecutorV1,
    FormDefinitionV1,
    GridV1,
    PlannedPointV1,
    ProfileV1,
    ProjectStructureV1,
    ProjectV1,
)
from app.sync.models import DeviceProjectORM, ProjectPackageORM, ReceivedChangeORM
from app.sync.v1.schemas import OutboxChange, PackageManifest, PackageRequest

logger = logging.getLogger(__name__)


async def ensure_device(session: AsyncSession, device_id: UUID) -> None:
    """TOFU: завести строку устройства при первом контакте (UUID-only, без сопряжения).

    Рабочие таблицы sync ссылаются по FK на `accounts.device` (`received_change`,
    `project_package`, `device_project`), а флоу сопряжения (QR → токен) ещё не
    реализован. Пока доверяем `device_id` на первом же запросе: нет строки — создаём с
    пустым `token_hash` и синтетическим `label` (настоящее сопряжение заполнит их позже).
    `ON CONFLICT DO NOTHING` — на случай гонки первых запросов одного устройства.
    """
    await session.execute(
        pg_insert(DeviceORM.__table__)
        .values(id=device_id, label=f"device {str(device_id)[:8]}")
        .on_conflict_do_nothing(index_elements=["id"])
    )


class BindRejected(Exception):
    """Отказ привязки проекта к устройству: HTTP-код + машинный код для роутера."""

    def __init__(self, status_code: int, code: str) -> None:
        self.status_code = status_code
        self.code = code
        super().__init__(code)


async def bind_device_project(
    session: AsyncSession, device_id: UUID, project_id: UUID
) -> str:
    """Сделать проект доступным устройству (строка `sync.device_project`).

    Открывает направление сервер→телефон: без этой строки `pull` устройства по проекту
    всегда пуст (`pull` фильтрует проекты по `device_project`). Для десктоп-проекта её
    иначе неоткуда взять — `device_project` пишет только `import_package` (телефон→сервер).

    В отличие от TOFU в `push`/`import_package` (там устройство заводится на лету),
    привязку инициирует десктоп про уже сопряжённое устройство: неизвестное/отозванное
    устройство и несуществующий проект — это ошибка вызова, а не повод плодить строки.
    Идемпотентно по (device_id, project_id): повтор → `already_bound`, без дублей.
    """
    if not await project_services.project_exists(session, project_id):
        raise BindRejected(404, "project_not_found")
    device = await session.get(DeviceORM, device_id)
    if device is None:
        raise BindRejected(404, "device_not_found")
    if device.revoked_at is not None:
        raise BindRejected(409, "device_revoked")

    inserted = (
        await session.execute(
            pg_insert(DeviceProjectORM.__table__)
            .values(device_id=device_id, project_id=project_id)
            .on_conflict_do_nothing(index_elements=["device_id", "project_id"])
            .returning(DeviceProjectORM.__table__.c.device_id)
        )
    ).first()
    return "bound" if inserted is not None else "already_bound"


async def list_device_projects(
    session: AsyncSession, device_id: UUID
) -> Sequence[Any]:
    """Проекты, привязанные к устройству (каталог для синхронизации структуры).

    Скоуп — `device_project` (как у pull: нет привязок → пустой список). Отдаём
    `(id, name, structure_version)`: телефон по `structure_version` решает, чей пакет
    перекачать через `GET /sync/package`. Пакет остаётся одно-проектным — здесь только
    список, не структура.
    """
    return (
        await session.execute(
            select(ProjectORM.id, ProjectORM.name, ProjectORM.structure_version)
            .join(DeviceProjectORM, DeviceProjectORM.project_id == ProjectORM.id)
            .where(DeviceProjectORM.device_id == device_id)
            .order_by(ProjectORM.name)
        )
    ).all()


async def _link_photos(session: AsyncSession, change: FieldChange, blobs: BlobStore) -> None:
    """Телефон присылает ссылки на снимки внутри карточки, а не отдельными media."""
    if change.entity not in ("sampling_record", "observation_point"):
        return
    details = (change.values.get("values") or {}).get("_prognoz")
    if not isinstance(details, dict) or not isinstance(details.get("photos"), list):
        return
    for number, photo in enumerate(details["photos"], 1):
        if not isinstance(photo, dict):
            continue
        try:
            photo_id = UUID(str(photo.get("id")))
        except ValueError:
            continue
        digest = photo.get("sha256")
        if not isinstance(digest, str) or not blobs.has(digest):
            continue
        # Общий путь media валидирует привязку и не перезаписывает существующий снимок.
        media = change.model_copy(update={
            "entity": "media", "entity_id": photo_id, "base_version": 0,
            "values": {
                f"{change.entity}_id": change.entity_id,
                "kind": "photo", "seq_no": number, "file_name": photo.get("name"),
                "sha256": digest, "size_bytes": blobs.received(digest),
                "taken_at": photo.get("takenAt"),
            },
        })
        await apply_change(session, media)


async def push(
    session: AsyncSession, device_id: UUID, changes: Sequence[OutboxChange],
    blobs: BlobStore | None = None,
) -> list[ChangeOutcome]:
    """Применить онлайн-дельты телефона по порядку, отсекая повторы (ADR-0002 §4).

    Идемпотентность — по `change_id` через `sync.received_change`: уже принятый
    `change_id` не применяется заново, но ответ собирается тем же (`result` + актуальные
    `record_version`/`server_seq` записи). Новые изменения уходят в
    `field_data.services.apply_change()`, их итог запоминается в `received_change`.
    Ошибки отдельных изменений едут в `result: rejected`, HTTP остаётся 200 (это уровнем
    выше, в роутере).
    """
    await ensure_device(session, device_id)  # FK received_change → accounts.device
    outcomes: list[ChangeOutcome] = []
    for oc in changes:
        prior = await session.get(ReceivedChangeORM, oc.change_id)
        if prior is not None:
            outcomes.append(await _replay(session, oc, prior))
            continue

        outcome = await apply_change(session, oc.change)
        if outcome.result != "rejected":
            if blobs is not None:
                await _link_photos(session, oc.change, blobs)
            # У онлайн-push нет tracks.jsonl. Сохраняем границы сессии даже без GPS.
            if oc.change.entity == "georoute" and oc.change.values.get("started_at"):
                route = await session.get(GeorouteORM, oc.change.entity_id)
                await planning_services.create_track(session, {
                    "id": route.id, "project_id": route.project_id, "device_id": route.device_id,
                    "work_date": route.route_date.isoformat(), "executors": route.executors,
                    "started_at": oc.change.values["started_at"],
                    "ended_at": oc.change.values.get("ended_at"),
                })
        outcome.change_id = oc.change_id
        session.add(
            ReceivedChangeORM(
                change_id=oc.change_id,
                device_id=device_id,
                entity=oc.change.entity,
                result=outcome.result,
                reason=outcome.reason,
            )
        )
        outcomes.append(outcome)
    return outcomes


# Сущность изменения → её ORM для повтора (берём актуальные record_version/server_seq из
# самой записи; `media` обрабатывается отдельно — у него нет record_version).
_REPLAY_ORM = {
    "sampling_record": SamplingRecordORM,
    "georoute": GeorouteORM,
    "observation_point": ObservationPointORM,
}


async def _replay(
    session: AsyncSession, oc: OutboxChange, prior: ReceivedChangeORM
) -> ChangeOutcome:
    """Повтор уже принятого change_id: тот же результат, данные не трогаем.

    `received_change` хранит лишь `result`/`reason`, поэтому актуальные
    `record_version`/`server_seq` берём из самой записи. Сохранённые конфликты повторно
    не отдаём (§4: гарантируется «тот же result», не их список). Медиа версии не ведёт
    (`new_version=None`), но `server_seq` у него есть — берём из `media`.
    """
    if oc.change.entity == "media":
        media = await session.get(MediaORM, oc.change.entity_id)
        return ChangeOutcome(
            entity_id=oc.change.entity_id,
            result=prior.result,
            reason=prior.reason,
            server_seq=media.server_seq if media is not None else None,
            change_id=oc.change_id,
        )
    orm = _REPLAY_ORM.get(oc.change.entity, SamplingRecordORM)
    row = await session.get(orm, oc.change.entity_id)
    return ChangeOutcome(
        entity_id=oc.change.entity_id,
        result=prior.result,
        reason=prior.reason,
        new_version=row.record_version if row is not None else None,
        server_seq=row.server_seq if row is not None else None,
        change_id=oc.change_id,
    )


# --- package: импорт проекта-пакета (ADR-0002 §3) -----------------------------
#
# Одна транзакция, порядок: структура (только если проект неизвестен) → исполнители →
# полевые записи (через тот же `push`, что и онлайн-дельты: идемпотентность по
# `change_id` и запись `received_change` уже там). Идемпотентность всего пакета — по
# `manifest.package_id` через `sync.project_package`: повтор отдаёт сохранённый итог.
# Резервная копия `before_operation` (§3) появится вместе с модулем backups.


class PackageRejected(Exception):
    """Отказ приёма пакета: несёт HTTP-код и машинное тело для роутера (ErrorEnvelope)."""

    def __init__(self, status_code: int, detail: dict[str, Any]) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail.get("code", "package_rejected"))


async def import_package(
    session: AsyncSession, body: PackageRequest, blobs: Any
) -> dict[str, Any]:
    """Применить пакет проекта (ADR-0002 §3); вернуть `{status, results}` для PackageResponse.

    `status` — `applied` (приняли сейчас) либо `already_applied` (повтор по `package_id`;
    итог берём из `project_package.result`, заново не пишем). Полевые данные применяются
    `push`, поэтому `results` — построчный `ChangeResult` по каждому `change_id`.
    Структура известного проекта не применяется: хозяин структуры — сервер. Телефон кладёт
    её в каждый ZIP, пока не узнает о приёме, поэтому совпавшую пропускаем и берём карточки.
    Исполнители — исключение: их принимаем всегда (телефон может прислать структуру из
    одних `project` + `executors`).
    Отклонения: `409 missing_files`, `409 project_exists` (структура проекта другая),
    `422 counts_mismatch`.
    """
    manifest = body.manifest

    prior = await session.get(ProjectPackageORM, manifest.package_id)
    if prior is not None:                              # идемпотентность по package_id
        stored = prior.result or {}
        # Явный след в логе: пакет с этим package_id уже применялся → данные НЕ меняются
        # (ожидаемое поведение, не ошибка). Частая причина «zip не обновляет данные» —
        # повторная заливка пакета с тем же package_id.
        logger.info(
            "package %s already applied — data unchanged (idempotent replay)",
            manifest.package_id,
        )
        return {"status": "already_applied", "results": stored.get("results", [])}

    missing = [sha for sha in manifest.requires_files if not blobs.has(sha)]
    if missing:                                        # сначала файлы, потом данные (§3)
        raise PackageRejected(409, {"code": "missing_files", "missing_files": missing})

    _verify_counts(manifest.counts, body)

    if body.structure is not None:
        is_known = await project_services.project_exists(session, body.structure.project.id)
        if project_services.accepts_structure_from_package(is_known):
            await _apply_structure(session, body.structure)
        elif not await _structure_is_known(session, body.structure):
            raise PackageRejected(409, {"code": "project_exists"})
        await _sync_executors(session, body.structure, manifest.device_id)

    outcomes = await push(session, manifest.device_id, body.field_data, blobs)
    results = [_outcome_payload(o) for o in outcomes]

    # GPS-треки маршрутов (Этап 2) — append-only, после полевых данных (FK нет, но порядок
    # логичный: сначала маршруты/наблюдения, потом трек прохождения). Идемпотентность —
    # внутри create_track (ON CONFLICT DO NOTHING по id трека и (track_id, recorded_at)).
    for track in body.tracks:
        await planning_services.create_track(session, track.model_dump(mode="json"))

    session.add(
        ProjectPackageORM(
            id=manifest.package_id,
            project_id=manifest.project_id,
            direction="import",
            channel="api",
            format_version=manifest.format_version,
            device_id=manifest.device_id,
            structure_version=(
                body.structure.project.structure_version if body.structure else None
            ),
            result={"status": "applied", "results": results},
        )
    )
    # Привязываем устройство к проекту: без строки device_project pull этого устройства
    # всегда пуст (services.pull фильтрует проекты по device_project). Повторный импорт
    # того же проекта — ON CONFLICT DO NOTHING. Строку device гарантировал push выше.
    await session.execute(
        pg_insert(DeviceProjectORM.__table__)
        .values(device_id=manifest.device_id, project_id=manifest.project_id)
        .on_conflict_do_nothing(index_elements=["device_id", "project_id"])
    )
    await session.flush()
    logger.info(
        "package %s applied: %d change(s) [%s]",
        manifest.package_id,
        len(results),
        ", ".join(r["result"] for r in results) or "no field_data",
    )
    return {"status": "applied", "results": results}


def _count_field_data(body: PackageRequest, entity: str) -> int:
    """Сколько в `field_data` изменений заданной сущности (секции едут общим списком)."""
    return sum(1 for oc in body.field_data if oc.change.entity == entity)


# Ключи `manifest.counts` → длина соответствующей секции тела пакета (сверка целостности).
# `field_data` несёт разные сущности (`sampling_record`, `media`) общим списком, поэтому
# их счётчики фильтруют по `change.entity`, а не берут длину всего списка.
_COUNT_SECTIONS = {
    "form_definition": lambda b: len(b.structure.form_definitions) if b.structure else 0,
    "contour": lambda b: len(b.structure.contours) if b.structure else 0,
    "grid": lambda b: len(b.structure.grids) if b.structure else 0,
    "profile": lambda b: len(b.structure.profiles) if b.structure else 0,
    "planned_point": lambda b: len(b.structure.planned_points) if b.structure else 0,
    "executor": lambda b: len(b.structure.executors) if b.structure else 0,
    "sampling_record": lambda b: _count_field_data(b, "sampling_record"),
    "georoute": lambda b: _count_field_data(b, "georoute"),
    "observation_point": lambda b: _count_field_data(b, "observation_point"),
    "media": lambda b: _count_field_data(b, "media"),
    "track": lambda b: len(b.tracks),
}


def _verify_counts(counts: dict[str, int], body: PackageRequest) -> None:
    """Сверить `manifest.counts` с фактическим числом строк в пакете (битый пакет → 422)."""
    mismatched = {
        entity: {"expected": expected, "actual": _COUNT_SECTIONS[entity](body)}
        for entity, expected in counts.items()
        if entity in _COUNT_SECTIONS and _COUNT_SECTIONS[entity](body) != expected
    }
    if mismatched:
        raise PackageRejected(422, {"code": "counts_mismatch", "entities": mismatched})


async def _structure_is_known(session: AsyncSession, structure: ProjectStructureV1) -> bool:
    """Тот же проект (точки пакета уже есть на сервере) — значит это повтор, а не коллизия.

    Этого достаточно, чтобы принять карточки: они ссылаются на точку и форму по стабильным
    id (телефон их не меняет между выгрузками). Содержимое формы НЕ сверяем: структуру
    известного проекта сервер и так не трогает (он её хозяин), а представление формы могло
    измениться (напр. обновили приложение) — это не повод выбросить весь пакет с карточками.
    Точки перестроили (других id нет на сервере) → это другая структура, отказ `project_exists`.
    """
    points = set(
        await session.scalars(
            select(PlannedPointORM.id).where(
                PlannedPointORM.project_id == structure.project.id
            )
        )
    )
    return all(point.id in points for point in structure.planned_points)


async def _apply_structure(session: AsyncSession, structure: Any) -> None:
    """Создать структуру проекта из пакета в порядке FK (§3).

    FK идут по цепочке (contour→project, grid→contour, profile→grid, planned_point→profile),
    а ORM-`relationship()` между этими мэпперами нет — unit of work сам порядок вставок не
    выведет. Поэтому `flush` после каждого уровня: родитель материализуется до детей.
    """
    await project_services.create_project(session, structure.project.model_dump())
    await session.flush()
    for form in structure.form_definitions:
        await project_services.create_form_definition(session, form.model_dump())
    for contour in structure.contours:
        await planning_services.create_contour(session, contour.model_dump())
    await session.flush()
    for grid in structure.grids:
        await planning_services.create_grid(session, grid.model_dump())
    await session.flush()
    for profile in structure.profiles:
        await planning_services.create_profile(session, profile.model_dump())
    await session.flush()
    for point in structure.planned_points:
        await planning_services.create_planned_point(session, point.model_dump())
    # Полевые данные применяются после — у sampling_record FK на planned_point /
    # form_definition, поэтому вся структура должна быть во flush до apply_change.
    await session.flush()


async def _sync_executors(
    session: AsyncSession, structure: ProjectStructureV1, device_id: UUID
) -> None:
    """Исполнители пакета → общий реестр и проект. Повтор дублей не создаёт."""
    if not structure.executors:
        return
    await project_services.lock_executor_sync(session)
    for executor in structure.executors:
        # FK employee/employee_alias → accounts.device: телефон исполнителя может быть ещё
        # незнаком серверу (пакет привёз другой телефон).
        executor_device = executor.device_id or device_id
        await ensure_device(session, executor_device)
        await project_services.sync_executor(
            session,
            structure.project.id,
            executor.id,
            executor.full_name,
            device_id=executor_device,
            position=executor.role,
        )


def _outcome_payload(outcome: ChangeOutcome) -> dict[str, Any]:
    """ChangeOutcome → JSON-safe строка `ChangeResult` (хранится в project_package.result)."""
    return {
        "change_id": str(outcome.change_id) if outcome.change_id else None,
        "entity_id": str(outcome.entity_id),
        "result": outcome.result,
        "new_version": outcome.new_version,
        "reason": outcome.reason,
    }


# --- export: пакет структуры сервер → телефон (ADR-0002 §3, зеркало import) ----
#
# Структура десктоп-проекта уезжает телефону ТЕМ ЖЕ форматом `format_v1`, что приходит
# импортом (`ProjectStructureV1` + `PackageManifest`), — чтобы представление было
# одинаково по HTTP (multipart) и в ZIP-файле. Здесь БД → типизированный `PackageRequest`;
# сериализацию в байты делает `sync.package.writer.write_package` (зеркало `reader`).
# ОБЪЁМ: как в format_v1 — project → form_definition → contour → grid → profile →
# planned_point + исполнители. Справочники/медиа — следующим заходом.


async def build_export_package(
    session: AsyncSession, project_id: UUID, device_id: UUID
) -> PackageRequest:
    """Собрать `PackageRequest(direction='export')` со структурой проекта из БД.

    Геометрия едет GeoJSON (через `ST_AsGeoJSON`, WGS 84), как в выдаче `pull` и в
    импорте. `counts` считаются по факту (телефон сверяет целостность), `requires_files`
    пуст — структура не ссылается на блобы (подложки идут через `server_files`/GET files).
    Нет проекта → `PackageRejected(404)`.
    """
    project = await session.get(ProjectORM, project_id)
    if project is None:
        raise PackageRejected(404, {"code": "project_not_found"})

    forms = (
        await session.execute(
            select(FormDefinitionORM).where(FormDefinitionORM.project_id == project_id)
        )
    ).scalars().all()
    contour_rows = (
        await session.execute(
            select(ContourORM, func.ST_AsGeoJSON(ContourORM.geom))
            .where(ContourORM.project_id == project_id)
        )
    ).all()
    grid_rows = (
        await session.execute(
            select(GridORM, func.ST_AsGeoJSON(GridORM.start_point))
            .where(GridORM.project_id == project_id)
        )
    ).all()
    profiles = (
        await session.execute(
            select(ProfileORM)
            .where(ProfileORM.project_id == project_id, ProfileORM.deleted_at.is_(None))
        )
    ).scalars().all()
    point_rows = (
        await session.execute(
            select(PlannedPointORM, func.ST_AsGeoJSON(PlannedPointORM.geom))
            .where(PlannedPointORM.project_id == project_id, PlannedPointORM.deleted_at.is_(None))
        )
    ).all()
    executors = (
        await session.execute(
            select(EmployeeORM)
            .join(ProjectEmployeeORM, ProjectEmployeeORM.employee_id == EmployeeORM.id)
            .where(
                ProjectEmployeeORM.project_id == project_id,
                ProjectEmployeeORM.removed_at.is_(None),
            )
        )
    ).scalars().all()
    aliases = await project_services.aliases_of(session, [e.id for e in executors])

    structure = ProjectStructureV1(
        project=ProjectV1(
            id=project.id, name=project.name, mode=_enum_val(project.mode),
            site_name=project.site_name, timezone=project.timezone, crs=_enum_val(project.crs),
            utm_zone=project.utm_zone, created_on=project.created_on,
            structure_version=project.structure_version,
        ),
        form_definitions=[
            FormDefinitionV1(
                id=f.id, project_id=f.project_id, scope=_enum_val(f.scope),
                version_no=f.version_no, fields=f.fields, sampled_rule=f.sampled_rule,
            )
            for f in forms
        ],
        contours=[
            ContourV1(
                id=c.id, project_id=c.project_id, geom=json.loads(geo),
                source=_enum_val(c.source), source_file=c.source_file,
            )
            for c, geo in contour_rows
        ],
        grids=[
            GridV1(
                id=g.id, project_id=g.project_id, contour_id=g.contour_id,
                profile_step_m=float(g.profile_step_m), picket_step_m=float(g.picket_step_m),
                azimuth_deg=float(g.azimuth_deg), start_point=json.loads(sp),
                algorithm_version=g.algorithm_version,
            )
            for g, sp in grid_rows
        ],
        profiles=[
            ProfileV1(
                id=p.id, project_id=p.project_id, grid_id=p.grid_id, upload_id=p.upload_id,
                profile_no=p.profile_no, name=p.name,
            )
            for p in profiles
        ],
        planned_points=[
            PlannedPointV1(
                id=pp.id, profile_id=pp.profile_id, project_id=pp.project_id, name=pp.name,
                profile_no=pp.profile_no, picket_no=pp.picket_no, origin=_enum_val(pp.origin),
                geom=json.loads(geo),
            )
            for pp, geo in point_rows
        ],
        executors=[_executor_out(e, aliases.get(e.id, []), device_id) for e in executors],
    )
    counts = {
        "form_definition": len(forms),
        "contour": len(contour_rows),
        "grid": len(grid_rows),
        "profile": len(profiles),
        "planned_point": len(point_rows),
        "executor": len(executors),
        "sampling_record": 0,
    }
    manifest = PackageManifest(
        package_id=uuid4(),
        format_version=FORMAT_VERSION,
        direction="export",
        project_id=project_id,
        device_id=device_id,
        counts=counts,
        requires_files=[],
    )
    return PackageRequest(manifest=manifest, structure=structure, field_data=[])


def _executor_out(
    employee: EmployeeORM, aliases: Sequence[EmployeeAliasORM], device_id: UUID
) -> ExecutorV1:
    """Исполнитель для телефона. `id` — alias этого телефона, иначе самый ранний alias
    (ZIP могли скачать не с телефона, и полевые записи подписаны alias), иначе employee.id."""
    own = next((a.alias_id for a in aliases if a.from_device == device_id), None)
    first = aliases[0].alias_id if aliases else employee.id
    return ExecutorV1(
        id=own or first,
        full_name=employee.full_name,
        device_id=employee.added_from_device,
        role=employee.position,
        employee_id=employee.id,
        alias_ids=[a.alias_id for a in aliases],
    )


# --- pull: дельты сервер → телефон (ADR-0002 §5) ------------------------------
#
# ОБЪЁМ: pull отдаёт только полевые дельты (`sampling_record`; media — следующим
# заходом). СТРУКТУРА проекта сюда НЕ входит — она уезжает телефону export-пакетом
# (`sync.package.writer` + `GET /sync/package`), тем же форматом `format_v1`, что и
# импорт, чтобы представление структуры было одинаково по HTTP и в ZIP-файле.
# Томбстоуны (`deleted`) приедут с миграцией `deleted_at` (ADR-0005). `server_files`
# несёт sha256 подложек `basemap` (байты — по `GET /sync/files/{sha256}`). Курсор
# строгий: `server_seq > since`, порядок по возрастанию.


@dataclass
class PulledRow:
    """Одна строка выдачи pull (→ app.sync.v1.schemas.PullRow)."""

    entity: str
    server_seq: int
    record_version: int
    deleted: bool
    data: dict[str, Any]


@dataclass
class PullPage:
    """Порция pull + курсор и пагинация (→ PullResponse)."""

    rows: list[PulledRow]
    next_seq: int
    has_more: bool
    server_files: list[str]


async def pull(
    session: AsyncSession, device_id: UUID, since: int, limit: int
) -> PullPage:
    """Полевые изменения проектов устройства со `server_seq > since`, по возрастанию.

    Проекты берутся из `device_project` (нет привязок → пустая порция, курсор на месте).
    Берём `limit + 1` строк: «лишняя» означает продолжение (`has_more`), в выдачу не
    попадает. `next_seq` — `server_seq` последней отданной строки (или сам `since`, если
    нового нет), телефон повторяет с `since = next_seq`, пока `has_more`. Структуру pull
    не отдаёт — она доставляется export-пакетом (`GET /sync/package`).
    """
    project_ids = (
        await session.execute(
            select(DeviceProjectORM.project_id).where(
                DeviceProjectORM.device_id == device_id
            )
        )
    ).scalars().all()
    if not project_ids:
        return PullPage(rows=[], next_seq=since, has_more=False, server_files=[])

    geom = func.ST_AsGeoJSON(SamplingRecordORM.geom_fact).label("geom")
    fetched = (
        await session.execute(
            select(SamplingRecordORM, geom)
            .where(SamplingRecordORM.project_id.in_(project_ids))
            .where(SamplingRecordORM.server_seq > since)
            .order_by(SamplingRecordORM.server_seq)
            .limit(limit + 1)
        )
    ).all()

    has_more = len(fetched) > limit
    rows = [
        PulledRow(
            entity="sampling_record",
            server_seq=rec.server_seq,
            record_version=rec.record_version,
            deleted=False,
            data=_record_data(rec, geom_json),
        )
        for rec, geom_json in fetched[:limit]
    ]
    next_seq = rows[-1].server_seq if rows else since
    server_files = await _pull_server_files(session, project_ids)
    return PullPage(rows=rows, next_seq=next_seq, has_more=has_more, server_files=server_files)


async def _pull_server_files(session: AsyncSession, project_ids: Sequence[UUID]) -> list[str]:
    """sha256 блобов к докачке по проектам устройства (подложки `basemap`).

    `basemap` — не `SyncedMixin` (нет `server_seq`), поэтому в pull-строки не входит: его
    байты телефон тянет по `GET /sync/files/{sha256}`. Отдаём полный набор непзаблокированных
    подложек на каждой странице — список короткий, а телефон всё равно дедуплицирует через
    `files/missing`. Медиа (построчный скоуп) — следующим заходом.
    """
    return list(
        (
            await session.execute(
                select(BasemapORM.sha256)
                .where(BasemapORM.project_id.in_(project_ids))
                .where(BasemapORM.is_blocked.is_(False))
                .distinct()
            )
        ).scalars().all()
    )


def _enum_val(value: Any) -> Any:
    """StrEnum → его строковое значение; None и обычные значения — как есть."""
    return value.value if hasattr(value, "value") else value


def _record_data(row: SamplingRecordORM, geom_json: str | None) -> dict[str, Any]:
    """Поля карточки для `PullRow.data` (JSON-safe; геометрия — GeoJSON из ST_AsGeoJSON)."""
    return {
        "id": str(row.id),
        "project_id": str(row.project_id),
        "planned_point_id": str(row.planned_point_id),
        "form_definition_id": str(row.form_definition_id),
        "sample_no": row.sample_no,
        "status": _enum_val(row.status),
        "not_sampled_reason": row.not_sampled_reason,
        "values": row.values or {},
        "executors": [str(e) for e in (row.executors or [])],
        "documented_at": row.documented_at.isoformat() if row.documented_at else None,
        "geom_fact": json.loads(geom_json) if geom_json else None,
        "fact_source": _enum_val(row.fact_source),
        "altitude_m": row.altitude_m,
        "h_accuracy_m": row.h_accuracy_m,
        "v_accuracy_m": row.v_accuracy_m,
        "device_id": str(row.device_id) if row.device_id else None,
        "last_source": _enum_val(row.last_source),
        "record_version": row.record_version,
    }
