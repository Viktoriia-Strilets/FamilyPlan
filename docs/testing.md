# Тестування FamilyPlan

## Модульні тести за сервісами

Тести кожного сервісу знаходяться у його каталозі `backend/<service>/tests`. Запуск:
```powershell
py -3.12 -m pip install -r backend/user-service/requirements.txt
py -3.12 -m pytest backend/user-service/tests -v
```

Аналогічно для `budget-service`, `shopping-service`, `analytics-service`. Для повного прогону використовуйте:
```powershell
.\run-all-tests.ps1
```

## Що перевіряється

- User Service: реєстрація, авторизація, профілі, родини, ролі, OAuth та адміністративні сценарії.
- Budget Service: створення й редагування бюджетів, періоди, витрати, підрахунки та права доступу.
- Shopping Service: CRUD списку, історія, рекомендації, нагадування та інтеграційні обмеження.
- Analytics Service: звіти, статистика категорій та прогнозування.

## Перевірка RabbitMQ вручну

1. Переконайтеся, що `rabbitmq`, `budget-service` та `analytics-service` мають стан healthy/running:
   ```powershell
   docker compose ps
   ```
2. Створіть фактичну витрату через Budget API або позначте товар придбаним у Shopping із фактичною ціною.
3. Перевірте логи:
   ```powershell
   docker compose logs --tail 100 budget-service analytics-service
   ```
4. Перевірте `GET /analytics/categories/YYYY-MM` для місяця витрати.

## Обмеження перевірки

Тести, що запускаються окремо, можуть використовувати SQLite та моки й не підтверджують працездатність Docker-мережі чи реального RabbitMQ. Тому після unit-тестів потрібна окрема інтеграційна перевірка через `docker compose up --build -d`.

Якщо змінювалися моделі БД після попереднього запуску, `create_all` створить нові таблиці, але не змінить уже наявні. Для чистого навчального запуску з видаленням локальних даних:
```powershell
docker compose down -v
docker compose up --build -d
```
Увага: `down -v` видаляє всі дані PostgreSQL та RabbitMQ.
