"""RabbitMQ publisher for domain events emitted by Budget Service."""

import json
import logging
import os
import uuid
from datetime import date, datetime
from decimal import Decimal

import pika

logger = logging.getLogger(__name__)

EXCHANGE_NAME = "familyplan.events"


def _json_default(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    raise TypeError(f"Unsupported JSON value: {type(value).__name__}")


def publish_event(routing_key: str, payload: dict) -> bool:
    """Publish a persistent event. Broker outages never break the HTTP operation."""
    rabbitmq_url = os.getenv("RABBITMQ_URL")
    if not rabbitmq_url:
        logger.warning("RABBITMQ_URL is not configured; event %s was not published", routing_key)
        return False

    body = {
        "event_id": str(uuid.uuid4()),
        "event_type": routing_key,
        "occurred_at": datetime.utcnow().isoformat() + "Z",
        "data": payload,
    }

    connection = None
    try:
        params = pika.URLParameters(rabbitmq_url)
        params.socket_timeout = 3
        params.blocked_connection_timeout = 3
        connection = pika.BlockingConnection(params)
        channel = connection.channel()
        channel.confirm_delivery()
        channel.exchange_declare(exchange=EXCHANGE_NAME, exchange_type="topic", durable=True)
        channel.basic_publish(
            exchange=EXCHANGE_NAME,
            routing_key=routing_key,
            body=json.dumps(body, default=_json_default).encode("utf-8"),
            properties=pika.BasicProperties(
                content_type="application/json",
                delivery_mode=2,
                message_id=body["event_id"],
            ),
            mandatory=True,
        )
        return True
    except Exception:
        logger.exception("Could not publish RabbitMQ event %s", routing_key)
        return False
    finally:
        if connection is not None and connection.is_open:
            connection.close()


def publish_expense_created(expense, family_id: int) -> bool:
    """Emit only real (not planned) expenses for analytics aggregation."""
    if int(expense.is_planned or 0) != 0:
        return False

    return publish_event(
        "budget.expense.created",
        {
            "expense_id": expense.id,
            "family_id": family_id,
            "title": expense.title,
            "category": expense.category or "Загальні",
            "amount": float(expense.amount),
            "date": expense.date.isoformat() if expense.date else None,
        },
    )

def publish_expense_updated(expense, family_id: int) -> bool:
    """Повідомляє Analytics про зміну фактичної витрати."""
    if int(expense.is_planned or 0) != 0:
        return False

    return publish_event(
        "budget.expense.updated",
        {
            "expense_id": expense.id,
            "family_id": family_id,
            "title": expense.title,
            "category": expense.category or "Загальні",
            "amount": float(expense.amount),
            "date": expense.date.isoformat() if expense.date else None,
        },
    )

def publish_budget_plan(event_type: str, expense, family_id: int) -> bool:
    """Publish a planned expense or purchase event."""

    return publish_event(
        event_type,
        {
            "expense_id": expense.id,
            "family_id": family_id,
            "user_id": expense.user_id,
            "username": expense.username,
            "email": expense.user_email,
            "title": expense.title,
            "amount": float(expense.amount),
            "category": expense.category or "Загальні",
            "entry_type": expense.entry_type or "expense",
            "quantity": float(expense.quantity or 1),
            "is_planned": int(expense.is_planned or 0),
            "shopping_item_id": expense.shopping_item_id,
            "date": expense.date.isoformat() if expense.date else None,
        },
    )


def publish_purchase_add_to_shopping(expense, family_id: int) -> bool:
    """Request Shopping Service to add a planned purchase."""

    return publish_event(
        "budget.purchase.add_to_shopping",
        {
            "expense_id": expense.id,
            "family_id": family_id,
            "user_id": expense.user_id,
            "username": expense.username,
            "email": expense.user_email,
            "title": expense.title,
            "quantity": float(expense.quantity or 1),
            "amount": float(expense.amount),
            "category": expense.category or "Загальні",
            "date": (
                expense.date.isoformat()
                if expense.date else None
            ),
            "entry_type": "purchase",
            "is_planned": 1,
        },
    )

def publish_expense_deleted(expense_id: int, family_id: int) -> bool:
    return publish_event(
        "budget.expense.deleted",
        {
            "expense_id": int(expense_id),
            "family_id": int(family_id),
        },
    )