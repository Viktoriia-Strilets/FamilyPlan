# Архітектура FamilyPlan

## Загальна схема

```mermaid
flowchart LR
    UI[React + Vite<br/>localhost:5173]
    U[User Service<br/>:8001]
    B[Budget Service<br/>:8002]
    S[Shopping Service<br/>:8003]
    A[Analytics Service<br/>:8004]
    R[(RabbitMQ)]
    UDB[(user_db)]
    BDB[(budget_db)]
    SDB[(shopping_db)]
    ADB[(analytics_db)]

    UI --> U
    UI --> B
    UI --> S
    UI --> A
    U --> UDB
    B --> BDB
    S --> SDB
    A --> ADB
    S -- HTTP: purchase / planned expense --> B
    B -- budget.expense.created --> R
    R -- consumer --> A
```

## Принципи

1. **Database per Service.** Кожен мікросервіс володіє власною схемою та базою даних. Інші сервіси не читають і не змінюють її напряму.
2. **API Gateway не використовується.** Frontend звертається до сервісів через окремі URL, налаштовані у frontend.
3. **JWT.** User Service видає токен. Budget, Shopping та Analytics перевіряють підпис і використовують `family_id` із токена для ізоляції даних родин.
4. **Синхронна інтеграція.** Shopping викликає внутрішній API Budget, коли фактична покупка має бути відображена у бюджеті або коли завершується запланована витрата. `INTERNAL_API_KEY` захищає внутрішні endpoint-и.
5. **Асинхронна інтеграція.** Budget публікує подію `budget.expense.created` після збереження фактичної витрати. Analytics споживає подію та оновлює статистику за категорією і місяцем.
6. **Ідемпотентність.** Для подій Analytics зберігає `event_id` у `processed_events`, щоб повторна доставка не збільшувала суму вдруге.

## Межі відповідальності

### User Service
- облікові записи, паролі та JWT;
- профілі та членство в родині;
- ролі й запрошення;
- Google OAuth за конфігурації OAuth credentials.

### Budget Service
- бюджетні періоди родин;
- планові та фактичні витрати;
- обчислення залишку;
- контроль прав на зміну бюджету.

### Shopping Service
- спільні списки товарів;
- позначення придбаних товарів та історія;
- зв'язок товару з плановою витратою;
- рекомендації та нагадування.

### Analytics Service
- звіти;
- агрегована статистика за категоріями;
- прогнозні показники;
- проєкція фактичних витрат, отриманих через RabbitMQ.

## Важливі обмеження поточної реалізації

- RabbitMQ-публікація виконується після фіксації транзакції Budget DB. Якщо брокер недоступний у цей момент, HTTP-операція не скасовується, але подія може бути втрачена. Для production-рівня надійності потрібно додати Transactional Outbox та окремий publisher worker.
- Для локального навчального середовища сервіси створюють таблиці через `Base.metadata.create_all`. Для еволюції схеми у production варто додати Alembic migrations.
- У compose frontend запускається окремо через Vite, а не в контейнері.
