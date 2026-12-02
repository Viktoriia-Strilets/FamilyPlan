
import os
import re
import time
import uuid
import subprocess

import httpx
from datetime import datetime, timedelta

USER_URL = "http://localhost:8001"
BUDGET_URL = "http://localhost:8002"
SHOPPING_URL = "http://localhost:8003"

TIMEOUT = 30
POLL_INTERVAL = 1

PASSWORD = "TestPassword123!"

DB_CONFIG = {
    "budget": {
        "container": "budget_db",
        "database": "budget_db",
    },
    "shopping": {
        "container": "shopping_db",
        "database": "shopping_db",
    },
    "analytics": {
        "container": "analytics_db",
        "database": "analytics_db",
    },
}


def api_request(method, url, token=None, json=None):
    headers = {}

    if token:
        headers["Authorization"] = f"Bearer {token}"

    response = httpx.request(
        method,
        url,
        headers=headers,
        json=json,
        timeout=15,
    )

    assert response.is_success, (
        f"{method} {url} failed: "
        f"{response.status_code} {response.text}"
    )

    if response.content:
        return response.json()

    return None


def db_query(service, sql):
    config = DB_CONFIG[service]

    result = subprocess.run(
        [
            "docker",
            "exec",
            config["container"],
            "psql",
            "-U",
            "postgres",
            "-d",
            config["database"],
            "-t",
            "-A",
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    return result.stdout.strip()


def wait_until(check, description, timeout=TIMEOUT):
    started = time.time()

    while time.time() - started < timeout:
        if check():
            print(f"[OK] {description}")
            return

        time.sleep(POLL_INTERVAL)

    raise AssertionError(
        f"Timeout waiting for: {description}"
    )


def table_count(service, table, condition):
    # Назви таблиць тут задаються тестом або читаються
    # з information_schema, а не з користувацького вводу.
    assert re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9_]*", table)

    sql = f'SELECT COUNT(*) FROM "{table}" WHERE {condition};'

    return int(db_query(service, sql))


def test_family_deleted_event():
    unique = uuid.uuid4().hex[:10]

    email = f"family_test_{unique}@example.com"
    username = f"family_test_{unique}"

    print("\n=== 1. Register test user and family ===")

    registration = api_request(
        "POST",
        f"{USER_URL}/users/register",
        json={
            "username": username,
            "email": email,
            "password": PASSWORD,
            "invite_code": "",
            "family_name": f"Integration Test {unique}",
            "create_family": True,
        },
    )

    print("Registration:", registration)

    print("\n=== 2. Login ===")

    login = api_request(
        "POST",
        f"{USER_URL}/users/login",
        json={
            "email": email,
            "password": PASSWORD,
        },
    )

    token = login["access_token"]

    me = api_request(
        "GET",
        f"{USER_URL}/users/me",
        token=token,
    )

    family_id = me["family_id"]

    assert family_id is not None

    print("Test family ID:", family_id)

    print("\n=== 3. Create budget ===")

    now = datetime.now().astimezone()

    budget = api_request(
        "POST",
        f"{BUDGET_URL}/budgets",
        token=token,
        json={
            "total_planned_budget": 5000,
            "currency": "UAH",
            "start_date": now.isoformat(),
            "end_date": (now + timedelta(days=30)).isoformat(),
        },
    )

    print("Budget:", budget)

    print("\n=== 4. Create expense ===")

    expense = api_request(
        "POST",
        f"{BUDGET_URL}/budgets/expenses",
        token=token,
        json={
            "title": f"Integration expense {unique}",
            "amount": 123.45,
            "category": "Integration test",
            "is_planned": 0,
        },
    )

    print("Expense:", expense)

    print("\n=== 5. Create shopping item ===")

    item = api_request(
        "POST",
        f"{SHOPPING_URL}/items",
        token=token,
        json={
            "name": f"Integration item {unique}",
            "quantity": 2,
            "category": "Integration test",
            "estimated_price": 250,
        },
    )

    print("Shopping item:", item)

    print("\n=== 6. Wait for Analytics event ===")

    wait_until(
        lambda: table_count(
            "analytics",
            "expense_facts",
            f"family_id = {int(family_id)}",
        ) > 0,
        "Analytics received expense event",
    )

    print("\n=== 7. Save budget IDs before deletion ===")

    budget_ids = db_query(
        "budget",
        f"""
        SELECT COALESCE(
            string_agg(id::text, ','),
            ''
        )
        FROM family_budgets
        WHERE family_id = {int(family_id)};
        """,
    )

    assert budget_ids, "No family budget found in Budget DB"

    print("Budget IDs:", budget_ids)

    print("\n=== 8. Verify test data exists ===")

    assert table_count(
        "shopping",
        "shopping_items",
        f"family_id = {int(family_id)}",
    ) > 0

    assert table_count(
        "analytics",
        "expense_facts",
        f"family_id = {int(family_id)}",
    ) > 0

    print("[OK] Test data exists in downstream services")

    print("\n=== 9. Delete test family ===")

    api_request(
        "DELETE",
        f"{USER_URL}/families/{family_id}",
        token=token,
    )

    print("[OK] Family deletion request accepted")

    print("\n=== 10. Verify Budget cleanup ===")

    wait_until(
        lambda: table_count(
            "budget",
            "family_budgets",
            f"family_id = {int(family_id)}",
        ) == 0,
        "Budget records deleted",
    )

    # Перевіряємо також витрати, що належали бюджетам сім'ї.
    expense_tables = db_query(
        "budget",
        """
        SELECT table_name
        FROM information_schema.columns
        WHERE table_schema = 'public'
          AND column_name = 'budget_id'
        ORDER BY table_name;
        """,
    ).splitlines()

    ids_array = ",".join(
        value for value in budget_ids.split(",")
        if value.isdigit()
    )

    for table in expense_tables:
        if not table:
            continue

        wait_until(
            lambda t=table: table_count(
                "budget",
                t,
                f"budget_id IN ({ids_array})",
            ) == 0,
            f"Budget references cleaned in {table}",
        )

    print("\n=== 11. Verify Shopping cleanup ===")

    wait_until(
        lambda: table_count(
            "shopping",
            "shopping_items",
            f"family_id = {int(family_id)}",
        ) == 0,
        "Shopping items deleted",
    )

    print("\n=== 12. Verify Analytics cleanup ===")

    for table in (
        "expense_facts",
        "category_statistics",
        "expense_reports",
    ):
        wait_until(
            lambda t=table: table_count(
                "analytics",
                t,
                f"family_id = {int(family_id)}",
            ) == 0,
            f"Analytics table {table} cleaned",
        )

    print("\n=== INTEGRATION TEST PASSED ===")
