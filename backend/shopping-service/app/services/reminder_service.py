
import logging
import os

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app import models
from app.services.email_service import send_reminder_email


logger = logging.getLogger(__name__)


def get_local_planned_date(planned_date):
    """Перетворює дату покупки на локальну дату родини."""

    timezone_name = os.getenv(
        "REMINDER_TIMEZONE",
        "Europe/Kyiv",
    )

    timezone = ZoneInfo(timezone_name)

    if planned_date.tzinfo is not None:
        return planned_date.astimezone(timezone).date()

    return planned_date.date()


def serialize_item(item, planned_date):
    """Готує інформацію про товар для email."""

    return {
        "name": item.name,
        "quantity": item.quantity or 1,
        "category": item.category or "Загальні",
        "planned_date": planned_date,
    }


def process_due_reminders(
    db: Session,
    today: date | None = None,
    sender=None,
) -> int:
    """
    Формує та відправляє щоденні дайджести учасникам родин.

    Повертає кількість успішно відправлених листів.
    """

    if today is None:
        timezone_name = os.getenv(
            "REMINDER_TIMEZONE",
            "Europe/Kyiv",
        )
        today = datetime.now(ZoneInfo(timezone_name)).date()

    if sender is None:
        sender = send_reminder_email

    tomorrow = today + timedelta(days=1)

    # Отримуємо всі активні покупки із запланованою датою.
    items = (
        db.query(models.ShoppingItemModel)
        .filter(
            models.ShoppingItemModel.is_purchased.is_(False),
            models.ShoppingItemModel.planned_date.isnot(None),
        )
        .all()
    )

    # Групуємо покупки за родинами.
    family_digests = {}

    for item in items:
        planned_date = get_local_planned_date(item.planned_date)

        if planned_date > tomorrow:
            continue

        family_id = item.family_id

        if family_id not in family_digests:
            family_digests[family_id] = {
                "overdue_items": [],
                "today_items": [],
                "tomorrow_items": [],
            }

        serialized = serialize_item(item, planned_date)

        if planned_date < today:
            family_digests[family_id]["overdue_items"].append(
                serialized
            )

        elif planned_date == today:
            family_digests[family_id]["today_items"].append(
                serialized
            )

        elif planned_date == tomorrow:
            family_digests[family_id]["tomorrow_items"].append(
                serialized
            )

    sent_count = 0

    # Відправляємо дайджести кожному зареєстрованому учаснику.
    for family_id, digest in family_digests.items():

        # Не відправляємо порожній дайджест.
        all_items = (
            digest["overdue_items"]
            + digest["today_items"]
            + digest["tomorrow_items"]
        )

        if not all_items:
            continue

        members = (
            db.query(models.FamilyMemberCacheModel)
            .filter(
                models.FamilyMemberCacheModel.family_id == family_id,
                models.FamilyMemberCacheModel.email.isnot(None),
                models.FamilyMemberCacheModel.email != "",
                models.FamilyMemberCacheModel.has_google_oauth.is_(True),
            )
            .all()
        )

        for member in members:
            recipient_email = member.email.strip()

            if not recipient_email:
                continue

            # Перевіряємо, чи вже відправляли лист сьогодні.
            existing_log = (
                db.query(models.ReminderEmailLogModel)
                .filter(
                    models.ReminderEmailLogModel.family_id == family_id,
                    models.ReminderEmailLogModel.recipient_email
                    == recipient_email,
                    models.ReminderEmailLogModel.reminder_date == today,
                )
                .first()
            )

            if existing_log:
                continue

            try:
                result = sender(
                    recipient_email=recipient_email,
                    overdue_items=digest["overdue_items"],
                    today_items=digest["today_items"],
                    tomorrow_items=digest["tomorrow_items"],
                    today=today,
                )

                if result is False:
                    logger.warning(
                        "Digest was not sent to %s",
                        recipient_email,
                    )
                    continue

                # Записуємо тільки після успішної відправки.
                log_entry = models.ReminderEmailLogModel(
                    family_id=family_id,
                    recipient_email=recipient_email,
                    reminder_date=today,
                )

                db.add(log_entry)
                db.commit()

                sent_count += 1

                logger.info(
                    "Daily digest sent to %s for family %s",
                    recipient_email,
                    family_id,
                )

            except Exception:
                db.rollback()

                logger.exception(
                    "Could not send daily digest to %s",
                    recipient_email,
                )

    return sent_count
