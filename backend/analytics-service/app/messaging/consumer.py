"""RabbitMQ consumer that builds analytics projections from events."""

import json
import logging
import os
import threading
import time

import pika
from sqlalchemy.exc import IntegrityError

from app.database import SessionLocal
from app.models import (
    ProcessedEventModel,
    CategoryStatisticsModel,
)
from app.services import aggregation_service


logger = logging.getLogger(__name__)

EXCHANGE_NAME = "familyplan.events"
QUEUE_NAME = "analytics.budget-events"

EXPENSE_CREATED = "budget.expense.created"
EXPENSE_UPDATED = "budget.expense.updated"
EXPENSE_DELETED = "budget.expense.deleted"
FAMILY_DELETED = "family.deleted"

SUPPORTED_EVENTS = {
    EXPENSE_CREATED,
    EXPENSE_UPDATED,
    EXPENSE_DELETED,
    FAMILY_DELETED,
}

RETRY_EXCHANGE_NAME = "familyplan.retry"
RETRY_QUEUE_NAME = "analytics.retry"
RETRY_ROUTING_KEY = "analytics.retry"

DLQ_EXCHANGE_NAME = "familyplan.dead"
DLQ_QUEUE_NAME = "analytics.dead"
DLQ_ROUTING_KEY = "analytics.dead"

MAX_RETRIES = 3
RETRY_DELAY_MS = 10_000

def process_event_message(body: bytes) -> bool:
    """Обробляє RabbitMQ-подію з перевіркою ідемпотентності."""

    db = None
    event_id = None

    try:
        event = json.loads(body.decode("utf-8"))

        event_id = event["event_id"]
        event_type = event["event_type"]
        data = event["data"]

        if not event_id or not isinstance(data, dict):
            raise ValueError("Invalid event structure")

        if event_type not in SUPPORTED_EVENTS:
            logger.info(
                "Ignoring unsupported analytics event: %s",
                event_type,
            )
            return True

        db = SessionLocal()

        # Перевіряємо, чи не оброблялася подія раніше.
        already_processed = (
            db.query(ProcessedEventModel)
            .filter_by(event_id=event_id)
            .first()
        )

        if already_processed:
            return True

        if event_type in (EXPENSE_CREATED, EXPENSE_UPDATED):
            aggregation_service.upsert_expense(db, data)

        elif event_type == EXPENSE_DELETED:
            aggregation_service.delete_expense(db, data)

        elif event_type == FAMILY_DELETED:
            family_id = int(data["family_id"])
            aggregation_service.delete_family_data(db, family_id)

        # Фіксуємо оброблену подію.
        db.add(
            ProcessedEventModel(
                event_id=event_id,
                event_type=event_type,
            )
        )
        db.commit()

        return True

    except IntegrityError:
        if db is not None:
            db.rollback()

            # Можлива конкурентна обробка тієї самої події.
            if event_id is not None:
                already_processed = (
                    db.query(ProcessedEventModel)
                    .filter_by(event_id=event_id)
                    .first()
                )

                if already_processed:
                    return True

        logger.exception(
            "Integrity error while processing analytics event: %s",
            event_id,
        )
        return False

    except Exception:
        if db is not None:
            db.rollback()

        logger.exception("Invalid or unprocessable analytics event")
        return False

    finally:
        if db is not None:
            db.close()


