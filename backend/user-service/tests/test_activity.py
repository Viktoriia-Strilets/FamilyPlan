from datetime import datetime, timedelta

from app import models
from app.services.activity_service import (
    update_family_activity,
    ACTIVITY_UPDATE_INTERVAL,
)


def create_family_with_user(db_session, last_activity):
    family = models.FamilyModel(
        name="ActivityTestFamily",
        invite_code="ACTIVITY1",
        created_at=last_activity,
        last_activity_at=last_activity,
    )

    db_session.add(family)
    db_session.commit()
    db_session.refresh(family)

    user = models.UserModel(
        username="ActivityUser",
        email="activity@test.com",
        password_hash="test_hash",
        role="member",
        family_id=family.id,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    return family, user


def test_old_family_activity_is_updated(db_session):
    """Застаріла активність родини повинна оновлюватися."""

    old_activity = datetime.utcnow() - timedelta(minutes=10)

    family, user = create_family_with_user(
        db_session,
        old_activity,
    )

    update_family_activity(db_session, user)

    db_session.refresh(family)

    assert family.last_activity_at > old_activity
    assert family.last_activity_at >= datetime.utcnow() - timedelta(seconds=5)


def test_recent_family_activity_is_not_updated(db_session):
    """Активність не повинна оновлюватися частіше ніж раз на 5 хвилин."""

    recent_activity = datetime.utcnow() - timedelta(minutes=2)

    family, user = create_family_with_user(
        db_session,
        recent_activity,
    )

    update_family_activity(db_session, user)

    db_session.refresh(family)

    assert family.last_activity_at == recent_activity


def test_user_without_family_does_not_update_family_activity(db_session):
    """Адміністратор без родини не повинен змінювати активність родин."""

    user = models.UserModel(
        username="SystemAdmin",
        email="admin-activity@test.com",
        password_hash="test_hash",
        role="admin",
        family_id=None,
    )

    db_session.add(user)
    db_session.commit()
    db_session.refresh(user)

    # Не повинно виникнути помилки або змін у родинах.
    update_family_activity(db_session, user)

    assert user.family_id is None
    assert db_session.query(models.FamilyModel).count() == 0


def test_activity_update_interval_is_five_minutes():
    """Інтервал оновлення активності становить п'ять хвилин."""

    assert ACTIVITY_UPDATE_INTERVAL == timedelta(minutes=5)