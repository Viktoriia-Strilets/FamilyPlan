
import base64
import json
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
        "analytics": ("analytics_db", "analytics_db"),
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


def replay_analytics_event(event):
    encoded = base64.b64encode(
        json.dumps(event).encode("utf-8")
    ).decode("ascii")

    script = (
        "import base64; "
        "from app.messaging.consumer import process_event_message; "
        f"event = base64.b64decode('{encoded}'); "
        "result = process_event_message(event); "
        "print(result); "
        "assert result is True"
    )

    result = subprocess.run(
        [
            "docker", "exec",
            "analytics_service",
            "python", "-c", script,
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    assert "True" in result.stdout, result.stdout

    print("[OK] Analytics event processed successfully")


def test_planned_purchase_updates_analytics():
    unique = uuid.uuid4().hex[:10]

    email = f"analytics_test_{unique}@example.com"
    username = f"analytics_test_{unique}"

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
                "family_name": f"Analytics Test {unique}",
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

        print("Family ID:", family_id)

        print("\n=== 3. Create budget ===")

        now = datetime.now(timezone.utc)
        period = now.strftime("%Y-%m")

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

        print("Budget ID:", budget["id"])

        print("\n=== 4. Create planned expense ===")

        title = f"Analytics purchase {unique}"
        category = "Analytics integration"
        planned_amount = 250.00
        actual_amount = 230.50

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

        print("Expense ID:", expense_id)

        print("\n=== 5. Verify planned expense is not in Analytics ===")

        wait_until(
            lambda: int(
                db_query(
                    "analytics",
                    f"""
                    SELECT COUNT(*)
                    FROM expense_facts
                    WHERE family_id = {family_id}
                      AND expense_id = {expense_id};
                    """,
                )
            ) == 0,
            "Planned expense is excluded from Analytics",
        )

        print("\n=== 6. Wait for Shopping projection ===")

        wait_until(
            lambda: int(
                subprocess.run(
                    [
                        "docker", "exec", "shopping_db",
                        "psql", "-U", "postgres",
                        "-d", "shopping_db",
                        "-t", "-A", "-c",
                        f"""
                        SELECT COUNT(*)
                        FROM shopping_items
                        WHERE family_id = {family_id}
                          AND source_expense_id = {expense_id};
                        """,
                    ],
                    capture_output=True,
                    text=True,
                    check=True,
                ).stdout.strip()
            ) == 1,
            "Shopping received the planned expense",
        )

        item_result = subprocess.run(
            [
                "docker", "exec", "shopping_db",
                "psql", "-U", "postgres",
                "-d", "shopping_db",
                "-t", "-A", "-c",
                f"""
                SELECT id
                FROM shopping_items
                WHERE family_id = {family_id}
                  AND source_expense_id = {expense_id};
                """,
            ],
            capture_output=True,
            text=True,
            check=True,
        )

        purchase_id = int(item_result.stdout.strip())

        print("Shopping item ID:", purchase_id)

        print("\n=== 7. Purchase the planned item ===")

        purchased_item = api_request(
            "PATCH",
            f"{SHOPPING_URL}/items/{purchase_id}/buy",
            token=token,
            json={
                "actual_price": actual_amount,
            },
        )

        assert purchased_item["is_purchased"] is True

        print("Actual price:", purchased_item["actual_price"])

        print("\n=== 8. Wait for Analytics event ===")

        wait_until(
            lambda: int(
                db_query(
                    "analytics",
                    f"""
                    SELECT COUNT(*)
                    FROM expense_facts
                    WHERE family_id = {family_id}
                      AND expense_id = {expense_id}
                      AND amount = {actual_amount}
                      AND is_planned = 0;
                    """,
                )
            ) == 1,
            "Analytics received budget.expense.created",
        )

        print("\n=== 9. Verify expense fact ===")

        fact = db_query(
            "analytics",
            f"""
            SELECT amount, is_planned, period, category
            FROM expense_facts
            WHERE family_id = {family_id}
              AND expense_id = {expense_id};
            """,
        )

        print("Expense fact:", fact)

        fields = fact.split("|")

        assert float(fields[0]) == actual_amount
        assert fields[1] == "0"
        assert fields[2] == period
        assert fields[3] == category

        print("[OK] Correct amount")
        print("[OK] Expense is actual")
        print("[OK] Correct reporting period")
        print("[OK] Correct category")

        print("\n=== 10. Verify category statistics ===")

        category_data = db_query(
            "analytics",
            f"""
            SELECT total_amount
            FROM category_statistics
            WHERE family_id = {family_id}
              AND period = '{period}'
              AND category = '{category}';
            """,
        )

        print("Category total:", category_data)

        assert float(category_data) == actual_amount

        print("[OK] Category statistics are correct")

        print("\n=== 11. Verify monthly report ===")

        report_data = db_query(
            "analytics",
            f"""
            SELECT total_spent
            FROM expense_reports
            WHERE family_id = {family_id}
              AND period = '{period}';
            """,
        )

        print("Monthly total:", report_data)

        assert float(report_data) == actual_amount

        print("[OK] Monthly report is correct")

        print("\n=== 12. Replay the same event ===")

        event = {
            "event_id": str(uuid.uuid4()),
            "event_type": "budget.expense.created",
            "occurred_at": datetime.now(
                timezone.utc
            ).isoformat(),
            "data": {
                "expense_id": expense_id,
                "family_id": family_id,
                "title": title,
                "category": category,
                "amount": actual_amount,
                "is_planned": 0,
                "date": purchased_item["purchased_at"],
            },
        }

        replay_analytics_event(event)
        replay_analytics_event(event)

        print("\n=== 13. Replay with a new event_id ===")

        duplicate_event = dict(event)
        duplicate_event["event_id"] = str(uuid.uuid4())

        replay_analytics_event(duplicate_event)

        print("\n=== 14. Verify no duplicates or inflated totals ===")

        fact_count = int(
            db_query(
                "analytics",
                f"""
                SELECT COUNT(*)
                FROM expense_facts
                WHERE family_id = {family_id}
                  AND expense_id = {expense_id};
                """,
            )
        )

        assert fact_count == 1

        category_total = float(
            db_query(
                "analytics",
                f"""
                SELECT total_amount
                FROM category_statistics
                WHERE family_id = {family_id}
                  AND period = '{period}'
                  AND category = '{category}';
                """,
            )
        )

        report_total = float(
            db_query(
                "analytics",
                f"""
                SELECT total_spent
                FROM expense_reports
                WHERE family_id = {family_id}
                  AND period = '{period}';
                """,
            )
        )

        assert category_total == actual_amount
        assert report_total == actual_amount

        print("[OK] Exactly one expense fact")
        print("[OK] Category total was not doubled")
        print("[OK] Monthly report was not doubled")

        print("\n=== ANALYTICS INTEGRATION TEST PASSED ===")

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
