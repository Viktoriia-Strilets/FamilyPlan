# API сервісів

Усі бізнес-endpoint-и, крім реєстрації/авторизації та health/root endpoint-ів, очікують `Authorization: Bearer <JWT>`. Swagger UI кожного сервісу доступний на `/docs`.

## User Service — `http://localhost:8001`

| Метод | Endpoint | Призначення |
|---|---|---|
| POST | `/users/register` | Реєстрація |
| POST | `/users/login` | Авторизація |
| GET | `/users/me` | Поточний профіль |
| PUT | `/users/{user_id}` | Оновлення профілю |
| GET/POST | `/families` | Перегляд / створення родини |
| PUT | `/families/{family_id}` | Редагування родини |
| GET | `/families/members` | Учасники родини |
| GET | `/auth/google/login` | Початок Google OAuth |
| GET | `/auth/google/callback` | OAuth callback |
| POST | `/auth/google/register` | Завершення реєстрації нового Google-користувача |
| POST | `/auth/google/link-token` | Створення тимчасового токена для прив'язування Google |
| GET | `/auth/google/link` | Прив'язування Google до профілю |

Фактичні параметри запитів і додаткові адміністративні маршрути дивіться в OpenAPI: `http://localhost:8001/docs`.

## Budget Service — `http://localhost:8002`

| Метод | Endpoint | Призначення |
|---|---|---|
| GET | `/budgets` | Бюджети та підсумки родини |
| POST | `/budgets` | Створення бюджетного періоду (голова родини) |
| PUT | `/budgets/{budget_id}` | Оновлення бюджету |
| DELETE | `/budgets/{budget_id}` | Видалення бюджету |
| POST | `/budgets/expenses` | Додавання планової або фактичної витрати |
| PUT | `/budgets/expenses/{expense_id}` | Редагування планової витрати |
| DELETE | `/budgets/expenses/{expense_id}` | Видалення витрати/плану |
| POST | `/budgets/expenses/from-shopping` | Внутрішній endpoint створення витрати з покупки |
| POST | `/budgets/expenses/complete-planned-from-shopping` | Внутрішнє завершення планової витрати покупкою |

Створення, редагування та видалення бюджетного періоду обмежене роллю голови родини. Учасники родини можуть додавати планові витрати.

## Shopping Service — `http://localhost:8003`

| Метод | Endpoint | Призначення |
|---|---|---|
| POST | `/items/sync-budget-plans` | Синхронізація активних планів бюджету зі списком покупок (без дублікатів) |
| GET | `/items` | Спільний список покупок родини |
| POST | `/items` | Додавання товару |
| PUT | `/items/{item_id}` | Редагування товару |
| PATCH | `/items/{item_id}/buy` | Позначення придбаним |
| DELETE | `/items/{item_id}` | Видалення товару |
| GET | `/history` | Історія придбаних товарів |
| GET | `/recommendations` | Рекомендації за повторними покупками |
| GET | `/reminders` | Нагадування про сьогоднішні/прострочені покупки |

## Analytics Service — `http://localhost:8004`

| Метод | Endpoint | Призначення |
|---|---|---|
| GET | `/reports/` | Звіти родини |
| POST | `/reports/` | Створення звіту |
| DELETE | `/reports/{report_id}` | Видалення звіту |
| GET | `/analytics/categories/{YYYY-MM}` | Статистика витрат за категоріями за місяць |
| GET | `/analytics/forecast` | Прогноз майбутніх витрат |

## Внутрішні endpoint-и

`/budgets/expenses/from-shopping` та `/budgets/expenses/complete-planned-from-shopping` призначені для виклику Shopping Service. Вони вимагають заголовок `X-Internal-Api-Key` (у коді обидва варіанти назви заголовка нормалізуються FastAPI). Не використовуйте їх із браузера напряму.
