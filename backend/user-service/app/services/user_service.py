
import logging
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import UserModel, FamilyModel, OAuthAccountModel
from app.core.security import get_password_hash
from app.messaging.publisher import publish_family_deleted

from app.messaging.publisher import (
    publish_family_deleted,
    publish_family_member_created,
    publish_family_member_updated,
    publish_family_member_deleted,
)

logger = logging.getLogger(__name__)


def register_user(db: Session, user_data):
    existing_user = (
        db.query(UserModel)
        .filter(UserModel.email == user_data.email)
        .first()
    )

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="Користувач із такою електронною поштою вже існує"
        )

    if user_data.create_family:
        family_name = (user_data.family_name or "").strip()

        if not family_name:
            raise HTTPException(
                status_code=400,
                detail="Вкажіть назву нової родини"
            )

        existing_family = (
            db.query(FamilyModel)
            .filter(FamilyModel.name == family_name)
            .first()
        )

        if existing_family:
            raise HTTPException(
                status_code=400,
                detail="Родина з такою назвою вже існує"
            )

        family = FamilyModel(
            name=family_name,
            invite_code=str(uuid.uuid4())[:8].upper()
        )

        db.add(family)
        db.flush()

        role = "head"

    else:
        invite_code = (user_data.invite_code or "").strip().upper()

        if not invite_code:
            raise HTTPException(
                status_code=400,
                detail="Введіть код запрошення родини"
            )

        family = (
            db.query(FamilyModel)
            .filter(FamilyModel.invite_code == invite_code)
            .first()
        )

        if not family:
            raise HTTPException(
                status_code=404,
                detail="Родину з таким кодом запрошення не знайдено"
            )

        existing_head = (
            db.query(UserModel)
            .filter(
                UserModel.family_id == family.id,
                UserModel.role == "head"
            )
            .first()
        )

        role = "head" if existing_head is None else "member"

    db_user = UserModel(
        username=user_data.username,
        email=user_data.email,
        password_hash=get_password_hash(user_data.password),
        role=role,
        family_id=family.id
    )

    try:
        db.add(db_user)
        db.commit()
        db.refresh(db_user)
    except Exception:
        db.rollback()
        raise

    if not publish_family_member_created(db_user):
        logger.error(
            "Не вдалося опублікувати створення учасника %s",
            db_user.id,
        )

    return db_user


def get_users(db: Session, current_user: UserModel):
    if current_user.role == "admin":
        raise HTTPException(
            status_code=403,
            detail="Адміністратор не має доступу до списку окремих користувачів"
        )

    return (
        db.query(UserModel)
        .filter(UserModel.family_id == current_user.family_id)
        .all()
    )


def get_user_by_id(db: Session, user_id: int):
    user = (
        db.query(UserModel)
        .filter(UserModel.id == user_id)
        .first()
    )

    if not user:
        raise HTTPException(
            status_code=404,
            detail="Користувача не знайдено"
        )

    return user


def update_user(
    db: Session,
    user: UserModel,
    user_update,
    current_user: UserModel
):
    # Зміна ролі доступна лише голові тієї самої родини.
    if user_update.role is not None and user_update.role != user.role:
        if user_update.role not in ("head", "member"):
            raise HTTPException(
                status_code=403,
                detail="Не можна призначати роль адміністратора"
            )

        if (
            current_user.role != "head"
            or current_user.family_id is None
            or current_user.family_id != user.family_id
        ):
            raise HTTPException(
                status_code=403,
                detail="Недостатньо прав для зміни ролі користувача"
            )

        if user.role == "head" and user_update.role == "member":
            other_heads = (
                db.query(UserModel)
                .filter(
                    UserModel.id != user.id,
                    UserModel.family_id == user.family_id,
                    UserModel.role == "head"
                )
                .count()
            )

            if other_heads == 0:
                raise HTTPException(
                    status_code=400,
                    detail="Неможливо забрати роль голови: у родині має залишитися хоча б один голова"
                )

        user.role = user_update.role

    if user_update.username is not None:
        user.username = user_update.username

    if user_update.email is not None:
        existing_email = (
            db.query(UserModel)
            .filter(
                UserModel.email == user_update.email,
                UserModel.id != user.id
            )
            .first()
        )

        if existing_email:
            raise HTTPException(
                status_code=400,
                detail="Користувач із такою поштою вже існує"
            )

        user.email = user_update.email

    try:
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise

    if not publish_family_member_updated(user):
        logger.error(
            "Не вдалося опублікувати оновлення учасника %s",
            user.id,
        )

    return user


def delete_user(db: Session, user: UserModel):
    family_id = user.family_id
    deleted_user_id = user.id
    deleted_family_id = None
    promoted_user_id = None

    try:
        # Видаляємо OAuth-прив'язки користувача.
        db.query(OAuthAccountModel).filter(
            OAuthAccountModel.user_id == user.id
        ).delete(synchronize_session=False)

        db.delete(user)
        db.flush()

        if family_id is not None:
            remaining_users = (
                db.query(UserModel)
                .filter(UserModel.family_id == family_id)
                .order_by(UserModel.id.asc())
                .all()
            )

            if not remaining_users:
                family = (
                    db.query(FamilyModel)
                    .filter(FamilyModel.id == family_id)
                    .first()
                )

                if family:
                    db.delete(family)
                    deleted_family_id = family_id

            else:
                # Якщо видалений користувач був останнім головою,
                # призначаємо голову першому учаснику.
                # Наявних голів не понижуємо.
                remaining_heads = [
                    member for member in remaining_users
                    if member.role == "head"
                ]

                if not remaining_heads:
                    remaining_users[0].role = "head"
                    promoted_user_id = remaining_users[0].id

        db.commit()

    except Exception:
        db.rollback()
        logger.exception("Помилка видалення користувача")
        raise

    # Події публікуємо лише після успішного commit.
    if deleted_family_id is not None:
        if not publish_family_deleted(deleted_family_id):
            logger.error(
                "Не вдалося опублікувати видалення родини %s",
                deleted_family_id,
            )
    elif family_id is not None:
        if not publish_family_member_deleted(
            deleted_user_id,
            family_id,
        ):
            logger.error(
                "Не вдалося опублікувати видалення учасника %s",
                deleted_user_id,
            )

    if promoted_user_id is not None:
        promoted_user = (
            db.query(UserModel)
            .filter(UserModel.id == promoted_user_id)
            .first()
        )

        if promoted_user and not publish_family_member_updated(promoted_user):
            logger.error(
                "Не вдалося опублікувати зміну ролі учасника %s",
                promoted_user_id,
            )
            
    return {
        "message": "Акаунт успішно видалено",
        "family_deleted": deleted_family_id is not None
    }
