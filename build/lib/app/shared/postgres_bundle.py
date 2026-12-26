"""Запуск bundled PostgreSQL+PostGIS в зависимости от ОС (десктоп-компоновка).

Приложение поставляется вместе с переносимым PostgreSQL (папка `pg-portable/`
с подпапками `linux/` и `windows/`). При старте нужно:

1. по текущей ОС выбрать нужный бандл;
2. выставить окружение, чтобы нашлись bundled-библиотеки и данные PROJ/GDAL
   (на Linux — через `LD_LIBRARY_PATH`, на Windows — через `PATH`; пути к
   GIS-данным у платформ РАЗНЫЕ);
3. при необходимости создать кластер (`initdb`), запустить сервер (`pg_ctl`)
   и отдать DSN для подключения.

Логика один-в-один повторяет проверенные `pg-portable/<os>/run.{sh,bat}`,
но управляется из Python — чтобы бэкенд сам поднимал БД (Electron спавнит
Python, Python спавнит PostgreSQL). См. память «Desktop packaging architecture».

Данные кластера (PGDATA) по умолчанию кладутся в пользовательскую папку, а НЕ
внутрь бандла: каталог установки может быть read-only, а `run.*` держат data
рядом только для демо (о чём в них и написано).
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

# Корень с бандлами. По умолчанию — `pg-portable/` в корне репозитория (рядом
# с `app/`), чтобы dev работал без настройки на любой машине: путь считается
# относительно этого файла (app/shared/postgres_bundle.py → parents[2] = корень),
# а не от домашней папки. В собранном приложении структура другая (папка
# resources рядом с бинарником) — там путь задаётся через `PG_BUNDLE_ROOT`.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_DEFAULT_BUNDLE_ROOT = _REPO_ROOT / "pg-portable"

# Значения по умолчанию совпадают с run.sh / run.bat.
_DEFAULT_PORT = 54399
_DEFAULT_HOST = "127.0.0.1"
_DEFAULT_USER = "postgres"

# БД приложения. initdb создаёт только служебную `postgres`; рабочую БД
# (как в DATABASE_URL и docker-compose) создаём отдельно — см. ensure_database.
_DEFAULT_DBNAME = "geofield"

# Имя папки под пользовательские данные (PGDATA и пр.) в userData-каталоге ОС.
# Неймспейснуто продуктом: родовое "desktop-server" могло бы столкнуться с
# чужим приложением по тому же пути (~/.local/share/<name>/pgdata).
_APP_DIR_NAME = "geofield-desktop-server"

# Таймауты на дочерние процессы (сек). Без них зависший pg_ctl/psql подвесил бы
# весь старт приложения молча (см. историю с наследованием pipe на Windows) —
# лучше упасть с внятной ошибкой. `start`/`stop` с `-w` обычно укладываются в
# секунды; initdb (создание кластера) ощутимо дольше, особенно на первом старте.
_DEFAULT_TIMEOUT = 60.0
_INITDB_TIMEOUT = 180.0

# Windows: подавляем модальные hard-error диалоги у дочерних процессов. Если у
# bundled-бинарника (initdb/pg_ctl/postgres/psql) не хватает DLL — например
# `MSVCP140.dll`, от которой зависят ICU-библиотеки, — система по умолчанию
# показывает модальное окно «...не найдена». Процесс запущен неинтерактивно,
# окно нажать некому, и старт виснет на нём вместо того, чтобы упасть с ошибкой.
# Режим ошибок процесс-глобальный и наследуется дочерними процессами, поэтому
# ставим его один раз при импорте. Не чинит отсутствие DLL (её всё равно надо
# доложить в бандл), но превращает «тихое зависание» во внятный сбой.
if sys.platform.startswith("win"):
    import ctypes

    _SEM_FAILCRITICALERRORS = 0x0001
    _SEM_NOGPFAULTERRORBOX = 0x0002
    ctypes.windll.kernel32.SetErrorMode(
        _SEM_FAILCRITICALERRORS | _SEM_NOGPFAULTERRORBOX
    )


class UnsupportedPlatformError(RuntimeError):
    """Для текущей ОС нет бандла PostgreSQL."""


@dataclass(frozen=True)
class BundleConfig:
    """Разрешённые пути и параметры подключения для конкретной ОС."""

    os_name: str  # "linux" | "windows"
    root: Path  # корень бандла, например pg-portable/linux
    data_dir: Path  # PGDATA (пользовательская папка, вне бандла)
    host: str
    port: int
    user: str
    dbname: str  # рабочая БД приложения (создаётся через ensure_database)
    env: dict[str, str]  # окружение для дочерних процессов PostgreSQL

    @property
    def bin_dir(self) -> Path:
        return self.root / "bin"

    def exe(self, name: str) -> Path:
        """Путь к утилите бандла с учётом расширения .exe на Windows."""
        suffix = ".exe" if self.os_name == "windows" else ""
        return self.bin_dir / f"{name}{suffix}"

    def dsn(self, *, driver: str = "postgresql+psycopg", dbname: str | None = None) -> str:
        """Строка подключения SQLAlchemy к поднятому серверу бандла.

        По умолчанию — к рабочей БД приложения (`self.dbname`). Для служебных
        операций (создать рабочую БД) явно передают `dbname="postgres"`.
        """
        return f"{driver}://{self.user}@{self.host}:{self.port}/{dbname or self.dbname}"


def _detect_os_name() -> str:
    """Имя подпапки бандла по текущей платформе."""
    platform = sys.platform
    if platform.startswith("linux"):
        return "linux"
    if platform.startswith("win"):
        return "windows"
    # macOS (darwin) и прочее — бандла нет.
    raise UnsupportedPlatformError(
        f"Нет bundled PostgreSQL для платформы {platform!r} "
        "(поддерживаются linux и windows)."
    )


def _user_data_dir(app_dir_name: str) -> Path:
    """Пользовательская папка под изменяемые данные (аналог userData)."""
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Local"
    else:
        # Linux: XDG_DATA_HOME, иначе ~/.local/share
        base = os.environ.get("XDG_DATA_HOME")
        root = Path(base) if base else Path.home() / ".local" / "share"
    return root / app_dir_name


def _build_env(os_name: str, root: Path) -> dict[str, str]:
    """Окружение для дочерних процессов PostgreSQL (как в run.sh / run.bat).

    Пути к GIS-данным у Linux и Windows различаются — поэтому ветвим явно.
    """
    env = dict(os.environ)
    if os_name == "linux":
        lib = os.pathsep.join([str(root / "lib" / "bundle"), str(root / "lib")])
        prev = env.get("LD_LIBRARY_PATH")
        env["LD_LIBRARY_PATH"] = f"{lib}{os.pathsep}{prev}" if prev else lib
        env["PROJ_DATA"] = str(root / "share" / "gis" / "proj")
        env["GDAL_DATA"] = str(root / "share" / "gis" / "gdal")
    else:  # windows
        # DLL (geos/proj/gdal) лежат в bin\ рядом с .exe — достаточно PATH.
        env["PATH"] = f"{root / 'bin'}{os.pathsep}{env.get('PATH', '')}"
        env["PROJ_DATA"] = str(root / "share" / "contrib" / "postgis-3.7" / "proj")
        env["GDAL_DATA"] = str(root / "gdal-data")
    return env


def resolve_config(
    *,
    bundle_root: Path | None = None,
    data_dir: Path | None = None,
) -> BundleConfig:
    """Собрать конфигурацию бандла для текущей ОС.

    Переопределения (приоритет: аргумент → переменная окружения → дефолт):
      bundle_root — `PG_BUNDLE_ROOT`;
      data_dir    — `PGDATA`;
      host/port/user/dbname — `PGHOST` / `PGPORT` / `PGUSER` / `PGDATABASE`.
    """
    os_name = _detect_os_name()

    root_base = (
        bundle_root
        or (Path(os.environ["PG_BUNDLE_ROOT"]) if os.environ.get("PG_BUNDLE_ROOT") else None)
        or _DEFAULT_BUNDLE_ROOT
    )
    root = (root_base / os_name).resolve()
    if not (root / "bin").is_dir():
        raise UnsupportedPlatformError(
            f"Бандл не найден: {root}. Задайте PG_BUNDLE_ROOT на корень pg-portable."
        )

    pgdata = (
        data_dir
        or (Path(os.environ["PGDATA"]) if os.environ.get("PGDATA") else None)
        or (_user_data_dir(_APP_DIR_NAME) / "pgdata")
    )

    return BundleConfig(
        os_name=os_name,
        root=root,
        data_dir=pgdata.resolve(),
        host=os.environ.get("PGHOST", _DEFAULT_HOST),
        port=int(os.environ.get("PGPORT", _DEFAULT_PORT)),
        user=os.environ.get("PGUSER", _DEFAULT_USER),
        dbname=os.environ.get("PGDATABASE", _DEFAULT_DBNAME),
        env=_build_env(os_name, root),
    )


def _run(
    cfg: BundleConfig,
    exe: str,
    args: list[str],
    *,
    check: bool = True,
    timeout: float = _DEFAULT_TIMEOUT,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(cfg.exe(exe)), *args],
        env=cfg.env,
        check=check,
        stdin=subprocess.DEVNULL,  # не ждать ввода (напр. приглашения пароля)
        capture_output=True,
        text=True,
        errors="replace",  # вывод Windows не всегда UTF-8 — не падать на декоде
        timeout=timeout,
    )


def cluster_exists(cfg: BundleConfig) -> bool:
    """Инициализирован ли кластер в PGDATA."""
    return (cfg.data_dir / "PG_VERSION").is_file()


def is_running(cfg: BundleConfig) -> bool:
    """Запущен ли сервер на этом PGDATA (по коду возврата `pg_ctl status`)."""
    if not cluster_exists(cfg):
        return False
    result = _run(cfg, "pg_ctl", ["-D", str(cfg.data_dir), "status"], check=False)
    return result.returncode == 0


def init_cluster(cfg: BundleConfig) -> None:
    """Создать кластер (`initdb`), если его ещё нет."""
    if cluster_exists(cfg):
        return
    cfg.data_dir.parent.mkdir(parents=True, exist_ok=True)
    _run(
        cfg,
        "initdb",
        ["-D", str(cfg.data_dir), "-U", cfg.user, "--no-locale", "-E", "UTF8"],
        timeout=_INITDB_TIMEOUT,
    )




def start(cfg: BundleConfig) -> None:

    """Запустить сервер бандла (idempotent).

    ВАЖНО (Windows): здесь НЕЛЬЗЯ использовать `capture_output=True` (как в
    `_run`). `pg_ctl ... start` порождает долгоживущий `postgres`, который на
    Windows НАСЛЕДУЕТ хэндлы stdout/stderr родителя. Если это pipe от
    `subprocess.run`, то чтение до EOF не завершится никогда (пишущий конец
    держит живой `postgres`) — вызов зависнет, бэкенд не поднимется, а Electron
    по таймауту/при закрытии прибьёт всё дочернее дерево (Job Object). Поэтому
    вывод `pg_ctl` направляем в файл-лог (как консоль в run.bat): внук наследует
    файловый хэндл безвредно. Сам сервер пишет туда же через `-l`.
    """
    
    if is_running(cfg):
        return
    log = cfg.data_dir / "server.log"
    ctl_log = cfg.data_dir / "pg_ctl.log"
    args = [
        str(cfg.exe("pg_ctl")),
        "-D", str(cfg.data_dir),
        "-w",
        "-l", str(log),
        "-o", f"-p {cfg.port} -h {cfg.host}",
        "start",
    ]
    with open(ctl_log, "a", encoding="utf-8") as logfile:
        subprocess.run(
            args,
            env=cfg.env,
            check=True,
            stdin=subprocess.DEVNULL,
            stdout=logfile,
            stderr=subprocess.STDOUT,
            timeout=_DEFAULT_TIMEOUT,
        )


def stop(cfg: BundleConfig) -> None:
    """Остановить сервер бандла (idempotent)."""
    if not is_running(cfg):
        return
    _run(cfg, "pg_ctl", ["-D", str(cfg.data_dir), "-w", "stop"])


def _psql(cfg: BundleConfig, args: list[str], *, check: bool = True) -> subprocess.CompletedProcess[str]:
    """Клиент psql бандла к служебной БД `postgres` (создание рабочей БД и т. п.)."""
    return _run(
        cfg,
        "psql",
        ["-w", "-h", cfg.host, "-p", str(cfg.port), "-U", cfg.user, "-d", "postgres", *args],
        check=check,
    )


def database_exists(cfg: BundleConfig) -> bool:
    """Существует ли рабочая БД приложения (`cfg.dbname`) в кластере."""
    literal = cfg.dbname.replace("'", "''")  # строковый литерал: удваиваем кавычки
    result = _psql(
        cfg,
        ["-tAc", f"SELECT 1 FROM pg_database WHERE datname = '{literal}'"],
        check=False,
    )
    return result.returncode == 0 and result.stdout.strip() == "1"


def ensure_database(cfg: BundleConfig) -> None:
    """Создать рабочую БД приложения, если её ещё нет (idempotent).

    `initdb` создаёт только служебную `postgres`; приложение (DATABASE_URL,
    миграции) работает с отдельной БД. Схему/расширения наполняют миграции.
    """
    if database_exists(cfg):
        return
    # Имя БД — идентификатор: кавычим двойными, чтобы оно не разъехалось.
    _psql(cfg, ["-c", f'CREATE DATABASE "{cfg.dbname}"'])


def ensure_running(
    *,
    bundle_root: Path | None = None,
    data_dir: Path | None = None,
) -> BundleConfig:
    """Главная точка входа: выбрать бандл по ОС, поднять сервер, вернуть конфиг.

    Вызывать при старте приложения (например, из FastAPI lifespan). DSN —
    `resolve_config(...).dsn()` или `cfg.dsn()`.
    """
    cfg = resolve_config(bundle_root=bundle_root, data_dir=data_dir)
    init_cluster(cfg)
    start(cfg)
    return cfg


def bootstrap(
    *,
    bundle_root: Path | None = None,
    data_dir: Path | None = None,
) -> BundleConfig:
    """Поднять bundled-БД под текущую ОС и прописать `DATABASE_URL` на её рабочую БД.

    Полный цикл старта для десктоп-компоновки: выбрать бандл по ОС → initdb →
    запустить сервер → создать рабочую БД → выставить `DATABASE_URL`, который
    затем читают `app.db` и Alembic. Явно заданный `DATABASE_URL` не трогаем
    (`setdefault`): внешняя БД важнее бандла. Возвращает конфиг (для `stop`).
    """
    cfg = ensure_running(bundle_root=bundle_root, data_dir=data_dir)
    ensure_database(cfg)
    os.environ.setdefault("DATABASE_URL", cfg.dsn())
    return cfg
