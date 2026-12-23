
"""Consume Budget events and maintain Shopping projections."""

import json
import logging
import os
import threading
import time
from datetime import datetime
from app.messaging import publisher

import pika
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app import models

logger = logging.getLogger(__name__)

EXCHANGE_NAME = "familyplan.events"
QUEUE_NAME = "shopping.budget-plans"

ROUTING_KEYS = [
    "budget.plan.updated",
    "budget.plan.deleted",
    "budget.purchase.add_to_shopping",
    "family.member.created",
    "family.member.updated",
    "family.member.deleted",
    "family.deleted",
]


def _date(value):
    if not value:
        return None

    if isinstance(value, datetime):
        return value

    return datetime.fromisoformat(
        str(value).replace("Z", "+00:00")
    )

def sync_family_member(db, data: dict):
    """Create or update a family member in the local cache."""

    user_id = int(data["user_id"])
    family_id = data.get("family_id")
    email = (data.get("email") or "").strip()
    has_google_oauth = bool(
        data.get("has_google_oauth", False)
    )
    
    member = db.query(
        models.FamilyMemberCacheModel
    ).filter_by(user_id=user_id).first()

    # Учасники без email не можуть отримувати листи.
    # Якщо email видалили, прибираємо старий запис із кешу.
    if not email or family_id is None:
        if member is not None:
            db.delete(member)
            db.flush()
        return

    if member is None:
        member = models.FamilyMemberCacheModel(
            user_id=user_id,
            family_id=int(family_id),
            email=email,
            username=data.get("username"),
            role=data.get("role"),
            has_google_oauth=has_google_oauth,
        )
        db.add(member)
    else:
        member.family_id = int(family_id)
        member.email = email
        member.username = data.get("username")
        member.role = data.get("role")
        member.has_google_oauth = has_google_oauth

    db.flush()


def delete_family_member(db, data: dict):
    """Remove a family member from the local cache."""

    db.query(
        models.FamilyMemberCacheModel
    ).filter_by(
        user_id=int(data["user_id"]),
    ).delete(synchronize_session=False)

    db.flush()

def sync_planned_expense(db, data: dict):
    """Update an existing Shopping projection of a Budget purchase."""

    expense_id = int(data["expense_id"])
    family_id = int(data["family_id"])

    item = db.query(models.ShoppingItemModel).filter_by(
        family_id=family_id,
        source_expense_id=expense_id,
    ).first()

    if item is None:
        return None

    if item.is_purchased:
        return item

    if (
        data.get("entry_type") != "purchase"
        or int(data.get("is_planned", 1) or 0) != 1
    ):
        db.delete(item)
        db.flush()
        return None

    item.name = str(data["title"]).strip()
    item.category = data.get("category") or "Загальні"
    item.estimated_price = data.get("amount")
    item.planned_date = _date(data.get("date"))
    item.created_by = data.get("username") or item.created_by
    item.created_by_email = (
        data.get("email") or item.created_by_email
    )

    quantity = float(data.get("quantity") or 1)
    if quantity <= 0 or not quantity.is_integer():
        raise ValueError("Shopping quantity must be a positive integer")

    item.quantity = int(quantity)

    db.flush()
    return item

def add_purchase_to_shopping(db, data: dict):
    """Create a Shopping item requested explicitly by Budget."""

    # Shopping accepts only planned purchases, not ordinary expenses.
    if (
        data.get("entry_type") != "purchase"
        or int(data.get("is_planned", 1) or 0) != 1
    ):
        logger.info(
            "Skipping non-purchase or non-planned expense %s",
            data.get("expense_id"),
        )
        return True

    expense_id = int(data["expense_id"])
    family_id = int(data["family_id"])

    quantity = float(data.get("quantity") or 1)

    if quantity <= 0 or not quantity.is_integer():
        raise ValueError("Shopping quantity must be a positive integer")

    title = str(data.get("title") or "").strip()
    if not title:
        raise ValueError("Purchase title cannot be empty")

    item = db.query(models.ShoppingItemModel).filter_by(
        family_id=family_id,
        source_expense_id=expense_id,
    ).first()

    if item is None:
        item = models.ShoppingItemModel(
            family_id=family_id,
            source_expense_id=expense_id,
            created_by=data.get("username") or "Учасник родини",
            created_by_email=data.get("email"),
            name=title,
            quantity=int(quantity),
            category=data.get("category") or "Загальні",
            estimated_price=data.get("amount"),
            planned_date=_date(data.get("date")),
            is_purchased=False,
        )

        db.add(item)
        db.flush()

    elif item.is_purchased:
        raise ValueError(
            "This purchase has already been completed"
        )

    # Existing item is also confirmed again on duplicate delivery.
    db.commit()

    if not publisher.publish_item_added_from_budget(item):
        logger.error(
            "Could not publish confirmation for expense %s",
            expense_id,
        )
        return False

    return True

