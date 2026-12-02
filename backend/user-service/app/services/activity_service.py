from datetime import datetime, timedelta

from app.models import FamilyModel, UserModel


ACTIVITY_UPDATE_INTERVAL = timedelta(minutes=5)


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

    now = datetime.utcnow()
    last_activity = family.last_activity_at or family.created_at

    if (
        last_activity is None
        or now - last_activity >= ACTIVITY_UPDATE_INTERVAL
    ):
        family.last_activity_at = now

        try:
            db.commit()
        except Exception:
            db.rollback()
            raise