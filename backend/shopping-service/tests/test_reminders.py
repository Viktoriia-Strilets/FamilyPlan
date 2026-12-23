
from datetime import date, datetime, timedelta

from app import models
from app.services.reminder_service import process_due_reminders


def create_item(
    db,
    name,
    planned_date,
    family_id=1,
    email="user@test.com",
    is_purchased=False,
    last_reminder_date=None,
):
    item = models.ShoppingItemModel(
        family_id=family_id,
        created_by="Test User",
        created_by_email=email,
        name=name,
        quantity=1,
        planned_date=datetime.combine(planned_date, datetime.min.time()),
        is_purchased=is_purchased,
        last_email_reminder_date=last_reminder_date,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def create_member(
    db,
    user_id=1,
    family_id=1,
    email="user@test.com",
    username="Test User",
    role="member",
    has_google_oauth=True,
):
    member = models.FamilyMemberCacheModel(
        user_id=user_id,
        family_id=family_id,
        email=email,
        username=username,
        role=role,
        has_google_oauth=has_google_oauth,
    )
    db.add(member)
    db.commit()
    db.refresh(member)
    return member


def test_today_and_overdue_items_send_one_digest(db):
    today = date(2026, 11, 12)
    create_member(db)

    create_item(db, "Молоко", today)
    create_item(db, "Хліб", today - timedelta(days=2))
    create_item(db, "Сік", today + timedelta(days=3))

    sent_emails = []

    def fake_sender(**kwargs):
        sent_emails.append(kwargs)
        return True

    result = process_due_reminders(db, today=today, sender=fake_sender)

    assert result == 1
    assert len(sent_emails) == 1

    digest = sent_emails[0]
    assert digest["recipient_email"] == "user@test.com"
    assert digest["today"] == today
    assert len(digest["today_items"]) == 1
    assert digest["today_items"][0]["name"] == "Молоко"
    assert len(digest["overdue_items"]) == 1
    assert digest["overdue_items"][0]["name"] == "Хліб"
    assert digest["tomorrow_items"] == []


def test_multiple_family_members_receive_separate_digests(db):
    today = date(2026, 11, 12)

    create_member(db, user_id=1, email="first@test.com")
    create_member(db, user_id=2, email="second@test.com")
    create_item(db, "Молоко", today)

    sent_emails = []

    result = process_due_reminders(
        db,
        today=today,
        sender=lambda **kwargs: sent_emails.append(kwargs) or True,
    )

    assert result == 2
    assert len(sent_emails) == 2
    assert {
        email["recipient_email"] for email in sent_emails
    } == {"first@test.com", "second@test.com"}

    for email in sent_emails:
        assert len(email["today_items"]) == 1
        assert email["today_items"][0]["name"] == "Молоко"


def test_reminder_is_not_sent_twice_on_same_day(db):
    today = date(2026, 11, 12)
    create_member(db)
    create_item(db, "Молоко", today)

    sent_emails = []
    sender = lambda **kwargs: sent_emails.append(kwargs) or True

    first_result = process_due_reminders(db, today=today, sender=sender)
    second_result = process_due_reminders(db, today=today, sender=sender)

    assert first_result == 1
    assert second_result == 0
    assert len(sent_emails) == 1


def test_reminder_is_sent_again_next_day_for_overdue_item(db):
    today = date(2026, 11, 12)
    create_member(db)

    create_item(
        db,
        "Хліб",
        today - timedelta(days=1),
        last_reminder_date=today - timedelta(days=1),
    )

    sent_emails = []

    result = process_due_reminders(
        db,
        today=today,
        sender=lambda **kwargs: sent_emails.append(kwargs) or True,
    )

    assert result == 1
    assert len(sent_emails) == 1
    assert len(sent_emails[0]["overdue_items"]) == 1
    assert sent_emails[0]["overdue_items"][0]["name"] == "Хліб"


def test_tomorrow_items_are_included_in_digest(db):
    today = date(2026, 11, 12)
    create_member(db)
    create_item(db, "Сік", today + timedelta(days=1))

    sent_emails = []

    result = process_due_reminders(
        db,
        today=today,
        sender=lambda **kwargs: sent_emails.append(kwargs) or True,
    )

    assert result == 1
    assert len(sent_emails) == 1
    assert len(sent_emails[0]["tomorrow_items"]) == 1
    assert sent_emails[0]["tomorrow_items"][0]["name"] == "Сік"


def test_purchased_item_does_not_send_reminder(db):
    today = date(2026, 11, 12)
    create_member(db)
    create_item(db, "Молоко", today, is_purchased=True)

    sent_emails = []

    result = process_due_reminders(
        db,
        today=today,
        sender=lambda **kwargs: sent_emails.append(kwargs),
    )

    assert result == 0
    assert sent_emails == []


def test_family_without_registered_members_does_not_send_email(db):
    today = date(2026, 11, 12)
    create_item(db, "Хліб", today)

    sent_emails = []

    result = process_due_reminders(
        db,
        today=today,
        sender=lambda **kwargs: sent_emails.append(kwargs),
    )

    assert result == 0
    assert sent_emails == []

def test_member_without_google_oauth_does_not_receive_reminder(db):
    today = date(2026, 11, 12)

    create_member(
        db,
        user_id=1,
        email="unverified@test.com",
        has_google_oauth=False,
    )
    create_item(db, "Молоко", today)

    sent_emails = []

    result = process_due_reminders(
        db,
        today=today,
        sender=lambda **kwargs: sent_emails.append(kwargs),
    )

    assert result == 0
    assert sent_emails == []

def test_empty_digest_does_not_send_email(db):
    today = date(2026, 11, 12)
    create_member(db)
    create_item(db, "Сік", today + timedelta(days=3))

    sent_emails = []

    result = process_due_reminders(
        db,
        today=today,
        sender=lambda **kwargs: sent_emails.append(kwargs),
    )

    assert result == 0
    assert sent_emails == []


def test_failed_email_does_not_create_sent_log(db):
    today = date(2026, 11, 12)
    create_member(db)
    create_item(db, "Молоко", today)

    def failing_sender(**kwargs):
        raise RuntimeError("SMTP connection failed")

    result = process_due_reminders(
        db,
        today=today,
        sender=failing_sender,
    )

    log = (
        db.query(models.ReminderEmailLogModel)
        .filter(
            models.ReminderEmailLogModel.recipient_email == "user@test.com",
            models.ReminderEmailLogModel.reminder_date == today,
        )
        .first()
    )

    assert result == 0
    assert log is None
