"""Криптопримитивы аутентификации: хеш пароля (argon2) и JWT-токен сессии.

Без БД и FastAPI — чистые функции, которые дёргают веб-слой (`router`, `deps`) и
репозиторий. Токен веб-сессии stateless (в схеме нет таблицы сессий, §7): состояние
не хранится, подпись проверяется по секрету. Секрет и срок жизни — из окружения, с
dev-значениями по умолчанию (как `_database_url` в `app/shared/db.py`).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import Argon2Error

_ph = PasswordHasher()

_JWT_ALG = "HS256"


# --- Пароли ---------------------------------------------------------------
def hash_password(password: str) -> str:
    """Хеш пароля для хранения в `user_account.password_hash`."""
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """True, если пароль соответствует хешу. Неверный пароль/битый хеш → False."""
    try:
        _ph.verify(password_hash, password)
        return True
    except Argon2Error:
        return False


def needs_rehash(password_hash: str) -> bool:
    """Хеш создан старыми параметрами и его стоит пересчитать при следующем входе."""
    return _ph.check_needs_rehash(password_hash)


# --- JWT-токен ------------------------------------------------------------
def _jwt_secret() -> str:
    return os.environ.get("AUTH_JWT_SECRET", "dev-insecure-secret-change-me-in-production-32b+")


def _token_ttl() -> timedelta:
    return timedelta(minutes=int(os.environ.get("AUTH_TOKEN_TTL_MIN", "720")))


def issue_token(user_id: UUID) -> str:
    """Выпустить подписанный токен сессии для пользователя (subject = user_id)."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "iat": now,
        "exp": now + _token_ttl(),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm=_JWT_ALG)


def decode_token(token: str) -> UUID:
    """Проверить подпись и срок, вернуть id пользователя.

    Невалидный/просроченный/с битым `sub` токен → `jwt.InvalidTokenError`.
    """
    payload = jwt.decode(token, _jwt_secret(), algorithms=[_JWT_ALG])
    try:
        return UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise jwt.InvalidTokenError("Некорректный subject в токене") from exc
