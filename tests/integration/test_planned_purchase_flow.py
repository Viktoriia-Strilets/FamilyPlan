
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx


USER_URL = "http://localhost:8001"
BUDGET_URL = "http://localhost:8002"
SHOPPING_URL = "http://localhost:8003"

TIMEOUT = 30
POLL_INTERVAL = 1
PASSWORD = "TestPassword123!"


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
    containers = {
        "budget": ("budget_db", "budget_db"),
        "shopping": ("shopping_db", "shopping_db"),
    }

    container, database = containers[service]

    result = subprocess.run(
        [
            "docker", "exec", container,
            "psql", "-U", "postgres",
            "-d", database,
            "-t", "-A", "-c", sql,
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


def test_planned_expense_becomes_actual_purchase():
    unique = uuid.uuid4().hex[:10]

    email = f"planned_test_{unique}@example.com"
    username = f"planned_test_{unique}"

    family_id = None
    token = None

    try:
        print("\n=== 1. Register test user and family ===")

        registration = api_request(
            "POST",
            f"{USER_URL}/users/register",
            json={
                "username": username,
                "email": email,
                "password": PASSWORD,
                "family_name": f"Planned Test {unique}",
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

        family_id = int(me["family_id"])
        user_id = int(me["id"])

        print("Family ID:", family_id)
        print("User ID:", user_id)

        print("\n=== 3. Create budget ===")

        now = datetime.now(timezone.utc)

        budget = api_request(
            "POST",
            f"{BUDGET_URL}/budgets",
            token=token,
            json={
                "total_planned_budget": 5000,
                "currency": "UAH",
                "start_date": now.isoformat(),
                "end_date": (
                    now + timedelta(days=30)
                ).isoformat(),
            },
        )

        print("Budget:", budget)

        print("\n=== 4. Create planned expense ===")

        planned_amount = 250.00
        actual_amount = 230.50
        title = f"Planned purchase {unique}"
        category = "Integration test"

        planned_expense = api_request(
            "POST",
            f"{BUDGET_URL}/budgets/expenses",
            token=token,
            json={
                "title": title,
                "amount": planned_amount,
                "category": category,
                "is_planned": 1,
                "date": now.isoformat(),
            },
        )

        expense_id = int(planned_expense["id"])

        print("Planned expense:", planned_expense)
        print("Expense ID:", expense_id)

        assert int(planned_expense["is_planned"]) == 1

        print("\n=== 5. Wait for Shopping projection ===")

        wait_until(
            lambda: int(
                db_query(
                    "shopping",
                    f"""
                    SELECT COUNT(*)
                    FROM shopping_items
                    WHERE family_id = {family_id}
                      AND source_expense_id = {expense_id};
                    """,
                )
            ) == 1,
            "Shopping received budget.plan.created",
        )

        item_data = db_query(
            "shopping",
            f"""
            SELECT id, name, estimated_price, source_expense_id
            FROM shopping_items
            WHERE family_id = {family_id}
              AND source_expense_id = {expense_id};
            """,
        )

        print("Shopping item:", item_data)

        fields = item_data.split("|")

        purchase_id = int(fields[0])

        assert fields[1] == title
        assert float(fields[2]) == planned_amount
        assert int(fields[3]) == expense_id

        print("[OK] Shopping item is linked to planned expense")

        print("\n=== 6. Purchase the planned item ===")

        purchased_item = api_request(
            "PATCH",
            f"{SHOPPING_URL}/items/{purchase_id}/buy",
            token=token,
            json={
                "actual_price": actual_amount,
            },
        )

        print("Purchased item:", purchased_item)

        assert purchased_item["is_purchased"] is True
        assert float(purchased_item["actual_price"]) == actual_amount
        assert int(purchased_item["source_expense_id"]) == expense_id

        print("\n=== 7. Wait for Budget update ===")

        wait_until(
            lambda: int(
                db_query(
                    "budget",
                    f"""
                    SELECT COUNT(*)
                    FROM expenses
                    WHERE id = {expense_id}
                      AND source_purchase_id = {purchase_id}
                      AND is_planned = 0
                      AND amount = {actual_amount};
                    """,
                )
            ) == 1,
            "Budget updated the original planned expense",
        )

        print("\n=== 8. Verify original expense was updated ===")

        expense_data = db_query(
            "budget",
            f"""
            SELECT
                id,
                amount,
                title,
                category,
                is_planned,
                user_id,
                source_purchase_id
            FROM expenses
            WHERE id = {expense_id};
            """,
        )

        print("Updated expense:", expense_data)

        fields = expense_data.split("|")

        assert int(fields[0]) == expense_id
        assert float(fields[1]) == actual_amount
        assert fields[2] == title
        assert fields[3] == category
        assert fields[4] == "0"
        assert int(fields[5]) == user_id
        assert int(fields[6]) == purchase_id

        print("[OK] Original expense ID was preserved")
        print("[OK] Expense amount changed to actual price")
        print("[OK] Expense is now marked as actual")
        print("[OK] Purchase is linked to the original expense")

        print("\n=== 9. Verify no duplicate expenses ===")

        expense_count = int(
            db_query(
                "budget",
                f"""
                SELECT COUNT(*)
                FROM expenses
                WHERE budget_id = {budget["id"]}
                  AND title = '{title}';
                """,
            )
        )

        assert expense_count == 1

        print("[OK] Exactly one expense exists")

        print("\n=== PLANNED PURCHASE FLOW TEST PASSED ===")

    finally:
        print("\n=== Cleanup test family ===")

        if family_id is not None and token is not None:
            try:
                api_request(
                    "DELETE",
                    f"{USER_URL}/families/{family_id}",
                    token=token,
                )

                print("[OK] Test family deletion requested")

            except Exception as error:
                print(
                    f"[WARNING] Could not clean up "
                    f"test family {family_id}: {error}"
                )
