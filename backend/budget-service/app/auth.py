"""JWT validation for Budget Service. User data is read from signed claims only."""

import os
from types import SimpleNamespace

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt

SECRET_KEY = os.getenv("SECRET_KEY")
ALGORITHM = os.getenv("ALGORITHM", "HS256")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY не заданий у змінних середовища")

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
):
    if credentials is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
        user_id = payload.get("user_id")
        role = payload.get("role")
        family_id = payload.get("family_id")
        username = payload.get("username")
        if not email or not isinstance(user_id, int) or not role:
            raise ValueError("Required JWT claims are missing")
        if family_id is not None:
            family_id = int(family_id)
    except (JWTError, TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Недійсний або застарілий токен. Увійдіть повторно.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return SimpleNamespace(
        id=user_id, email=email, username=username, role=role, family_id=family_id
    )
