"""Фоновые задачи — интерфейс (§5.4). Единственная «дверь» для доменных модулей.

`JobQueue` — Protocol со сменной реализацией: сейчас таблица `platform.job`
(`pg_table.py`), при переезде на сервер — Procrastinate или Celery поверх той же
PostgreSQL, интерфейс не меняется. Конкретную реализацию выбирает `main.py` по
настройке `JOBS_BACKEND`. Доменные модули импортируют только этот модуль, не
`pg_table` (import-linter `adapters-behind-doors`).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class JobState:
    id: int
    kind: str
    status: str            # queued | running | done | failed
    progress: int          # 0..100
    result_path: str | None = None
    error: str | None = None


class JobQueue(Protocol):
    def enqueue(self, kind: str, payload: dict) -> int: ...

    def progress(self, job_id: int) -> JobState: ...

    def complete(self, job_id: int, result_path: str | None) -> None: ...

    def fail(self, job_id: int, error: str) -> None: ...
