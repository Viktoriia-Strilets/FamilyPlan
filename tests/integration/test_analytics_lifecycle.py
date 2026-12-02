
import base64
import json
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx


USER_URL = "http://localhost:8001"
BUDGET_URL = "http://localhost:8002"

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

    return response.json() if response.content else None


def db_query(sql):
    result = subprocess.run(
        [
            "docker", "exec", "analytics_db",
            "psql", "-U", "postgres",
            "-d", "analytics_db",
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

    raise AssertionError(f"Timeout waiting for: {description}")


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
    print("[OK] Analytics event processed")


def fact_count(family_id, expense_id):
    return int(db_query(
        f"""
        SELECT COUNT(*)
        FROM expense_facts
        WHERE family_id = {family_id}
          AND expense_id = {expense_id};
        """
    ))


def report_total(family_id, period):
    value = db_query(
        f"""
        SELECT total_spent
        FROM expense_reports
        WHERE family_id = {family_id}
          AND period = '{period}';
        """
    )

    return None if not value else float(value)


def category_total(family_id, period, category):
    value = db_query(
        f"""
        SELECT total_amount
        FROM category_statistics
        WHERE family_id = {family_id}
          AND period = '{period}'
          AND category = '{category}';
        """
    )

    return None if not value else float(value)


def test_analytics_expense_lifecycle():
    unique = uuid.uuid4().hex[:10]

    username = f"analytics_lifecycle_{unique}"
    email = f"{username}@example.com"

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
                "family_name": f"Lifecycle Test {unique}",
                "create_family": True,
            },
        )

        print("User ID:", registration["id"])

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

        current_period = now.strftime("%Y-%m")

        next_month = (
            now.replace(day=28) + timedelta(days=4)
        ).replace(day=1)

        next_month_date = next_month.replace(
            day=10,
            hour=12,
            minute=0,
            second=0,
            microsecond=0,
        )

        next_period = next_month_date.strftime("%Y-%m")

        budget = api_request(
            "POST",
            f"{BUDGET_URL}/budgets",
            token=token,
            json={
                "total_planned_budget": 10000,
                "currency": "UAH",
                "start_date": (
                    now - timedelta(days=2)
                ).isoformat(),
                "end_date": (
                    now + timedelta(days=45)
                ).isoformat(),
            },
        )

        print("Budget ID:", budget["id"])
        print("Current period:", current_period)
        print("Next period:", next_period)

        print("\n=== 4. Create two actual expenses ===")

        original_category = "Lifecycle Original"
        updated_category = "Lifecycle Updated"
        control_category = "Lifecycle Control"

        original_amount = 100.00
        control_amount = 40.00
        updated_amount = 125.00

        target = api_request(
            "POST",
            f"{BUDGET_URL}/budgets/expenses",
            token=token,
            json={
                "title": f"Lifecycle target {unique}",
                "amount": original_amount,
                "category": original_category,
                "is_planned": 0,
                "date": now.isoformat(),
            },
        )

        target_id = int(target["id"])

        control = api_request(
            "POST",
            f"{BUDGET_URL}/budgets/expenses",
            token=token,
            json={
                "title": f"Lifecycle control {unique}",
                "amount": control_amount,
                "category": control_category,
                "is_planned": 0,
                "date": now.isoformat(),
            },
        )

        control_id = int(control["id"])

        print("Target expense ID:", target_id)
        print("Control expense ID:", control_id)

        print("\n=== 5. Verify initial Analytics aggregation ===")

        wait_until(
            lambda: (
                fact_count(family_id, target_id) == 1
                and fact_count(family_id, control_id) == 1
                and report_total(family_id, current_period)
                == original_amount + control_amount
            ),
            "Both expenses received by Analytics",
        )

        assert category_total(
            family_id,
            current_period,
            original_category,
        ) == original_amount

        assert category_total(
            family_id,
            current_period,
            control_category,
        ) == control_amount

        print("[OK] Initial category statistics")
        print("[OK] Initial monthly report: 140.00")

        print("\n=== 6. Verify direct editing is rejected ===")

        update_response = httpx.put(
            f"{BUDGET_URL}/budgets/expenses/{target_id}",
            headers={
                "Authorization": f"Bearer {token}",
            },
            json={
                "title": f"Updated lifecycle target {unique}",
                "amount": updated_amount,
                "category": updated_category,
                "is_planned": 0,
                "date": next_month_date.isoformat(),
            },
            timeout=15,
        )

        assert update_response.status_code == 409, (
            f"Expected 409, got "
            f"{update_response.status_code}: "
            f"{update_response.text}"
        )

        print("[OK] Budget correctly rejects direct editing of actual expense")

        assert fact_count(family_id, target_id) == 1

        print("\n=== 7. Simulate budget.expense.updated ===")

        update_event = {
            "event_id": str(uuid.uuid4()),
            "event_type": "budget.expense.updated",
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            "data": {
                "expense_id": target_id,
                "family_id": family_id,
                "title": f"Updated lifecycle target {unique}",
                "amount": updated_amount,
                "category": updated_category,
                "is_planned": 0,
                "date": next_month_date.isoformat(),
            },
        }

        replay_analytics_event(update_event)

        print("\n=== 8. Verify updated expense fact ===")

        wait_until(
            lambda: (
                db_query(
                    f"""
                    SELECT COUNT(*)
                    FROM expense_facts
                    WHERE family_id = {family_id}
                      AND expense_id = {target_id}
                      AND amount = {updated_amount}
                      AND category = '{updated_category}'
                      AND period = '{next_period}'
                      AND is_planned = 0;
                    """
                ) == "1"
            ),
            "Analytics updated amount, category and period",
        )

        old_period_target = db_query(
            f"""
            SELECT COUNT(*)
            FROM expense_facts
            WHERE family_id = {family_id}
              AND expense_id = {target_id}
              AND period = '{current_period}';
            """
        )

        assert old_period_target == "0"

        print("[OK] Expense moved to the new reporting period")
        print("[OK] Old period no longer contains target expense")

        print("\n=== 9. Verify old period aggregation ===")

        wait_until(
            lambda: report_total(
                family_id,
                current_period,
            ) == control_amount,
            "Old monthly report recalculated",
        )

        assert category_total(
            family_id,
            current_period,
            original_category,
        ) is None

        assert category_total(
            family_id,
            current_period,
            control_category,
        ) == control_amount

        print("[OK] Old category removed")
        print("[OK] Control expense preserved")
        print("[OK] Old monthly total is 40.00")

        print("\n=== 10. Verify new period aggregation ===")

        wait_until(
            lambda: (
                report_total(family_id, next_period)
                == updated_amount
                and category_total(
                    family_id,
                    next_period,
                    updated_category,
                ) == updated_amount
            ),
            "New monthly report and category statistics recalculated",
        )

        print("[OK] New category total is 125.00")
        print("[OK] New monthly total is 125.00")

        print("\n=== 11. Delete actual expense through Budget API ===")

        delete_result = api_request(
            "DELETE",
            f"{BUDGET_URL}/budgets/expenses/{target_id}",
            token=token,
        )

        print("Delete response:", delete_result)

        print("\n=== 12. Wait for Analytics deletion ===")

        wait_until(
            lambda: fact_count(family_id, target_id) == 0,
            "Analytics deleted the expense fact",
        )

        print("\n=== 13. Verify statistics after deletion ===")

        wait_until(
            lambda: (
                report_total(family_id, next_period) is None
                and category_total(
                    family_id,
                    next_period,
                    updated_category,
                ) is None
            ),
            "Empty new period report and category statistics removed",
        )

        assert fact_count(family_id, control_id) == 1

        assert report_total(
            family_id,
            current_period,
        ) == control_amount

        assert category_total(
            family_id,
            current_period,
            control_category,
        ) == control_amount

        print("[OK] Deleted expense is absent from Analytics")
        print("[OK] Empty monthly report removed")
        print("[OK] Empty category statistics removed")
        print("[OK] Unrelated expense preserved")
        print("[OK] Remaining monthly total is 40.00")

        print("\n=== ANALYTICS LIFECYCLE TEST PASSED ===")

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
