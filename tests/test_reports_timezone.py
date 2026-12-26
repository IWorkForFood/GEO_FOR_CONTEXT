"""Unit-тесты местного времени участка для документов (app/reports/timezone.py)."""

from __future__ import annotations

from datetime import datetime, timezone

from app.reports import timezone as tz


def test_utc_to_local_offset() -> None:
    # 2026-06-01 22:00 UTC в Красноярске (UTC+7) — это уже 2026-06-02 05:00.
    dt = datetime(2026, 6, 1, 22, 0, tzinfo=timezone.utc)
    local = tz.to_local(dt, "Asia/Krasnoyarsk")
    assert (local.year, local.month, local.day, local.hour) == (2026, 6, 2, 5)


def test_naive_treated_as_utc() -> None:
    # Наивный datetime трактуется как UTC, результат не зависит от пояса сервера.
    naive = datetime(2026, 1, 15, 3, 0)
    aware = datetime(2026, 1, 15, 3, 0, tzinfo=timezone.utc)
    assert tz.to_local(naive, "Asia/Yekaterinburg") == tz.to_local(aware, "Asia/Yekaterinburg")


def test_format_datetime_local() -> None:
    dt = datetime(2026, 6, 1, 22, 0, tzinfo=timezone.utc)
    assert tz.format_datetime(dt, "Asia/Krasnoyarsk") == "02.06.2026 05:00"


def test_format_date_and_time() -> None:
    dt = datetime(2026, 6, 1, 22, 0, tzinfo=timezone.utc)
    assert tz.format_date(dt, "Asia/Krasnoyarsk") == "02.06.2026"
    assert tz.format_time(dt, "Asia/Krasnoyarsk") == "05:00"


def test_none_renders_empty() -> None:
    assert tz.format_datetime(None, "Europe/Moscow") == ""
    assert tz.format_date(None, "Europe/Moscow") == ""
    assert tz.format_time(None, "Europe/Moscow") == ""
