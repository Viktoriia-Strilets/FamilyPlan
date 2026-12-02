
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


def db_query(sql):
    result = subprocess.run(
        [
            "docker",
            "exec",
            "budget_db",
            "psql",
            "-U",
            "postgres",
            "-d",
            "budget_db",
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

    raise AssertionError(f"Timeout waiting for: {description}")


def replay_event_in_budget(event):
    """
    Передає тестову подію безпосередньо в обробник Budget Service.
    Це дозволяє перевірити ідемпотентність без повторної покупки через API.
    """
    encoded = base64.b64encode(
        json.dumps(event).encode("utf-8")
    ).decode("ascii")

    script = (
        "import base64; "
        "from app.messaging.consumer import process_purchase_event; "
        f"event = base64.b64decode('{encoded}'); "
        "result = process_purchase_event(event); "
        "print(result); "
        "assert result is True"
    )

    result = subprocess.run(
        [
            "docker",
            "exec",
            "budget_service",
            "python",
            "-c",
            script,
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    assert "True" in result.stdout, result.stdout
    print("[OK] Event processed successfully")


def test_shopping_purchase_creates_budget_expense():
    unique = uuid.uuid4().hex[:10]

    email = f"purchase_test_{unique}@example.com"
    username = f"purchase_test_{unique}"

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
                "invite_code": "",
                "family_name": f"Purchase Integration {unique}",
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

        now = datetime.now().astimezone()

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

        print("\n=== 4. Create shopping item ===")

        item = api_request(
            "POST",
            f"{SHOPPING_URL}/items",
            token=token,
            json={
                "name": f"Integration purchase {unique}",
                "quantity": 2,
                "category": "Integration test",
                "estimated_price": 250,
            },
        )

        purchase_id = int(item["id"])

        print("Shopping item:", item)
        print("Purchase ID:", purchase_id)

        print("\n=== 5. Mark item as purchased ===")

        actual_price = 230.50

        purchased_item = api_request(
            "PATCH",
            f"{SHOPPING_URL}/items/{purchase_id}/buy",
            token=token,
            json={
                "actual_price": actual_price,
            },
        )

        assert purchased_item["is_purchased"] is True
        assert float(purchased_item["actual_price"]) == actual_price

        print("Purchased item:", purchased_item)

        print("\n=== 6. Wait for Budget event ===")

        wait_until(
            lambda: int(
                db_query(
                    f"""
                    SELECT COUNT(*)
                    FROM expenses
                    WHERE source_purchase_id = {purchase_id};
                    """
                )
            ) == 1,
            "Budget received purchase event",
        )

        print("\n=== 7. Verify created expense ===")

        expense_data = db_query(
            f"""
            SELECT
                amount,
                title,
                category,
                is_planned,
                user_id
            FROM expenses
            WHERE source_purchase_id = {purchase_id};
            """
        )

        print("Expense data:", expense_data)

        fields = expense_data.split("|")

        assert float(fields[0]) == actual_price
        assert fields[1] == purchased_item["name"]
        assert fields[3] == "0"
        assert int(fields[4]) == user_id

        print("[OK] Expense amount is correct")
        print("[OK] Expense is marked as actual")
        print("[OK] Expense belongs to the correct user")

        print("\n=== 8. Prepare duplicate event ===")

        event = {
            "event_id": str(uuid.uuid4()),
            "event_type": "shopping.purchase.completed",
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "data": {
                "purchase_id": purchase_id,
                "source_expense_id": None,
                "family_id": family_id,
                "user_id": user_id,
                "username": username,
                "email": email,
                "title": purchased_item["name"],
                "amount": actual_price,
                "category": "Integration test",
                "date": purchased_item["purchased_at"],
            },
        }

        print("\n=== 9. Replay the same event ===")

        replay_event_in_budget(event)

        print("\n=== 10. Replay event with a new event_id ===")

        duplicate_event = dict(event)
        duplicate_event["event_id"] = str(uuid.uuid4())

        replay_event_in_budget(duplicate_event)

        print("\n=== 11. Verify no duplicate expenses ===")

        expense_count = int(
            db_query(
                f"""
                SELECT COUNT(*)
                FROM expenses
                WHERE source_purchase_id = {purchase_id};
                """
            )
        )

        assert expense_count == 1, (
            f"Expected 1 expense, got {expense_count}"
        )

        print("[OK] No duplicate expenses created")

        processed_count = int(
            db_query(
                f"""
                SELECT COUNT(*)
                FROM processed_events
                WHERE event_type = 'shopping.purchase.completed';
                """
            )
        )

        assert processed_count >= 1

        print("[OK] Processed events recorded")

        print("\n=== SHOPPING -> BUDGET INTEGRATION TEST PASSED ===")

    finally:
        if family_id is not None and token is not None:
            try:
                print("\n=== Cleanup test family ===")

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
