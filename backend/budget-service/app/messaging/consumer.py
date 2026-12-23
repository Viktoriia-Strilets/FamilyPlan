"""Consume completed purchases from Shopping and update the budget projection."""

import json
import logging
import os
import threading
import time
from datetime import datetime
from sqlalchemy import select

import pika
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app import models
from app.messaging.publisher import (
    publish_expense_created,
    publish_expense_updated,
    publish_expense_deleted,
)

logger = logging.getLogger(__name__)
EXCHANGE_NAME = "familyplan.events"
QUEUE_NAME = "budget.shopping-events"
ROUTING_KEY = "shopping.purchase.completed"
FAMILY_DELETED = "family.deleted"
PURCHASE_UPDATED = "shopping.purchase.updated"
ITEM_ADDED_FROM_BUDGET = "shopping.item.added_from_budget"
PURCHASE_DELETED = "shopping.purchase.deleted"
SHOPPING_PLAN_CREATED = "shopping.plan.created"
SHOPPING_PLAN_UPDATED = "shopping.plan.updated"
SHOPPING_PLAN_DELETED = "shopping.plan.deleted"

def delete_family_data(db, family_id: int):
    """
    Видаляє всі дані родини з Budget Service.
    """

    budget_ids = select(
        models.FamilyBudgetModel.id
    ).where(
        models.FamilyBudgetModel.family_id == family_id
    )

    db.query(models.ExpenseModel).filter(
        models.ExpenseModel.budget_id.in_(budget_ids)
    ).delete(synchronize_session=False)

    db.query(models.FamilyBudgetModel).filter(
        models.FamilyBudgetModel.family_id == family_id
    ).delete(synchronize_session=False)

    db.flush()

def _parse_date(value):
    if not value:
        raise ValueError("Purchase event has no date")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)


