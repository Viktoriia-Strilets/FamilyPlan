import logging
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import (
    FamilyModel,
    UserModel,
    OAuthAccountModel
)
from app.messaging.publisher import publish_family_deleted

logger = logging.getLogger(__name__)


def create_family(db: Session, name: str):
    name = name.strip()

    if not name:
        raise HTTPException(
            status_code=400,
            detail="Назва родини не може бути порожньою"
        )

    existing = (
        db.query(FamilyModel)
        .filter(FamilyModel.name == name)
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail="Родина з такою назвою вже існує"
        )

    family = FamilyModel(
        name=name,
        invite_code=str(uuid.uuid4())[:8].upper()
    )

    db.add(family)
    db.commit()
    db.refresh(family)

    return family


def get_family_by_id(db: Session, family_id: int):
    family = (
        db.query(FamilyModel)
        .filter(FamilyModel.id == family_id)
        .first()
    )

    if not family:
        raise HTTPException(
            status_code=404,
            detail="Родину не знайдено"
        )

    return family


def update_family(db: Session, family_id: int, name: str):
    family = get_family_by_id(db, family_id)

    name = name.strip()

    if not name:
        raise HTTPException(
            status_code=400,
            detail="Назва родини не може бути порожньою"
        )

    existing = (
        db.query(FamilyModel)
        .filter(
            FamilyModel.name == name,
            FamilyModel.id != family_id
        )
        .first()
    )

    if existing:
        raise HTTPException(
            status_code=400,
            detail="Родина з такою назвою вже існує"
        )

    family.name = name

    db.commit()
    db.refresh(family)

    return family


def delete_family(db: Session, family_id: int):
    family = get_family_by_id(db, family_id)

    try:
        # Спочатку видаляємо всі OAuth-прив'язки учасників.
        user_ids = (
            db.query(UserModel.id)
            .filter(UserModel.family_id == family_id)
            .subquery()
        )

        db.query(OAuthAccountModel).filter(
            OAuthAccountModel.user_id.in_(user_ids)
        ).delete(synchronize_session=False)

        # Видаляємо родину та її користувачів.
        db.delete(family)

        db.commit()

    except Exception:
        db.rollback()
        logger.exception(
            "Не вдалося видалити родину %s",
            family_id
        )
        raise

    # Публікуємо подію після успішного видалення.
    published = publish_family_deleted(family_id)

    if not published:
        logger.critical(
            "Подію family.deleted для родини %s не доставлено",
            family_id
        )

    return {
        "message": "Родину успішно видалено"
    }


def get_family_members(db: Session, family_id: int):
    return (
        db.query(UserModel)
        .filter(UserModel.family_id == family_id)
        .all()
    )