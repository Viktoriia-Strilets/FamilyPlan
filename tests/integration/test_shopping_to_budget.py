
from conftest import (
    SHOPPING_URL,
    api_request,
    create_budget,
    db_int,
    db_query,
    family,
    wait_until,
)


def test_shopping_purchase_creates_budget_expense(family):
    token = family["token"]
    family_id = family["family_id"]
    unique = family["unique"]

    create_budget(token)

    title = f"Shopping purchase {unique}"
    category = "Shopping integration"

    # 1. Create Shopping item.
    item = api_request(
        "POST",
        f"{SHOPPING_URL}/items",
        token=token,
        json={
            "name": title,
            "quantity": 1,
            "category": category,
            "estimated_price": 250.00,
        },
    )

    item_id = int(item["id"])

    # 2. Purchase it.
    purchased = api_request(
        "PATCH",
        f"{SHOPPING_URL}/items/{item_id}/buy",
        token=token,
        json={
            "actual_price": 230.50,
        },
    )

    assert purchased["is_purchased"] is True

    # 3. Wait for Budget.
    wait_until(
        lambda: db_int(
            "budget",
            f"""
            SELECT COUNT(*)
            FROM expenses
            WHERE source_purchase_id = {item_id}
              AND is_planned = 0
              AND amount = 230.50
              AND title = '{title}';
            """,
        ) == 1,
        "Budget expense created",
    )

    expense = db_query(
        "budget",
        f"""
        SELECT id, amount, category
        FROM expenses
        WHERE source_purchase_id = {item_id};
        """,
    ).split("|")

    expense_id = int(expense[0])

    assert float(expense[1]) == 230.50
    assert expense[2] == category

    # 4. Wait for Analytics.
    wait_until(
        lambda: db_int(
            "analytics",
            f"""
            SELECT COUNT(*)
            FROM expense_facts
            WHERE family_id = {family_id}
              AND expense_id = {expense_id}
              AND amount = 230.50
              AND is_planned = 0;
            """,
        ) == 1,
        "Analytics expense created",
    )