def process_purchase_event(body: bytes) -> bool:
    try:
        event = json.loads(body.decode("utf-8"))
        event_id = str(event["event_id"])
        event_type = event.get("event_type")

        if event_type not in (
            ROUTING_KEY,
            PURCHASE_UPDATED,
            PURCHASE_DELETED,
            FAMILY_DELETED,
            ITEM_ADDED_FROM_BUDGET,
            SHOPPING_PLAN_CREATED,
            SHOPPING_PLAN_UPDATED,
            SHOPPING_PLAN_DELETED,
        ):
            return True

        data = event["data"]
        family_id = int(data["family_id"])

        db = SessionLocal()
        try:
            if db.query(models.ProcessedEventModel).filter_by(
                event_id=event_id
            ).first():
                return True

            expense_to_publish = None
            if event_type == PURCHASE_DELETED:
                purchase_id = int(data["purchase_id"])

                expense = db.query(
                    models.ExpenseModel
                ).join(
                    models.FamilyBudgetModel,
                    models.ExpenseModel.budget_id
                    == models.FamilyBudgetModel.id,
                ).filter(
                    models.FamilyBudgetModel.family_id == family_id,
                    (
                        (models.ExpenseModel.source_purchase_id == purchase_id)
                        |
                        (models.ExpenseModel.shopping_item_id == purchase_id)
                    ),
                    models.ExpenseModel.is_planned == 0,
                ).first()

                if expense is not None:
                    expense_to_publish = (
                        int(expense.id),
                        family_id,
                    )

                    db.delete(expense)

            elif event_type == ITEM_ADDED_FROM_BUDGET:
                expense_id = int(data["expense_id"])
                shopping_item_id = int(data["shopping_item_id"])

                expense = db.query(
                    models.ExpenseModel
                ).join(
                    models.FamilyBudgetModel,
                    models.ExpenseModel.budget_id
                    == models.FamilyBudgetModel.id,
                ).filter(
                    models.ExpenseModel.id == expense_id,
                    models.FamilyBudgetModel.family_id == family_id,
                    models.ExpenseModel.entry_type == "purchase",
                ).first()

                if expense is None:
                    raise ValueError(
                        f"Planned purchase {expense_id} was not found "
                        f"for family {family_id}"
                    )

                if expense.shopping_item_id is not None:
                    if expense.shopping_item_id != shopping_item_id:
                        raise ValueError(
                            f"Purchase {expense_id} is already linked "
                            f"to Shopping item {expense.shopping_item_id}"
                        )
                else:
                    if int(expense.is_planned or 0) != 1:
                        raise ValueError(
                            f"Purchase {expense_id} is no longer planned"
                        )

                    expense.shopping_item_id = shopping_item_id
            elif event_type in (
                SHOPPING_PLAN_CREATED,
                SHOPPING_PLAN_UPDATED,
            ):
                shopping_item_id = int(data["shopping_item_id"])

                expense = db.query(
                    models.ExpenseModel
                ).join(
                    models.FamilyBudgetModel,
                    models.ExpenseModel.budget_id
                    == models.FamilyBudgetModel.id,
                ).filter(
                    models.ExpenseModel.shopping_item_id == shopping_item_id,
                    models.FamilyBudgetModel.family_id == family_id,
                    models.ExpenseModel.entry_type == "purchase",
                ).first()

                # Оновлення не повинно створювати відсутній план.
                # Створюємо відсутній план або оновлюємо наявний.
                # Фактичні покупки не перезаписуємо подіями плану.
                if expense is None or int(expense.is_planned or 0) == 1:
                    plan_date = (
                        _parse_date(data["date"])
                        if data.get("date")
                        else datetime.utcnow()
                    )

                    budget = db.query(
                        models.FamilyBudgetModel
                    ).filter(
                        models.FamilyBudgetModel.family_id == family_id,
                        models.FamilyBudgetModel.start_date <= plan_date,
                        models.FamilyBudgetModel.end_date >= plan_date,
                    ).first()

                    if budget is None:
                        raise ValueError(
                            "No budget period covers the planned purchase date"
                        )

                    amount = float(data.get("amount") or 0)
                    quantity = float(data.get("quantity") or 1)

                    if amount < 0:
                        raise ValueError("Planned amount cannot be negative")

                    if quantity <= 0:
                        raise ValueError("Planned quantity must be positive")

                    if expense is None:
                        expense = models.ExpenseModel(
                            budget_id=budget.id,
                            user_id=int(data["user_id"]),
                            username=data.get("username"),
                            user_email=data.get("email"),
                            title=str(data["title"]).strip(),
                            amount=amount,
                            category=data.get("category") or "Загальні",
                            entry_type="purchase",
                            quantity=quantity,
                            is_planned=1,
                            date=plan_date,
                            shopping_item_id=shopping_item_id,
                            source_purchase_id=None,
                        )
                        db.add(expense)
                    else:
                        expense.budget_id = budget.id
                        expense.user_id = int(data["user_id"])
                        expense.username = data.get("username")
                        expense.user_email = data.get("email")
                        expense.title = str(data["title"]).strip()
                        expense.amount = amount
                        expense.category = data.get("category") or "Загальні"
                        expense.entry_type = "purchase"
                        expense.quantity = quantity
                        expense.date = plan_date
                        expense.is_planned = 1
                        expense.shopping_item_id = shopping_item_id
                        expense.source_purchase_id = None

            elif event_type == SHOPPING_PLAN_DELETED:
                shopping_item_id = int(data["shopping_item_id"])

                expense = db.query(
                    models.ExpenseModel
                ).join(
                    models.FamilyBudgetModel,
                    models.ExpenseModel.budget_id
                    == models.FamilyBudgetModel.id,
                ).filter(
                    models.ExpenseModel.shopping_item_id == shopping_item_id,
                    models.FamilyBudgetModel.family_id == family_id,
                    models.ExpenseModel.entry_type == "purchase",
                    models.ExpenseModel.is_planned == 1,
                    models.ExpenseModel.source_purchase_id.is_(None),
                ).first()

                if expense is not None:
                    db.delete(expense)       

            elif event_type == FAMILY_DELETED:
                delete_family_data(db, family_id)

            else:
                purchase_id = int(data["purchase_id"])
                amount = float(data["amount"])

                if amount <= 0:
                    raise ValueError("Purchase amount must be positive")

                purchase_date = _parse_date(data.get("date"))

                budget = db.query(
                    models.FamilyBudgetModel
                ).filter(
                    models.FamilyBudgetModel.family_id == family_id,
                    models.FamilyBudgetModel.start_date <= purchase_date,
                    models.FamilyBudgetModel.end_date >= purchase_date,
                ).first()

                if budget is None:
                    raise ValueError(
                        "No budget period covers the purchase date"
                    )

                # Шукаємо фактичну витрату, яка вже була створена
                # для цієї покупки.
                expense = db.query(
                    models.ExpenseModel
                ).filter_by(
                    source_purchase_id=purchase_id
                ).first()

                is_update = expense is not None
                # Якщо покупка походить із Shopping, шукаємо її
                # попередній план за shopping_item_id.
                if expense is None:
                    expense = db.query(
                        models.ExpenseModel
                    ).join(
                        models.FamilyBudgetModel,
                        models.ExpenseModel.budget_id
                        == models.FamilyBudgetModel.id,
                    ).filter(
                        models.ExpenseModel.shopping_item_id == purchase_id,
                        models.FamilyBudgetModel.family_id == family_id,
                        models.ExpenseModel.entry_type == "purchase",
                        models.ExpenseModel.is_planned == 1,
                        models.ExpenseModel.source_purchase_id.is_(None),
                    ).first()

                    if expense is not None:
                        is_update = True
                source_expense_id = data.get("source_expense_id")

                # Якщо фактичної витрати ще немає,
                # шукаємо відповідний запланований план покупки.
                if expense is None and source_expense_id is not None:
                    expense = db.query(
                        models.ExpenseModel
                    ).join(
                        models.FamilyBudgetModel,
                        models.ExpenseModel.budget_id
                        == models.FamilyBudgetModel.id,
                    ).filter(
                        models.ExpenseModel.id == int(source_expense_id),
                        models.FamilyBudgetModel.family_id == family_id,
                        models.ExpenseModel.entry_type == "purchase",
                        models.ExpenseModel.is_planned == 1,
                    ).first()

                    if expense is not None:
                        is_update = True

                quantity = float(data.get("quantity") or 1)

                if quantity <= 0:
                    raise ValueError("Purchase quantity must be positive")

                if expense is None:
                    # Покупка без попереднього бюджетного плану.
                    expense = models.ExpenseModel(
                        budget_id=budget.id,
                        user_id=int(data["user_id"]),
                        username=data.get("username"),
                        user_email=data.get("email"),
                        title=str(data["title"]).strip(),
                        amount=amount,
                        category=data.get("category") or "Загальні",
                        entry_type="purchase",
                        quantity=quantity,
                        is_planned=0,
                        date=purchase_date,
                        shopping_item_id=purchase_id,
                        source_purchase_id=purchase_id,
                    )
                    db.add(expense)
                    is_update = False

                else:
                    # Перетворюємо заплановану покупку
                    # на фактичну витрату.
                    expense.budget_id = budget.id
                    expense.title = str(data["title"]).strip()
                    expense.amount = amount
                    expense.category = data.get("category") or "Загальні"
                    expense.entry_type = "purchase"
                    expense.quantity = quantity
                    expense.date = purchase_date
                    expense.is_planned = 0
                    expense.shopping_item_id = purchase_id
                    expense.source_purchase_id = purchase_id

                db.flush()
                expense_to_publish = (expense, is_update)

            db.add(
                models.ProcessedEventModel(
                    event_id=event_id,
                    event_type=event_type,
                )
            )

            db.commit()

            # Видалення родини не повинно породжувати нові події витрат.
            if expense_to_publish is not None:
                if event_type == PURCHASE_DELETED:
                    expense_id, family_id = expense_to_publish
                    publish_expense_deleted(expense_id, family_id)
                else:
                    expense, is_update = expense_to_publish
                    db.refresh(expense)
                    if is_update:
                        publish_expense_updated(expense, family_id)
                    else:
                        publish_expense_created(expense, family_id)

            return True

        except IntegrityError:
            db.rollback()
            return (
                db.query(models.ProcessedEventModel)
                .filter_by(event_id=event_id)
                .first()
                is not None
            )

        except Exception:
            db.rollback()
            raise

        finally:
            db.close()

    except Exception:
        logger.exception("Could not process Shopping or family event")
        return False


