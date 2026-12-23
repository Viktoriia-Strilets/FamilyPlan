# Розгортання FamilyPlan у Kubernetes

## 1. Загальна інформація

Для розгортання FamilyPlan використовується Kubernetes у локальному кластері k3d.

Конфігурація організована за допомогою Kustomize.

Kubernetes використовується для керування backend-мікросервісами, базами даних, RabbitMQ та мережевою взаємодією.

Frontend у поточній реалізації запускається окремо через Vite.

## 2. Структура Kubernetes-маніфестів

```text
k8s/
├── kustomization.yaml
├── namespace.yaml
├── databases/
│   ├── kustomization.yaml
│   ├── user-db-statefulset.yaml
│   └── ...
├── messaging/
│   ├── kustomization.yaml
│   └── ...
├── services/
│   ├── kustomization.yaml
│   └── ...
└── networking/
    ├── kustomization.yaml
    └── ingress.yaml
```

Маніфести розділені на логічні групи:

- `databases` — PostgreSQL;
- `messaging` — RabbitMQ;
- `services` — backend-мікросервіси;
- `networking` — Ingress.

## 3. Backend-сервіси

У Kubernetes розгортаються чотири backend-компоненти:

1. User Service.
2. Budget Service.
3. Shopping Service.
4. Analytics Service.

Для кожного сервісу використовуються:

- Deployment;
- Service;
- змінні середовища;
- readiness та liveness probes;
- requests та limits ресурсів.

## 4. Бази даних

Для кожного мікросервісу використовується окремий PostgreSQL StatefulSet.

| Сервіс | База даних |
|---|---|
| User Service | user_db |
| Budget Service | budget_db |
| Shopping Service | shopping_db |
| Analytics Service | analytics_db |

Для збереження даних використовуються PersistentVolumeClaim.

Це дозволяє зберігати дані незалежно від життєвого циклу Pod.

## 5. RabbitMQ

RabbitMQ розгортається окремим StatefulSet.

Для нього передбачено Kubernetes Service, через який backend-сервіси отримують доступ до брокера.

## 6. Мережа та Ingress

Для доступу до backend API використовується Kubernetes Ingress.

Ingress маршрутизує зовнішні HTTP-запити до відповідних Kubernetes Services.

У локальному k3d-кластері доступ до Ingress налаштований через локальні порти.

## 7. Kustomize

Для керування конфігурацією використовується Kustomize.

Перевірка побудови конфігурації:

```powershell
kubectl kustomize k8s
```

Перевірка без застосування:

```powershell
kubectl apply --dry-run=client -k k8s
```

Перевірка через Kubernetes API Server:

```powershell
kubectl apply --dry-run=server -k k8s
```

Застосування:

```powershell
kubectl apply -k k8s
```

## 8. Перевірка розгортання

Перевірка Pod:

```powershell
kubectl get pods -n familyplan
```

Перевірка Deployment:

```powershell
kubectl get deployments -n familyplan
```

Перевірка StatefulSet:

```powershell
kubectl get statefulsets -n familyplan
```

Перевірка Service:

```powershell
kubectl get services -n familyplan
```

Перевірка PersistentVolumeClaim:

```powershell
kubectl get pvc -n familyplan
```

Перевірка Ingress:

```powershell
kubectl get ingress -n familyplan
```

## 9. Моніторинг ресурсів

У кластері встановлено metrics-server.

Він дозволяє переглядати поточне використання CPU та пам'яті:

```powershell
kubectl top nodes
kubectl top pods -n familyplan
```

metrics-server забезпечує базові ресурсні метрики Kubernetes.

Він не замінює повноцінну систему моніторингу з історичними показниками та графічними дашбордами.

Для цього необхідно додати Prometheus і Grafana.

## 10. Kubernetes Secrets

Для передавання чутливих параметрів контейнерам використовуються Kubernetes Secrets.

Маніфести Deployment повинні отримувати такі значення через `secretKeyRef` або `envFrom`.

Важливо: Base64-кодування Kubernetes Secret не є шифруванням.

Реальні секрети не повинні зберігатися у відкритому вигляді в Git.

## 11. Обмеження

Поточна конфігурація призначена для локального навчального середовища.

Для production необхідно додатково передбачити:

- TLS;
- обмеження мережевої взаємодії;
- резервне копіювання PostgreSQL;
- централізоване керування секретами;
- повноцінний моніторинг;
- контроль доступу до Kubernetes API.