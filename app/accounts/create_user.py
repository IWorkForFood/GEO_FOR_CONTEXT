"""CLI для заведения веб-пользователя (первичная настройка сервера лагеря).

Нужен, чтобы в свежей базе появился первый старший геолог — иначе войти некому
(геологи входят по QR, а не паролем). Роли и права приходят из начальных данных
`schema_v4.sql`.

Запуск из корня репозитория (НЕ изнутри app/, §11):
    python -m app.accounts.create_user --login senior --password 'Secret123' \
        --role senior_geologist

По умолчанию ставится `must_change_pw=true`: при первом входе клиент обязан сменить
пароль (`POST /auth/change-password`). Флаг `--no-force-change` отключает требование.
"""

from __future__ import annotations

import argparse
import asyncio

from app.accounts import services
from app.accounts.security import hash_password
from app.db import session_scope


async def _create(login: str, password: str, role: str, force_change: bool) -> None:
    async with session_scope() as session:
        user = await services.create_user(
            session,
            login=login,
            password_hash=hash_password(password),
            role_code=role,
            must_change_pw=force_change,
        )
        await session.commit()
    print(f"Создан пользователь {user.login} ({user.role_code}), id={user.id}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Завести веб-пользователя")
    parser.add_argument("--login", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--role", default="senior_geologist")
    parser.add_argument(
        "--no-force-change",
        dest="force_change",
        action="store_false",
        help="не требовать смены пароля при первом входе",
    )
    args = parser.parse_args()
    asyncio.run(_create(args.login, args.password, args.role, args.force_change))


if __name__ == "__main__":
    main()
