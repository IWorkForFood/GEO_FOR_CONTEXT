"""Реализация очереди задач на таблице `platform.job` (§5.4).

Воркер берёт задачи `SELECT … FOR UPDATE SKIP LOCKED`. Эту реализацию видит только
`main.py` (import-linter `adapters-behind-doors`); доменные модули ходят через
`app.platform.jobs.api.JobQueue`. Допустима замена на Procrastinate поверх той же
PostgreSQL — тогда этот файл меняется, интерфейс нет.
"""

from __future__ import annotations

from app.platform.jobs.api import JobQueue, JobState
from app.platform.models import JobORM

__all__ = ["PgTableJobQueue", "JobORM"]


class PgTableJobQueue:
    """Реализует `app.platform.jobs.api.JobQueue` поверх таблицы `platform.job`."""

    # TODO (next pass): enqueue/progress/complete/fail через сессию и JobORM;
    #                   воркер с SELECT ... FOR UPDATE SKIP LOCKED.
    def enqueue(self, kind: str, payload: dict) -> int:  # pragma: no cover - заглушка
        raise NotImplementedError

    def progress(self, job_id: int) -> JobState:  # pragma: no cover - заглушка
        raise NotImplementedError

    def complete(self, job_id: int, result_path: str | None) -> None:  # pragma: no cover
        raise NotImplementedError

    def fail(self, job_id: int, error: str) -> None:  # pragma: no cover - заглушка
        raise NotImplementedError


_: JobQueue = PgTableJobQueue()  # проверка соответствия протоколу
