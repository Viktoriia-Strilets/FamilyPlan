
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app import schemas
from app.models import UserModel
from app.core.security import (
    verify_password,
    create_user_access_token,
    get_password_hash
)
from app.core.dependencies import get_current_user
from app.services.user_service import register_user
from app.services.activity_service import update_family_activity

router = APIRouter(tags=["Authentication"])


@router.post(
    "/users/register",
    response_model=schemas.UserResponse,
    status_code=201
)
def register(user: schemas.UserCreate, db: Session = Depends(get_db)):
    return register_user(db, user)


@router.post("/users/login")
def login(
    credentials: schemas.UserLogin,
    db: Session = Depends(get_db)
):
    user = (
        db.query(UserModel)
        .filter(UserModel.email == credentials.email)
        .first()
    )

    if not user or not verify_password(
        credentials.password,
        user.password_hash
    ):
        raise HTTPException(
            status_code=401,
            detail="Неправильна пошта або пароль"
        )

    update_family_activity(db, user)

    token = create_user_access_token(user)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user_id": user.id,
        "username": user.username,
        "role": user.role,
        "family_id": user.family_id
    }


@router.put("/users/me/password")
def change_password(
    data: schemas.PasswordChangeRequest,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_user)
):
    if not current_user.password_hash:
        raise HTTPException(
            status_code=400,
            detail="Для акаунта ще не встановлено пароль"
        )

    if not verify_password(
        data.old_password,
        current_user.password_hash
    ):
        raise HTTPException(
            status_code=400,
            detail="Неправильний поточний пароль"
        )

    current_user.password_hash = get_password_hash(
        data.new_password
    )

    db.commit()

    return {"message": "Пароль успішно змінено"}
