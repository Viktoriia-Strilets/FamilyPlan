
from datetime import datetime, timedelta, timezone

from app import models


def test_admin_can_find_and_delete_inactive_family(
    client,
    db_session,
    create_admin,
):
    """Адміністратор бачить неактивні родини та може їх видаляти."""
    create_admin(
        email="admin@familyplan.com",
        password="SuperSecretPassword123",
    )

    # Створюємо родину, неактивну понад 180 днів.
    old_date = datetime.now(timezone.utc) - timedelta(days=200)

    inactive_family = models.FamilyModel(
        name="InactiveFamilyUnique",
        invite_code="INACT1",
        created_at=old_date,
        last_activity_at=old_date,
    )

    db_session.add(inactive_family)
    db_session.commit()
    db_session.refresh(inactive_family)

    family_id = inactive_family.id

    # Авторизуємо адміністратора.
    login_response = client.post(
        "/users/login",
        json={
            "email": "admin@familyplan.com",
            "password": "SuperSecretPassword123",
        },
    )

    assert login_response.status_code == 200

    token = login_response.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Отримуємо список родин.
    response = client.get(
        "/admin/families",
        headers=headers,
    )

    assert response.status_code == 200

    families = response.json()

    target_family = next(
        (
            family
            for family in families
            if family["name"] == "InactiveFamilyUnique"
        ),
        None,
    )

    assert target_family is not None
    assert target_family["is_inactive"] is True
    assert target_family["can_be_deleted"] is True
    assert "head_email" in target_family

    # Видаляємо неактивну родину.
    delete_response = client.delete(
        f"/admin/families/{family_id}",
        headers=headers,
    )

    assert delete_response.status_code == 200

    deleted_family = (
        db_session.query(models.FamilyModel)
        .filter(models.FamilyModel.id == family_id)
        .first()
    )

    assert deleted_family is None

def test_admin_cannot_delete_active_family(
    client,
    db_session,
    create_admin,
):
    """Адміністратор не може видалити активну родину."""

    create_admin(
        email="admin-active@test.com",
        password="SuperSecretPassword123",
    )

    active_family = models.FamilyModel(
        name="ActiveFamilyUnique",
        invite_code="ACTIVE1",
        created_at=datetime.now(timezone.utc),
        last_activity_at=datetime.now(timezone.utc),
    )

    db_session.add(active_family)
    db_session.commit()
    db_session.refresh(active_family)

    family_id = active_family.id

    login = client.post(
        "/users/login",
        json={
            "email": "admin-active@test.com",
            "password": "SuperSecretPassword123",
        },
    )

    token = login.json()["access_token"]

    response = client.delete(
        f"/admin/families/{family_id}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 403

    family = (
        db_session.query(models.FamilyModel)
        .filter(models.FamilyModel.id == family_id)
        .first()
    )

    assert family is not None