def _consume_forever(ready_event=None):
    rabbitmq_url = os.getenv("RABBITMQ_URL")

    if not rabbitmq_url:
        logger.warning(
            "RABBITMQ_URL is not configured; analytics consumer is disabled"
        )
        return

    while True:
        connection = None

        try:
            params = pika.URLParameters(rabbitmq_url)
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

            # Підписка на всі потрібні події аналітики.
            for routing_key in SUPPORTED_EVENTS:
                channel.queue_bind(
                    queue=QUEUE_NAME,
                    exchange=EXCHANGE_NAME,
                    routing_key=routing_key,
                )

            # Exchange для повторних спроб.
            channel.exchange_declare(
                exchange=RETRY_EXCHANGE_NAME,
                exchange_type="direct",
                durable=True,
            )

            # Черга повторних спроб.
            channel.queue_declare(
                queue=RETRY_QUEUE_NAME,
                durable=True,
                arguments={
                    "x-message-ttl": RETRY_DELAY_MS,
                    "x-dead-letter-exchange": EXCHANGE_NAME,
                    "x-dead-letter-routing-key": RETRY_ROUTING_KEY,
                },
            )

            channel.queue_bind(
                queue=RETRY_QUEUE_NAME,
                exchange=RETRY_EXCHANGE_NAME,
                routing_key=RETRY_ROUTING_KEY,
            )

            # Черга повідомлень, які не вдалося обробити.
            channel.exchange_declare(
                exchange=DLQ_EXCHANGE_NAME,
                exchange_type="direct",
                durable=True,
            )

            channel.queue_declare(
                queue=DLQ_QUEUE_NAME,
                durable=True,
            )

            channel.queue_bind(
                queue=DLQ_QUEUE_NAME,
                exchange=DLQ_EXCHANGE_NAME,
                routing_key=DLQ_ROUTING_KEY,
            )
            channel.queue_bind(
                queue=QUEUE_NAME,
                exchange=EXCHANGE_NAME,
                routing_key=RETRY_ROUTING_KEY,
            )

            if ready_event is not None:
                ready_event.set()

            channel.basic_qos(prefetch_count=20)

            def callback(ch, method, properties, body):
                if process_event_message(body):
                    ch.basic_ack(
                        delivery_tag=method.delivery_tag
                    )
                    return

                headers = (
                    properties.headers
                    if properties is not None and properties.headers
                    else {}
                )

                retry_count = int(
                    headers.get("x-analytics-retry-count", 0)
                )

                if retry_count < MAX_RETRIES:
                    new_headers = dict(headers)
                    new_headers["x-analytics-retry-count"] = retry_count + 1

                    logger.warning(
                        "Analytics event processing failed. "
                        "Scheduling retry %s/%s",
                        retry_count + 1,
                        MAX_RETRIES,
                    )

                    ch.basic_publish(
                        exchange=RETRY_EXCHANGE_NAME,
                        routing_key=RETRY_ROUTING_KEY,
                        body=body,
                        properties=pika.BasicProperties(
                            delivery_mode=2,
                            content_type="application/json",
                            headers=new_headers,
                        ),
                        mandatory=True,
                    )

                else:
                    try:
                        event_id = json.loads(body.decode("utf-8")).get(
                            "event_id",
                            "unknown",
                        )
                    except (json.JSONDecodeError, UnicodeDecodeError):
                        event_id = "unknown"

                    logger.error(
                        "Analytics event exceeded maximum retries. "
                        "Sending to DLQ. event_id=%s",
                        event_id,
                    )

                    ch.basic_publish(
                        exchange=DLQ_EXCHANGE_NAME,
                        routing_key=DLQ_ROUTING_KEY,
                        body=body,
                        properties=pika.BasicProperties(
                            delivery_mode=2,
                            content_type="application/json",
                            headers=headers,
                        ),
                        mandatory=True,
                    )

                # Підтверджуємо оригінальне повідомлення лише після
                # успішної публікації його копії в retry або DLQ.
                ch.basic_ack(
                    delivery_tag=method.delivery_tag
                )

            channel.confirm_delivery()

            channel.basic_consume(
                queue=QUEUE_NAME,
                on_message_callback=callback,
            )

            logger.info(
                "Analytics is consuming RabbitMQ queue %s",
                QUEUE_NAME,
            )

            channel.start_consuming()

        except Exception:
            logger.exception(
                "RabbitMQ consumer disconnected; retrying in 5 seconds"
            )
            time.sleep(5)

        finally:
            if connection is not None and connection.is_open:
                connection.close()


def start_consumer():
    """Запускає Consumer та очікує готовності черги."""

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
        name="analytics-service-rabbitmq-consumer",
        daemon=True,
    )

    thread.start()

    if not ready_event.wait(timeout=15):
        logger.warning(
            "RabbitMQ queue was not confirmed ready within 15 seconds"
        )

    return thread