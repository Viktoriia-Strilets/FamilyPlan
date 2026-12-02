# RabbitMQ: події між мікросервісами

## Призначення

RabbitMQ використовується для асинхронної передачі фактів про фактичні витрати з Budget Service до Analytics Service. Аналітика не опитує бюджетну БД і не залежить від її структури.

## Топологія

- Exchange: `familyplan.events`
- Тип: `topic`
- Routing key: `budget.expense.created`
- Queue: `analytics.budget-events`
- Durable exchange, queue та persistent messages.

Publisher: `backend/budget-service/app/messaging/publisher.py`.

Consumer: `backend/analytics-service/app/messaging/consumer.py`.

## Формат повідомлення

```json
{
  "event_id": "uuid",
  "event_type": "budget.expense.created",
  "occurred_at": "2026-12-01T10:00:00Z",
  "data": {
    "expense_id": 123,
    "family_id": 5,
    "title": "Продукти",
    "category": "Продукти",
    "amount": 450.0,
    "date": "2026-12-01T10:00:00"
  }
}
```

## Послідовність

1. Budget Service зберігає фактичну витрату в `budget_db`.
2. Після успішного commit викликає `publish_expense_created`.
3. Publisher надсилає persistent-повідомлення до topic exchange.
4. Analytics Consumer отримує повідомлення з `analytics.budget-events`.
5. Consumer перевіряє `event_id` у `processed_events`.
6. Якщо подія нова, збільшує `category_statistics.total_amount` для пари `family_id + category + period` та фіксує `event_id`.
7. Consumer підтверджує повідомлення через ACK. Повторно доставлене повідомлення не застосовується вдруге.

Планові витрати не публікуються як фактичні. Подія створюється після реального додавання витрати або завершення запланованої витрати покупкою.

## Налаштування

У `.env`:
```dotenv
RABBITMQ_USER=familyplan
RABBITMQ_PASSWORD=change_to_url_safe_password
```

Docker Compose формує `RABBITMQ_URL` для сервісів. RabbitMQ Management UI: `http://localhost:15672`.

## Перевірка

1. Запустити `docker compose up --build -d`.
2. Створити фактичну витрату або позначити покупку придбаною з фактичною ціною.
3. Перевірити логи:
   ```powershell
   docker compose logs -f budget-service analytics-service rabbitmq
   ```
4. Перевірити статистику категорій через Analytics API:
   `GET http://localhost:8004/analytics/categories/YYYY-MM`.

Якщо подія не з'являється, перевірити `RABBITMQ_URL`, доступність RabbitMQ та логи обох сервісів.

## Надійність

Повідомлення та черга durable, повідомлення persistent, consumer використовує manual ACK та ідемпотентність. Поточна реалізація не має Transactional Outbox: короткочасна недоступність брокера після commit може призвести до втрати події. Це свідоме спрощення навчальної реалізації, яке варто зазначити у звіті.
