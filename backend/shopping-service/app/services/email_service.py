
import logging
import os
import smtplib
import ssl

from datetime import date
from email.message import EmailMessage


logger = logging.getLogger(__name__)


def format_items(items):
    """Формує текстовий список товарів."""

    lines = []

    for item in items:
        name = item["name"]
        quantity = item.get("quantity", 1)
        category = item.get("category", "Загальні")
        planned_date = item.get("planned_date")

        line = f"• {name} — кількість: {quantity}"

        if category:
            line += f", категорія: {category}"

        if planned_date:
            line += f", дата: {planned_date.strftime('%d.%m.%Y')}"

        lines.append(line)

    return "\n".join(lines)


def send_reminder_email(
    recipient_email: str,
    overdue_items: list,
    today_items: list,
    tomorrow_items: list,
    today: date,
) -> bool:
    """Відправляє один щоденний дайджест учаснику родини."""

    all_items = overdue_items + today_items + tomorrow_items

    if not all_items:
        return False

    smtp_host = os.getenv("SMTP_HOST", "smtp.gmail.com")
    smtp_port = int(os.getenv("SMTP_PORT", "587"))

    smtp_username = os.getenv("SMTP_USERNAME")
    smtp_password = os.getenv("SMTP_PASSWORD")

    from_email = os.getenv(
        "SMTP_FROM_EMAIL",
        smtp_username or "",
    )

    if not smtp_username or not smtp_password:
        raise ValueError(
            "SMTP_USERNAME and SMTP_PASSWORD must be configured"
        )

    message = EmailMessage()

    message["Subject"] = (
        "FamilyPlan: нагадування про покупки — "
        f"{today.strftime('%d.%m.%Y')}"
    )

    message["From"] = from_email
    message["To"] = recipient_email

    sections = [
        (
            "ПРОСТРОЧЕНІ ПОКУПКИ",
            overdue_items,
        ),
        (
            "ПОКУПКИ НА СЬОГОДНІ",
            today_items,
        ),
        (
            "ПОКУПКИ НА ЗАВТРА",
            tomorrow_items,
        ),
    ]

    body = [
        "Вітаємо!",
        "",
        "FamilyPlan нагадує про заплановані покупки вашої родини.",
        "",
    ]

    for title, items in sections:
        if not items:
            continue

        body.append(title)
        body.append("-" * len(title))
        body.append(format_items(items))
        body.append("")

    body.extend([
        "Бажаємо вдалих покупок!",
        "",
        "FamilyPlan",
    ])

    message.set_content("\n".join(body))

    context = ssl.create_default_context()

    try:
        with smtplib.SMTP(
            smtp_host,
            smtp_port,
            timeout=20,
        ) as server:

            server.ehlo()
            server.starttls(context=context)
            server.ehlo()

            # Gmail SMTP: AUTH LOGIN.
            server.auth(
                "LOGIN",
                lambda challenge=None: (
                    smtp_username
                    if challenge is None
                    else smtp_password
                ),
            )

            server.send_message(message)

        logger.info(
            "Digest email successfully sent to %s",
            recipient_email,
        )

        return True

    except Exception:
        logger.exception(
            "Failed to send digest email to %s",
            recipient_email,
        )
        raise
