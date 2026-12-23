# FamilyPlan

**FamilyPlan** — вебзастосунок для спільного планування сімейного бюджету, обліку витрат та керування списками покупок.

Проєкт побудований на основі мікросервісної архітектури. Кожен backend-сервіс відповідає за окрему предметну область і використовує власну PostgreSQL-базу даних.

## Основні можливості

- Реєстрація та авторизація користувачів.
- Керування профілями та членством у родині.
- Розмежування прав доступу за ролями.
- Авторизація через Google OAuth.
- Створення та редагування сімейного бюджету.
- Облік планових і фактичних витрат.
- Розрахунок використаного бюджету та залишку.
- Спільні списки покупок.
- Історія придбаних товарів.
- Рекомендації на основі попередніх покупок.
- Нагадування про покупки.
- Аналітичні звіти та статистика витрат.
- Прогнозування майбутніх витрат.
- Асинхронна взаємодія між сервісами через RabbitMQ.

## Архітектура системи

Система складається з чотирьох backend-мікросервісів:

| Сервіс | Призначення | База даних |
|---|---|---|
| User Service | Користувачі, автентифікація, профілі, родини та ролі | user_db |
| Budget Service | Сімейні бюджети, планові та фактичні витрати | budget_db |
| Shopping Service | Списки покупок, історія, рекомендації та нагадування | shopping_db |
| Analytics Service | Звіти, статистика та прогнозування | analytics_db |

Для обміну повідомленнями між сервісами використовується RabbitMQ.

Кожен сервіс має власну базу даних, що забезпечує ізоляцію даних і зменшує залежність між компонентами системи.

Frontend реалізований на React та Vite.

## Використані технології

- **Backend:** Python, FastAPI.
- **Frontend:** React, Vite.
- **Database:** PostgreSQL.
- **Message Broker:** RabbitMQ.
- **Authentication:** JWT, bcrypt, Google OAuth.
- **Task Scheduling:** APScheduler.
- **Containerization:** Docker, Docker Compose.
- **Orchestration:** Kubernetes (k3d).
- **Configuration Management:** Kustomize.
- **Networking:** Kubernetes Services, Ingress.

## Структура проєкту

```text
FamilyPlan/
├── backend/
│   ├── user-service/
│   ├── budget-service/
│   ├── shopping-service/
│   └── analytics-service/
├── frontend/
├── k8s/
│   ├── databases/
│   ├── messaging/
│   ├── networking/
│   └── services/
├── docs/
│   ├── api.md
│   ├── testing.md
│   ├── architecture.md
│   ├── rabbitmq-events.md
│   ├── kubernetes.md
│   ├── security.md
│   └── review-report.md
├── tests/
│   └── integration/
├── docker-compose.yml
├── .env.example
└── README.md
```

## Локальний запуск

### 1. Підготовка середовища

Для запуску необхідні:

- Docker Desktop;
- Docker Compose;
- Node.js та npm.

Створи локальний файл конфігурації:

```powershell
Copy-Item .env.example .env
```

Заповни необхідні змінні середовища власними значеннями.

Файл `.env` не повинен потрапляти до Git.

### 2. Запуск backend та інфраструктури

```powershell
docker compose up --build -d
```

Перевір стан контейнерів:

```powershell
docker compose ps
```

Перегляд логів:

```powershell
docker compose logs -f
```

### 3. Запуск frontend

Перейди до каталогу frontend:

```powershell
cd frontend
npm install
npm run dev
```

Типова адреса frontend:

```text
http://localhost:5173
```

### 4. Локальні адреси сервісів

| Компонент | Адреса |
|---|---|
| User Service | http://localhost:8001 |
| Budget Service | http://localhost:8002 |
| Shopping Service | http://localhost:8003 |
| Analytics Service | http://localhost:8004 |
| RabbitMQ Management | http://localhost:15672 |

Адреси наведені для локального Docker Compose і можуть залежати від конфігурації портів.


## Тестування

Для запуску всіх модульних тестів мікросервісів виконайте:

```powershell
.\run-all-tests.ps1

## Kubernetes

Для розгортання у Kubernetes використовується k3d.

Маніфести організовані за допомогою Kustomize.

Перевірка конфігурації:

```powershell
kubectl kustomize k8s
```

Перевірка перед застосуванням:

```powershell
kubectl apply --dry-run=server -k k8s
```

Застосування маніфестів:

```powershell
kubectl apply -k k8s
```

Перевірка стану:

```powershell
kubectl get pods -n familyplan
kubectl get services -n familyplan
kubectl get pvc -n familyplan
```

Детальніше про Kubernetes див. у [docs/kubernetes.md](docs/kubernetes.md).

## Безпека

Для захисту системи використовуються:

- хешування паролів;
- JWT-автентифікація;
- контроль доступу до сімейних даних;
- внутрішні ключі для захищених міжсервісних endpoint-ів;
- Kubernetes Secrets для передавання чутливих параметрів.

Локальні конфігураційні значення зберігаються у `.env`, який не повинен додаватися до репозиторію.

Детальніше: [docs/security.md](docs/security.md).

## Документація

- [Архітектура системи](docs/architecture.md)
- [RabbitMQ та обмін повідомленнями](docs/rabbitmq-events.md)
- [Розгортання Kubernetes](docs/kubernetes.md)
- [Безпека та секрети](docs/security.md)
- [Звіт перевірки проєкту](docs/review-report.md)
- [Інтеграційні сценарії](tests/integration/README.md)
- [API сервісів](docs/api.md)
- [Модульне тестування](docs/testing.md)