def _consume_forever(ready_event=None):
    url = os.getenv("RABBITMQ_URL")
    if not url:
        logger.warning("RABBITMQ_URL is not configured; Budget consumer disabled")
        return
    while True:
        connection = None
        try:
            params = pika.URLParameters(url)
            params.heartbeat = 30
            params.blocked_connection_timeout = 10
            connection = pika.BlockingConnection(params)
            channel = connection.channel()
            channel.exchange_declare(exchange=EXCHANGE_NAME, exchange_type="topic", durable=True)
            channel.queue_declare(queue=QUEUE_NAME, durable=True)
            for key in (
                ROUTING_KEY,
                PURCHASE_UPDATED,
                PURCHASE_DELETED,
                FAMILY_DELETED,
                ITEM_ADDED_FROM_BUDGET,
                SHOPPING_PLAN_CREATED,
                SHOPPING_PLAN_UPDATED,
                SHOPPING_PLAN_DELETED,
            ):
                channel.queue_bind(
                    queue=QUEUE_NAME,
                    exchange=EXCHANGE_NAME,
                    routing_key=key,
                )
            if ready_event is not None:
                ready_event.set()
            channel.basic_qos(prefetch_count=20)

            def callback(ch, method, properties, body):
                if process_purchase_event(body):
                    ch.basic_ack(delivery_tag=method.delivery_tag)
                else:
                    ch.basic_nack(
                        delivery_tag=method.delivery_tag,
                        requeue=True,
                    )

            channel.basic_consume(queue=QUEUE_NAME, on_message_callback=callback)
            logger.info("Budget consuming %s", QUEUE_NAME)
            channel.start_consuming()
        except Exception:
            logger.exception("Budget RabbitMQ consumer disconnected; retrying")
            time.sleep(5)
        finally:
            if connection is not None and connection.is_open:
                connection.close()


def start_consumer():
    """Start consumer and wait briefly until its durable queue is bound."""
    url = os.getenv("RABBITMQ_URL")
    if not url:
        logger.warning("RABBITMQ_URL is not configured; consumer is disabled")
        return None
    ready_event = threading.Event()
    thread = threading.Thread(
        target=_consume_forever,
        args=(ready_event,),
        name="budget-service-rabbitmq-consumer",
        daemon=True,
    )
    thread.start()
    if not ready_event.wait(timeout=15):
        logger.warning("RabbitMQ queue was not confirmed ready within 15 seconds")
    return thread
