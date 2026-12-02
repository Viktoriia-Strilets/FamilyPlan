"""Спільна обгортка для публікації та споживання RabbitMQ-подій."""

import json
import logging
import os
import threading
import time
import uuid

from datetime import datetime, timezone

import pika

from familyplan_common.events import EXCHANGE

logger = logging.getLogger(__name__)


def _url():
    return os.getenv("RABBITMQ_URL")


def publish_event(routing_key: str, payload: dict) -> bool:
    """Публікує подію у форматі спільного контракту FamilyPlan."""

    url = _url()
    if not url:
        logger.warning(
            "RABBITMQ_URL не задано — подію %s не опубліковано",
            routing_key,
        )
        return False

    event = {
        "event_id": str(uuid.uuid4()),
        "event_type": routing_key,
        "occurred_at": datetime.now(timezone.utc).isoformat(),
        "data": payload,
    }

    try:
        connection = pika.BlockingConnection(
            pika.URLParameters(url)
        )
        try:
            channel = connection.channel()
            channel.confirm_delivery()

            channel.exchange_declare(
                exchange=EXCHANGE,
                exchange_type="topic",
                durable=True,
            )

            channel.basic_publish(
                exchange=EXCHANGE,
                routing_key=routing_key,
                body=json.dumps(
                    event,
                    default=str,
                ).encode("utf-8"),
                properties=pika.BasicProperties(
                    content_type="application/json",
                    delivery_mode=2,
                    message_id=event["event_id"],
                ),
                mandatory=True,
            )

        finally:
            connection.close()

        return True

    except Exception:
        logger.exception(
            "Не вдалося опублікувати подію %s",
            routing_key,
        )
        return False


def start_consumer(queue: str, bindings: dict) -> threading.Thread | None:
    """Запускає фоновий RabbitMQ consumer."""

    url = _url()

    if not url:
        logger.info(
            "RABBITMQ_URL не задано — consumer %s вимкнено",
            queue,
        )
        return None

    def on_message(channel, method, _properties, body):
        handler = bindings.get(method.routing_key)

        try:
            if handler is None:
                raise ValueError(
                    f"Немає обробника для {method.routing_key}"
                )

            handler(json.loads(body))

            channel.basic_ack(method.delivery_tag)

        except Exception:
            logger.exception(
                "Помилка обробки %s",
                method.routing_key,
            )
            channel.basic_nack(
                method.delivery_tag,
                requeue=False,
            )

    def run():
        while True:
            try:
                connection = pika.BlockingConnection(
                    pika.URLParameters(url)
                )

                channel = connection.channel()

                channel.exchange_declare(
                    exchange=EXCHANGE,
                    exchange_type="topic",
                    durable=True,
                )

                channel.queue_declare(
                    queue=queue,
                    durable=True,
                )

                for key in bindings:
                    channel.queue_bind(
                        queue=queue,
                        exchange=EXCHANGE,
                        routing_key=key,
                    )

                channel.basic_qos(prefetch_count=10)

                channel.basic_consume(
                    queue=queue,
                    on_message_callback=on_message,
                )

                logger.info("Consumer %s запущено", queue)

                channel.start_consuming()

            except Exception:
                logger.exception(
                    "Consumer %s втратив з'єднання, повтор через 5 с",
                    queue,
                )
                time.sleep(5)

    thread = threading.Thread(
        target=run,
        name=f"consumer-{queue}",
        daemon=True,
    )

    thread.start()

    return thread