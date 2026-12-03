
import os

from datetime import date, datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database import get_db
from app.auth import get_current_user
from app import models


router = APIRouter(tags=["Reminders"])


def get_local_planned_date(planned_date):
    """
    Перетворює дату покупки на локальну дату
    відповідно до часового поясу FamilyPlan.
    """

    timezone_name = os.getenv(
        "REMINDER_TIMEZONE",
        "Europe/Kyiv"
    )

    timezone = ZoneInfo(timezone_name)

    if isinstance(planned_date, datetime):
        if planned_date.tzinfo is not None:
            return planned_date.astimezone(timezone).date()

        return planned_date.date()

    return planned_date


@router.get("/reminders")
def get_shopping_reminders(
    db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user)
):
    """
    Формує нагадування про прострочені покупки,
    покупки на сьогодні та на завтра.
    """

    family_id = current_user["family_id"]

    timezone_name = os.getenv(
        "REMINDER_TIMEZONE",
        "Europe/Kyiv"
    )

    today_date = datetime.now(
        ZoneInfo(timezone_name)
    ).date()

    tomorrow_date = date.fromordinal(
        today_date.toordinal() + 1
    )

    active_items = (
        db.query(models.ShoppingItemModel)
        .filter(
            models.ShoppingItemModel.family_id == family_id,
            models.ShoppingItemModel.is_purchased.is_(False),
            models.ShoppingItemModel.planned_date.isnot(None),
        )
        .all()
    )

    reminders = []

    for item in active_items:

        item_date = get_local_planned_date(
            item.planned_date
        )

        if item_date < today_date:
            reminders.append({
                "item_id": item.id,
                "level": "danger",
                "text": (
                    f"Прострочено! Товар «{item.name}» "
                    f"мав бути куплений "
                    f"{item_date.strftime('%d.%m.%Y')}."
                )
            })

        elif item_date == today_date:
            reminders.append({
                "item_id": item.id,
                "level": "warning",
                "text": (
                    f"Товар «{item.name}» "
                    "заплановано купити сьогодні."
                )
            })

        elif item_date == tomorrow_date:
            reminders.append({
                "item_id": item.id,
                "level": "info",
                "text": (
                    f"Товар «{item.name}» "
                    "заплановано купити завтра."
                )
            })

    # Спочатку прострочені, потім сьогоднішні,
    # після них — заплановані на завтра.
    priority = {
        "danger": 0,
        "warning": 1,
        "info": 2
    }

    reminders.sort(
        key=lambda reminder: (
            priority[reminder["level"]],
            reminder["text"]
        )
    )

    return reminders
