from datetime import datetime, timedelta, timezone

from app.models import FamilyModel, UserModel


ACTIVITY_UPDATE_INTERVAL = timedelta(minutes=5)


def _to_utc_aware(value: datetime | None) -> datetime | None:
    """Перетворює дату на timezone-aware UTC."""
    if value is None:
        return None

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def update_family_activity(db, user: UserModel):
    """Оновлює час останньої активності родини користувача."""

    if user.family_id is None:
        return

    family = (
        db.query(FamilyModel)
        .filter(FamilyModel.id == user.family_id)
        .first()
    )

    if family is None:
        return

    now = datetime.now(timezone.utc)

    last_activity = _to_utc_aware(
        family.last_activity_at or family.created_at
    )

    if last_activity is None or now - last_activity >= ACTIVITY_UPDATE_INTERVAL:
        family.last_activity_at = now

        try:
            db.commit()
        except Exception:
            db.rollback()
            raise