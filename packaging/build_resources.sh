#!/usr/bin/env bash
# Собрать каталог resources/ для Electron-бандла (опция B: портативный Python).
#
# Итоговый layout (кладётся в app.resourcesPath через electron-builder extraResources):
#   packaging/resources/
#   ├── python/<os>/        портативный CPython (python-build-standalone) + deps + пакет app
#   ├── migrations/         data для Alembic (читается по APP_RESOURCE_ROOT)
#   ├── alembic.ini
#   ├── schema_v4.sql
#   └── pg-portable/<os>/   портативный PostgreSQL+PostGIS (копия из репозитория)
#
# ВАЖНО: нативные колёса (psycopg[binary], pydantic-core, shapely, argon2) ставятся под
# ТЕКУЩУЮ ОС. Кросс-сборка не поддерживается — запускай скрипт НА целевой ОС
# (linux-бандл на Linux, windows-бандл на Windows через Git Bash/WSL-эквивалент).
#
# Параметры (env):
#   TARGET_OS   linux | windows      (по умолчанию — текущая: linux)
#   PY_VERSION  версия CPython        (по умолчанию 3.12.8)
#   PBS_RELEASE тег python-build-standalone (по умолчанию 20241219)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
OUT="$REPO_ROOT/packaging/resources"
CACHE="$REPO_ROOT/packaging/.cache"

TARGET_OS="${TARGET_OS:-linux}"
PY_VERSION="${PY_VERSION:-3.12.8}"
PBS_RELEASE="${PBS_RELEASE:-20241219}"

case "$TARGET_OS" in
  linux)   PBS_TRIPLE="x86_64-unknown-linux-gnu"; PY_BIN="python/linux/bin/python3" ;;
  windows) PBS_TRIPLE="x86_64-pc-windows-msvc";    PY_BIN="python/windows/python.exe" ;;
  *) echo "неизвестный TARGET_OS: $TARGET_OS (ожидается linux|windows)" >&2; exit 2 ;;
esac

PBS_URL="https://github.com/astral-sh/python-build-standalone/releases/download/${PBS_RELEASE}/cpython-${PY_VERSION}+${PBS_RELEASE}-${PBS_TRIPLE}-install_only.tar.gz"
PY_DIR="$OUT/python/$TARGET_OS"
PY="$OUT/$PY_BIN"

echo ">> очистка $OUT"
rm -rf "$OUT"
mkdir -p "$PY_DIR" "$CACHE"

echo ">> портативный Python: $PBS_URL"
TARBALL="$CACHE/cpython-${PY_VERSION}-${PBS_RELEASE}-${TARGET_OS}.tar.gz"
[ -f "$TARBALL" ] || curl -fL "$PBS_URL" -o "$TARBALL"
# install_only-архив содержит верхнюю папку python/ — срезаем её в $PY_DIR.
tar -xzf "$TARBALL" -C "$PY_DIR" --strip-components=1

echo ">> установка проекта (deps + пакет app) в портативный Python"
"$PY" -m pip install --upgrade pip
"$PY" -m pip install "$REPO_ROOT"   # из pyproject: app* + зависимости

echo ">> data-файлы миграций рядом с бандлом"
cp -r "$REPO_ROOT/migrations" "$OUT/migrations"
cp "$REPO_ROOT/alembic.ini" "$OUT/alembic.ini"
cp "$REPO_ROOT/schema_v4.sql" "$OUT/schema_v4.sql"
# Выкидываем скомпилированный мусор, если затесался.
find "$OUT/migrations" -name '__pycache__' -type d -prune -exec rm -rf {} +

echo ">> портативный PostgreSQL"
PG_SRC="${PG_BUNDLE_ROOT:-$REPO_ROOT/pg-portable}/$TARGET_OS"
if [ -d "$PG_SRC" ]; then
  mkdir -p "$OUT/pg-portable/$TARGET_OS"
  cp -r "$PG_SRC/." "$OUT/pg-portable/$TARGET_OS/"
else
  echo "   !! $PG_SRC не найден — pg-portable не в git (см. .gitignore)." >&2
  echo "   !! Доставь бандл Postgres отдельно или задай PG_BUNDLE_ROOT." >&2
fi

echo ">> готово: $OUT"
echo "   проверка: APP_RESOURCE_ROOT=$OUT PG_BUNDLE_ROOT=$OUT/pg-portable USE_BUNDLED_DB=1 \\"
echo "             $PY -m app.desktop_launcher"
