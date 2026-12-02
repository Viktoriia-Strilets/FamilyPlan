
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app import schemas
from app.models import UserModel
from app.core.dependencies import get_current_user
from app.core.security import create_user_access_token
from app.services import user_service


router = APIRouter(tags=["Users"])


@router.get(
    "/users",
    response_model=list[schemas.UserResponse]
)
def get_users(
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_user)
):
    return user_service.get_users(db, current_user)


@router.get(
    "/users/me",
    response_model=schemas.UserResponse
)
def read_users_me(
    current_user: UserModel = Depends(get_current_user)
):
    invite_code = (
        current_user.family.invite_code
        if current_user.family
        else None
    )

    return {
        "id": current_user.id,
        "username": current_user.username,
        "email": current_user.email,
        "role": current_user.role,
        "family_id": current_user.family_id,
        "family_invite_code": invite_code
    }


@router.put(
    "/users/{user_id}",
    response_model=schemas.UserResponse
)
def update_user_profile(
    user_id: int,
    user_update: schemas.UserUpdate,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_user)
):
    # Звичайне редагування профілю дозволене лише для себе.
    # Зміну ролі іншого користувача обробляє той самий сервіс,
    # але лише за умови, що запит виконує голова його родини.
    if current_user.id != user_id:
        if (
            current_user.role != "head"
            or current_user.family_id is None
        ):
            raise HTTPException(
                status_code=403,
                detail="Можна редагувати тільки власний профіль"
            )

    user = user_service.get_user_by_id(db, user_id)

    if user.family_id != current_user.family_id:
        raise HTTPException(
            status_code=403,
            detail="Не можна змінювати дані користувача іншої родини"
        )

    # Голова може змінити роль іншого учасника,
    # але не його ім'я або електронну пошту.
    if current_user.id != user_id:
        if (
            user_update.username is not None
            or user_update.email is not None
        ):
            raise HTTPException(
                status_code=403,
                detail="Можна змінювати лише роль іншого учасника"
            )

    user = user_service.update_user(
        db,
        user,
        user_update,
        current_user
    )

    new_token = create_user_access_token(user)

    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "role": user.role,
        "family_id": user.family_id,
        "access_token": new_token
    }


@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: UserModel = Depends(get_current_user)
):
    if current_user.role == "admin":
        raise HTTPException(
            status_code=403,
            detail="Адміністратор не може видаляти окремі акаунти"
        )

    user = user_service.get_user_by_id(db, user_id)

    # Користувач може видалити власний акаунт.
    is_self_delete = current_user.id == user.id

    # Голова може видалити звичайного учасника своєї родини.
    is_head_deleting_member = (
        current_user.role == "head"
        and current_user.family_id is not None
        and current_user.family_id == user.family_id
        and user.role == "member"
    )

    if not is_self_delete and not is_head_deleting_member:
        raise HTTPException(
            status_code=403,
            detail="Недостатньо прав для видалення цього користувача"
        )

    return user_service.delete_user(db, user)
