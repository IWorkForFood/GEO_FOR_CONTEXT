"""Фундамент one-click-launch: `resource_root` и in-process миграции (ветка freeze-ready).

`resource_root` — единая точка базового пути к data-ресурсам (alembic.ini, migrations/,
schema_v4.sql), чтобы код не привязывался к структуре репозитория (в заморозке её нет).
`_run_migrations` переведён с подпроцесса `python -m alembic` на Alembic Python-API —
проверяем, что он поднимает схему с нуля на чистой БД.
"""

from __future__ import annotations

from sqlalchemy import create_engine, text

from app.shared.resources import resource_root


def test_resource_root_dev_points_at_repo() -> None:
    """В dev базовый путь = корень репозитория: рядом лежат ini, sql и migrations/."""
    root = resource_root()
    assert (root / "alembic.ini").is_file()
    assert (root / "schema_v4.sql").is_file()
    assert (root / "migrations").is_dir()


def test_resource_root_env_override(monkeypatch, tmp_path) -> None:
    """`APP_RESOURCE_ROOT` переопределяет путь (сборка укажет каталог ресурсов)."""
    monkeypatch.setenv("APP_RESOURCE_ROOT", str(tmp_path))
    assert resource_root() == tmp_path.resolve()


def test_run_migrations_in_process_on_fresh_db(monkeypatch) -> None:
    """In-process `_run_migrations` поднимает все 7 схем и доводит alembic_version до head.

    Отдельный контейнер (не session-БД conftest): нужна ПУСТАЯ база, чтобы проверить
    прогон с нуля. Миграции синхронные (env.py), поэтому обычный sync-движок; host —
    127.0.0.1 (а не localhost).
    """
    from testcontainers.postgres import PostgresContainer

    with PostgresContainer("postgis/postgis:16-3.4") as pg:
        url = (
            pg.get_connection_url()
            .replace("postgresql+psycopg2://", "postgresql+psycopg://")
            .replace("localhost", "127.0.0.1")
        )
        monkeypatch.setenv("DATABASE_URL", url)

        from app.main import _run_migrations

        _run_migrations()  # программно, без подпроцесса

        eng = create_engine(url)
        with eng.connect() as c:
            version = c.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
            schemas = c.execute(
                text(
                    "SELECT count(*) FROM information_schema.schemata WHERE schema_name IN "
                    "('accounts','project','planning','field_data','reports','sync','platform')"
                )
            ).scalar_one()
            # чейн дошёл до seed-ревизии 0004 (главный геолог)
            user = c.execute(
                text("SELECT count(*) FROM accounts.user_account WHERE login = 'glavgeolog'")
            ).scalar_one()
        eng.dispose()

    assert version  # head достигнут
    assert schemas == 7
    assert user == 1
