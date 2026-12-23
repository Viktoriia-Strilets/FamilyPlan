
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models import FamilyModel, UserModel
from app.services.family_service import delete_family


INACTIVITY_PERIOD = timedelta(days=180)


def _to_utc_aware(value: datetime | None) -> datetime | None:
    """Нормалізує дату до timezone-aware UTC."""
    if value is None:
        return None

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def _get_last_activity(family: FamilyModel) -> datetime:
    """Повертає нормалізований час останньої активності родини."""
    last_activity = family.last_activity_at or family.created_at
    normalized = _to_utc_aware(last_activity)

    if normalized is None:
        # Якщо дати відсутні, використовуємо час створення запису
        # як fallback, щоб не допустити помилку порівняння.
        return datetime.min.replace(tzinfo=timezone.utc)

    return normalized


def get_all_families_for_admin(db: Session):
    """Повертає список родин та інформацію про їхню активність."""
    families = db.query(FamilyModel).all()

    now = datetime.now(timezone.utc)
    six_months_ago = now - INACTIVITY_PERIOD

    result = []

    for family in families:
        last_activity = _get_last_activity(family)
        is_inactive = last_activity < six_months_ago

        heads = (
            db.query(UserModel)
            .filter(
                UserModel.family_id == family.id,
                UserModel.role == "head",
            )
            .all()
        )

        # У родині може бути декілька голів.
        head_emails = [head.email for head in heads]

        result.append({
            "id": family.id,
            "name": family.name,
            "members_count": len(family.users),
            "head_emails": head_emails,
            "head_email": (
                head_emails[0]
                if head_emails
                else "Немає голови родини"
            ),
            "last_activity_at": last_activity,
            "is_inactive": is_inactive,
            "can_be_deleted": is_inactive,
        })

    return result


def delete_family_by_admin(db: Session, family_id: int):
    """Дозволяє адміністратору видаляти лише неактивні родини."""
    family = (
        db.query(FamilyModel)
        .filter(FamilyModel.id == family_id)
        .first()
    )

    if family is None:
        return None

    last_activity = _get_last_activity(family)

    six_months_ago = (
        datetime.now(timezone.utc) - INACTIVITY_PERIOD
    )

    if last_activity >= six_months_ago:
        raise HTTPException(
            status_code=403,
            detail="Не можна видалити активну родину",
        )

    family_name = family.name

    delete_family(db, family_id)

    return {
        "message": (
            f"Неактивну родину '{family_name}' "
            "успішно видалено адміністратором"
        )
    }
