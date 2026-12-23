
from conftest import (
    SHOPPING_URL,
    USER_URL,
    api_request,
    create_budget,
    create_expense,
    db_int,
    family,
    wait_until,
)


def test_family_deleted_event(family):
    token = family["token"]
    family_id = family["family_id"]
    unique = family["unique"]

    create_budget(token)

    expense = create_expense(
        token,
        title=f"Family expense {unique}",
        amount=123.45,
        category="Family deletion",
    )

    expense_id = int(expense["id"])

    item = api_request(
        "POST",
        f"{SHOPPING_URL}/items",
        token=token,
        json={
            "name": f"Family item {unique}",
            "quantity": 2,
            "category": "Family deletion",
            "estimated_price": 250.00,
        },
    )

    item_id = int(item["id"])

    # 1. Wait for Analytics data before deletion.
    wait_until(
        lambda: db_int(
            "analytics",
            f"""
            SELECT COUNT(*)
            FROM expense_facts
            WHERE family_id = {family_id}
              AND expense_id = {expense_id};
            """,
        ) == 1,
        "Analytics data exists before family deletion",
    )

    assert db_int(
        "shopping",
        f"""
        SELECT COUNT(*)
        FROM shopping_items
        WHERE family_id = {family_id}
          AND id = {item_id};
        """,
    ) == 1

    # 2. Delete family via User API.
    api_request(
        "DELETE",
        f"{USER_URL}/families/{family_id}",
        token=token,
    )

    family["deleted"] = True

    # 3. Wait for Budget cleanup.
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
                "budget",
                f"""
                SELECT COUNT(*)
                FROM expenses
                WHERE id = {expense_id};
                """,
            ) == 0
        ),
        "Budget family data deleted",
    )

    # 4. Wait for Shopping cleanup.
    wait_until(
        lambda: db_int(
            "shopping",
            f"""
            SELECT COUNT(*)
            FROM shopping_items
            WHERE family_id = {family_id};
            """,
        ) == 0,
        "Shopping family data deleted",
    )

    # 5. Wait for Analytics cleanup.
    for table in (
        "expense_facts",
        "category_statistics",
        "expense_reports",
    ):
        wait_until(
            lambda table=table: db_int(
                "analytics",
                f"""
                SELECT COUNT(*)
                FROM "{table}"
                WHERE family_id = {family_id};
                """,
            ) == 0,
            f"Analytics {table} deleted",
        )
