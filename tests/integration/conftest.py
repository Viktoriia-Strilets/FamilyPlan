
import subprocess
import time
import uuid
from datetime import datetime, timedelta, timezone

import httpx
import pytest


USER_URL = "http://localhost:8001"
BUDGET_URL = "http://localhost:8002"
SHOPPING_URL = "http://localhost:8003"

PASSWORD = "TestPassword123!"
TIMEOUT = 45
POLL_INTERVAL = 1

DB_CONFIG = {
    "budget": ("budget_db", "budget_db"),
    "shopping": ("shopping_db", "shopping_db"),
    "analytics": ("analytics_db", "analytics_db"),
}


def api_request(method, url, *, token=None, json=None):
    headers = {}

    if token:
        headers["Authorization"] = f"Bearer {token}"

    response = httpx.request(
        method,
        url,
        headers=headers,
        json=json,
        timeout=20,
    )

    assert response.is_success, (
        f"{method} {url}: "
        f"HTTP {response.status_code}: {response.text}"
    )

    return response.json() if response.content else None


def db_query(service, sql):
    container, database = DB_CONFIG[service]

    result = subprocess.run(
        [
            "docker", "exec",
            container,
            "psql",
            "-U", "postgres",
            "-d", database,
            "-t", "-A",
            "-c", sql,
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    return result.stdout.strip()


def db_int(service, sql):
    return int(db_query(service, sql) or 0)


def wait_until(check, description, timeout=TIMEOUT):
    deadline = time.monotonic() + timeout
    last_error = None

    while time.monotonic() < deadline:
        try:
            if check():
                print(f"[OK] {description}")
                return
        except Exception as error:
            last_error = error

        time.sleep(POLL_INTERVAL)

    raise AssertionError(
        f"Timeout waiting for: {description}. "
        f"Last error: {last_error}"
    )


def create_budget(token):
    now = datetime.now(timezone.utc)

    return api_request(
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
                now + timedelta(days=60)
            ).isoformat(),
        },
    )


def create_expense(
    token,
    *,
    title,
    amount,
    category,
    is_planned=0,
    entry_type="expense",
    quantity=1,
):
    return api_request(
        "POST",
        f"{BUDGET_URL}/budgets/expenses",
        token=token,
        json={
            "title": title,
            "amount": amount,
            "category": category,
            "is_planned": is_planned,
            "entry_type": entry_type,
            "quantity": quantity,
            "date": datetime.now(
                timezone.utc
            ).isoformat(),
        },
    )


def delete_family_and_wait(family):
    family_id = family["family_id"]
    token = family["token"]

    if family.get("deleted"):
        return

    api_request(
        "DELETE",
        f"{USER_URL}/families/{family_id}",
        token=token,
    )

    wait_until(
        lambda: (
            db_int(
                "budget",
                f"""
                SELECT COUNT(*)
                FROM family_budgets
                WHERE family_id = {family_id};
                """,
            ) == 0
            and db_int(
                "shopping",
                f"""
                SELECT COUNT(*)
                FROM shopping_items
                WHERE family_id = {family_id};
                """,
            ) == 0
            and db_int(
                "analytics",
                f"""
                SELECT COUNT(*)
                FROM expense_facts
                WHERE family_id = {family_id};
                """,
            ) == 0
        ),
        f"Family {family_id} cleanup",
    )

    family["deleted"] = True


@pytest.fixture
def family():
    unique = uuid.uuid4().hex[:12]
    username = f"it_{unique}"
    email = f"{username}@example.com"

    api_request(
        "POST",
        f"{USER_URL}/users/register",
        json={
            "username": username,
            "email": email,
            "password": PASSWORD,
            "family_name": f"Integration {unique}",
            "create_family": True,
        },
    )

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

    result = {
        "unique": unique,
        "username": username,
        "email": email,
        "token": token,
        "user_id": int(me["id"]),
        "family_id": int(me["family_id"]),
        "deleted": False,
    }

    yield result

    try:
        delete_family_and_wait(result)
    except Exception as error:
        print(f"[WARNING] Cleanup failed: {error}")
