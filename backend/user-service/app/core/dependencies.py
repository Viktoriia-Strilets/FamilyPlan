from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import UserModel
from app.core.config import SECRET_KEY, ALGORITHM

from app.services.activity_service import update_family_activity

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Неможливо валідувати облікові дані",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if credentials is None:
        raise credentials_exception
    try:
        payload = jwt.decode(credentials.credentials, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
        user_id = payload.get("user_id")
        if not email or user_id is None:
            raise credentials_exception
        user = db.query(UserModel).filter(UserModel.id == int(user_id), UserModel.email == email).first()
    except (JWTError, TypeError, ValueError):
        raise credentials_exception
    if user is None:
        raise credentials_exception
    
    update_family_activity(db, user)
    
    return user
