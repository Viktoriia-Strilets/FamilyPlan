# RabbitMQ та обмін повідомленнями

## 1. Призначення RabbitMQ

RabbitMQ використовується у FamilyPlan як брокер повідомлень для асинхронної взаємодії між мікросервісами.

Основне призначення інтеграції — передача інформації про фактичні витрати з Budget Service до Analytics Service.

Це дозволяє Analytics Service отримувати оновлення без прямого доступу до бази даних Budget Service.

## 2. Архітектура обміну повідомленнями

У системі використовується Topic Exchange:

- Exchange: `familyplan.events`
- Тип: `topic`
- Routing key: `budget.expense.created`
- Queue: `analytics.budget-events`

Publisher розташований у Budget Service.

Consumer розташований у Analytics Service.

## 3. Формат події

Приклад структури повідомлення:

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

Значення є демонстраційними. Реальні дані формуються Budget Service.

## 4. Послідовність обробки

1. Користувач додає фактичну витрату.
2. Budget Service зберігає витрату у власній базі даних.
3. Після успішного commit викликається механізм публікації події.
4. Publisher надсилає повідомлення до `familyplan.events`.
5. RabbitMQ маршрутизує повідомлення до `analytics.budget-events`.
6. Analytics Consumer отримує повідомлення.
7. Consumer перевіряє, чи оброблялася подія раніше.
8. Якщо подія нова, Analytics Service оновлює відповідну статистику.
9. Після успішної обробки повідомлення підтверджується через ACK.

## 5. Надійність обробки

У реалізації передбачені:

- durable exchange;
- durable queue;
- persistent messages;
- ручне підтвердження обробки повідомлень;
- перевірка повторної обробки подій через `event_id`;
- механізми повторної обробки та Dead Letter Queue для відповідних сценаріїв.

Ідемпотентність дозволяє уникати повторного врахування однієї події в аналітичних даних.

## 6. Налаштування підключення

Підключення до RabbitMQ виконується через змінні середовища.

Приклад конфігурації:

```dotenv
RABBITMQ_USER=familyplan
RABBITMQ_PASSWORD=CHANGE_ME_TO_A_RANDOM_SECRET
RABBITMQ_URL=amqp://familyplan:CHANGE_ME_TO_A_RANDOM_SECRET@rabbitmq:5672/%2F
```

Це лише приклад. Не використовуй placeholder як реальний пароль.

## 7. Перевірка роботи

Після запуску системи можна переглянути логи:

```powershell
docker compose logs -f budget-service analytics-service rabbitmq
```

Для перевірки потрібно:

1. Створити фактичну витрату.
2. Переконатися, що Budget Service опублікував повідомлення.
3. Перевірити отримання повідомлення Analytics Service.
4. Переконатися, що аналітична статистика оновилася.

RabbitMQ Management UI доступний за адресою:

```text
http://localhost:15672
```

за умови, що порт опубліковано в Docker Compose.

## 8. Обмеження

Поточний механізм публікує повідомлення після commit транзакції бази даних.

Якщо RabbitMQ стає недоступним у проміжку між збереженням витрати та успішною публікацією, подія може бути втрачена.

Для усунення цього ризику можна реалізувати Transactional Outbox, який забезпечить збереження події разом із бізнес-транзакцією.