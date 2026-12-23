"""RabbitMQ publisher for Shopping domain events."""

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
    url = os.getenv("RABBITMQ_URL")
    if not url:
        logger.error("RABBITMQ_URL is not configured; event %s was not sent", routing_key)
        return False
    event = {
        "event_id": str(uuid.uuid4()),
        "event_type": routing_key,
        "occurred_at": datetime.utcnow().isoformat() + "Z",
        "data": payload,
    }
    connection = None
    try:
        params = pika.URLParameters(url)
        params.socket_timeout = 3
        params.blocked_connection_timeout = 3
        connection = pika.BlockingConnection(params)
        channel = connection.channel()
        channel.confirm_delivery()
        channel.exchange_declare(exchange=EXCHANGE_NAME, exchange_type="topic", durable=True)
        channel.basic_publish(
            exchange=EXCHANGE_NAME, routing_key=routing_key,
            body=json.dumps(event, default=_json_default).encode("utf-8"),
            properties=pika.BasicProperties(content_type="application/json", delivery_mode=2, message_id=event["event_id"]),
            mandatory=True,
        )
        return True
    except Exception:
        logger.exception("Could not publish Shopping event %s", routing_key)
        return False
    finally:
        if connection is not None and connection.is_open:
            connection.close()


def publish_purchase_completed(item, current_user, amount, purchase_date) -> bool:
    return publish_event("shopping.purchase.completed", {
        "purchase_id": item.id,
        "source_expense_id": item.source_expense_id,
        "family_id": item.family_id,
        "user_id": int(current_user.get("user_id")),
        "username": current_user.get("username") or item.created_by,
        "email": current_user.get("email") or item.created_by_email,
        "title": item.name,
        "amount": float(amount),
        "quantity": float(item.quantity or 1),
        "category": item.category or "Загальні",
        "date": purchase_date.isoformat(),
    })

def publish_purchase_updated(item, current_user, amount, purchase_date) -> bool:
    return publish_event("shopping.purchase.updated", {
        "purchase_id": item.id,
        "source_expense_id": item.source_expense_id,
        "family_id": item.family_id,
        "user_id": int(current_user.get("user_id")),
        "username": current_user.get("username") or item.created_by,
        "email": current_user.get("email") or item.created_by_email,
        "title": item.name,
        "amount": float(amount),
        "quantity": float(item.quantity or 1),
        "category": item.category or "Загальні",
        "date": purchase_date.isoformat(),
    })

def publish_item_added_from_budget(item) -> bool:
    """Confirm that a budget purchase was added to the shared shopping list."""
    if not item.source_expense_id:
        logger.error(
            "Cannot confirm Shopping item %s: source_expense_id is missing",
            item.id,
        )
        return False

    return publish_event("shopping.item.added_from_budget", {
        "shopping_item_id": item.id,
        "expense_id": item.source_expense_id,
        "family_id": item.family_id,
    })

def publish_purchase_deleted(item, current_user) -> bool:
    """Notify Budget that a completed purchase was deleted."""
    if not item.is_purchased:
        logger.error(
            "Cannot publish purchase deletion for unpurchased item %s",
            item.id,
        )
        return False

    return publish_event("shopping.purchase.deleted", {
        "purchase_id": item.id,
        "source_expense_id": item.source_expense_id,
        "family_id": item.family_id,
        "user_id": int(current_user.get("user_id")),
    })

def _shopping_plan_payload(item, current_user):
    """Build a payload for a Shopping-originated planned purchase."""
    return {
        "shopping_item_id": item.id,
        "family_id": item.family_id,
        "user_id": int(current_user.get("user_id")),
        "username": current_user.get("username") or item.created_by,
        "email": current_user.get("email") or item.created_by_email,
        "title": item.name,
        # Нуль означає, що орієнтовну ціну ще не вказано.
        "amount": float(item.estimated_price or 0),
        "quantity": float(item.quantity or 1),
        "category": item.category or "Загальні",
        "entry_type": "purchase",
        "is_planned": 1,
        "date": item.planned_date.isoformat() if item.planned_date else None,
    }


def publish_plan_created(item, current_user) -> bool:
    """Notify Budget about a new Shopping-originated planned purchase."""
    if item.source_expense_id is not None or item.is_purchased:
        return False

    return publish_event(
        "shopping.plan.created",
        _shopping_plan_payload(item, current_user),
    )


def publish_plan_updated(item, current_user) -> bool:
    """Notify Budget about an updated Shopping-originated planned purchase."""
    if item.source_expense_id is not None or item.is_purchased:
        return False

    return publish_event(
        "shopping.plan.updated",
        _shopping_plan_payload(item, current_user),
    )


def publish_plan_deleted(item, current_user) -> bool:
    """Notify Budget that a Shopping-originated planned purchase was deleted."""
    if item.source_expense_id is not None or item.is_purchased:
        return False

    return publish_event(
        "shopping.plan.deleted",
        {
            "shopping_item_id": item.id,
            "family_id": item.family_id,
            "user_id": int(current_user.get("user_id")),
        },
    )