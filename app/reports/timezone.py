"""Местное время участка для документов (reports, §7).

Времена в БД хранятся в UTC (`DateTime(timezone=True)`). В документы и выгрузки они
должны идти в поясе участка (`project.timezone`) — как `app/geo.py` выводит координаты
в `project.crs`. Пересчёт UTC → пояс делается здесь только при выводе; местное время
в БД не хранится. Экспортёры (`reports/exporters/*`) форматируют времена только через
эти помощники, чтобы во всех документах пояс был одинаковым.
"""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

# Форматы документов (русские): дата дд.мм.гггг, время чч:мм.
_DATE_FMT = "%d.%m.%Y"
_TIME_FMT = "%H:%M"
_DATETIME_FMT = "%d.%m.%Y %H:%M"


def to_local(dt: datetime, tz: str) -> datetime:
    """UTC-время из БД → aware-datetime в поясе участка (`project.timezone`).

    Наивный datetime трактуется как UTC (так его отдаёт `DateTime(timezone=True)`),
    поэтому результат не зависит от пояса сервера. `tz` — IANA-зона, напр.
    `Asia/Krasnoyarsk` (то, что выбирают в мастере).
    """
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(ZoneInfo(tz))


def format_datetime(dt: datetime | None, tz: str) -> str:
    """Дата и время в поясе участка: `дд.мм.гггг чч:мм`. `None` → пустая строка."""
    return to_local(dt, tz).strftime(_DATETIME_FMT) if dt is not None else ""


def format_date(dt: datetime | None, tz: str) -> str:
    """Дата в поясе участка: `дд.мм.гггг`. `None` → пустая строка."""
    return to_local(dt, tz).strftime(_DATE_FMT) if dt is not None else ""


def format_time(dt: datetime | None, tz: str) -> str:
    """Время в поясе участка: `чч:мм`. `None` → пустая строка."""
    return to_local(dt, tz).strftime(_TIME_FMT) if dt is not None else ""
