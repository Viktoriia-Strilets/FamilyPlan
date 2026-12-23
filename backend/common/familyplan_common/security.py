"""Перевірка JWT та внутрішнього API-ключа між сервісами."""

import os
import secrets

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

_bearer = HTTPBearer()


def get_secret_key() -> str:
    key = os.getenv("SECRET_KEY")
    if not key:
        raise RuntimeError("SECRET_KEY не заданий у змінних середовища")
    return key


def get_algorithm() -> str:
    return os.getenv("ALGORITHM", "HS256")


def decode_access_token(token: str) -> dict:
    """Розшифровує JWT або кидає 401."""
    try:
        return jwt.decode(token, get_secret_key(), algorithms=[get_algorithm()])
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недійсний або прострочений токен",
            headers={"WWW-Authenticate": "Bearer"},
        )


def get_token_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
) -> dict:
    """Користувач із JWT без звернення до БД (Shopping, Analytics).

    Повертає dict: email, username, family_id (int), role.
    """
    payload = decode_access_token(credentials.credentials)

    email = payload.get("sub")
    family_id = payload.get("family_id")

    try:
        family_id = int(family_id)
    except (TypeError, ValueError):
        family_id = None

    if not email or family_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Некоректний токен авторизації",
        )

    return {
        "email": email,
        "username": payload.get("username"),
        "family_id": family_id,
        "role": payload.get("role"),
    }


def require_internal_key(
    x_internal_api_key: str = Header(default="", alias="X-Internal-Api-Key"),
) -> None:
    """Залежність для службових endpoint-ів, які викликають інші сервіси."""
    expected = os.getenv("INTERNAL_API_KEY", "")

    if not expected or not x_internal_api_key or not secrets.compare_digest(
        x_internal_api_key, expected
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Недійсний внутрішній API-ключ",
        )