def remove_planned_expense(db, data: dict):
    """Remove an unpurchased projection; preserve purchase history."""

    item = db.query(models.ShoppingItemModel).filter_by(
        family_id=int(data["family_id"]),
        source_expense_id=int(data["expense_id"]),
    ).first()

    if item is not None and not item.is_purchased:
        db.delete(item)
        db.flush()

    return item


def delete_family_data(db, family_id: int):
    """Delete Shopping data belonging to one family."""

    db.query(models.ShoppingItemModel).filter_by(
        family_id=family_id
    ).delete(synchronize_session=False)

    db.query(models.FamilyMemberCacheModel).filter_by(
        family_id=family_id
    ).delete(synchronize_session=False)

    db.flush()

def process_budget_event(body: bytes) -> bool:
    """Process Budget and family events idempotently."""

    db = None

    try:
        event = json.loads(body.decode("utf-8"))

        event_id = str(event["event_id"])
        event_type = event["event_type"]

        if event_type not in ROUTING_KEYS:
            return True

        data = event["data"]
        db = SessionLocal()

        already_processed = db.query(
            models.ProcessedEventModel
        ).filter_by(event_id=event_id).first()

        if already_processed:
            # A previous attempt may have saved the item but failed
            # to publish its confirmation.
            if event_type == "budget.purchase.add_to_shopping":
                item = db.query(
                    models.ShoppingItemModel
                ).filter_by(
                    family_id=int(data["family_id"]),
                    source_expense_id=int(data["expense_id"]),
                ).first()

                if item is None:
                    return False

                return publisher.publish_item_added_from_budget(item)

            return True
        if event_type in (
            "family.member.created",
            "family.member.updated",
        ):
            sync_family_member(db, data)

        elif event_type == "family.member.deleted":
            delete_family_member(db, data)

        elif event_type == "budget.plan.updated":
            sync_planned_expense(db, data)

        elif event_type == "budget.plan.deleted":
            remove_planned_expense(db, data)

        elif event_type == "budget.purchase.add_to_shopping":
            if not add_purchase_to_shopping(db, data):
                return False

        elif event_type == "family.deleted":
            delete_family_data(
                db,
                int(data["family_id"]),
            )

        db.add(
            models.ProcessedEventModel(
                event_id=event_id,
                event_type=event_type,
            )
        )

        db.commit()
        return True

    except IntegrityError:
        if db is not None:
            db.rollback()

        logger.exception(
            "Integrity error while processing event"
        )
        return False

    except Exception:
        if db is not None:
            db.rollback()

        logger.exception("Could not process event")
        return False

    finally:
        if db is not None:
            db.close()

def _consume_forever(ready_event=None):
    url = os.getenv("RABBITMQ_URL")

    if not url:
        logger.warning(
            "RABBITMQ_URL is not configured; Shopping consumer disabled"
        )
        return

    while True:
        connection = None

        try:
            params = pika.URLParameters(url)
            params.heartbeat = 30
            params.blocked_connection_timeout = 10

            connection = pika.BlockingConnection(params)
            channel = connection.channel()

            channel.exchange_declare(
                exchange=EXCHANGE_NAME,
                exchange_type="topic",
                durable=True,
            )

            channel.queue_declare(
                queue=QUEUE_NAME,
                durable=True,
            )

            for key in ROUTING_KEYS:
                channel.queue_bind(
                    queue=QUEUE_NAME,
                    exchange=EXCHANGE_NAME,
                    routing_key=key,
                )

            if ready_event is not None:
                ready_event.set()

            channel.basic_qos(prefetch_count=20)

            def callback(ch, method, properties, body):
                if process_budget_event(body):
                    ch.basic_ack(
                        delivery_tag=method.delivery_tag
                    )
                else:
                    ch.basic_nack(
                        delivery_tag=method.delivery_tag,
                        requeue=True,
                    )

            channel.basic_consume(
                queue=QUEUE_NAME,
                on_message_callback=callback,
            )

            logger.info("Shopping consuming %s", QUEUE_NAME)
            channel.start_consuming()

        except Exception:
            logger.exception(
                "Shopping RabbitMQ consumer disconnected; retrying"
            )
            time.sleep(5)

        finally:
            if connection is not None and connection.is_open:
                connection.close()


def start_consumer():
    """Start consumer and wait briefly for queue binding."""

    url = os.getenv("RABBITMQ_URL")

    if not url:
        logger.warning(
            "RABBITMQ_URL is not configured; consumer is disabled"
        )
        return None

    ready_event = threading.Event()

    thread = threading.Thread(
        target=_consume_forever,
        args=(ready_event,),
        name="shopping-service-rabbitmq-consumer",
        daemon=True,
    )

    thread.start()

    if not ready_event.wait(timeout=15):
        logger.warning(
            "RabbitMQ queue was not confirmed ready within 15 seconds"
        )

    return thread
