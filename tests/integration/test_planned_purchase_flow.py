
from datetime import datetime, timezone

from conftest import (
    BUDGET_URL,
    SHOPPING_URL,
    api_request,
    create_budget,
    create_expense,
    db_int,
    db_query,
    wait_until,
)


def test_planned_purchase_becomes_actual(family):
    token = family["token"]
    family_id = family["family_id"]
    unique = family["unique"]

    now = datetime.now(timezone.utc)

    budget = create_budget(token)

    title = f"Planned purchase {unique}"
    category = "Integration test"

    planned_amount = 250.00
    actual_amount = 230.50

    # 1. Create planned expense.
    planned = create_expense(
        token,
        title=title,
        amount=planned_amount,
        category=category,
        is_planned=1,
        entry_type="purchase",
    )

    expense_id = int(planned["id"])

    assert int(planned["is_planned"]) == 1

    # budget.plan.created does not create a Shopping item.
    assert db_int(
        "shopping",
        f"""
        SELECT COUNT(*)
        FROM shopping_items
        WHERE family_id = {family_id}
          AND source_expense_id = {expense_id};
        """,
    ) == 0

    # 2. Explicitly add the planned purchase to Shopping.
    #
    # The endpoint must be checked against the current
    # expenses.py implementation before running.
    response = api_request(
        "POST",
        f"{BUDGET_URL}/budgets/expenses/"
        f"{expense_id}/add-to-shopping",
        token=token,
    )

    assert response is not None

    # 3. Wait for the Shopping projection.
    wait_until(
        lambda: db_int(
            "shopping",
            f"""
            SELECT COUNT(*)
            FROM shopping_items
            WHERE family_id = {family_id}
              AND source_expense_id = {expense_id};
            """,
        ) == 1,
        "Shopping item created",
    )

    item = db_query(
        "shopping",
        f"""
        SELECT id, name, estimated_price, source_expense_id
        FROM shopping_items
        WHERE family_id = {family_id}
          AND source_expense_id = {expense_id};
        """,
    ).split("|")

    shopping_item_id = int(item[0])

    assert item[1] == title
    assert float(item[2]) == planned_amount
    assert int(item[3]) == expense_id

    # 4. Wait for Budget confirmation.
    wait_until(
        lambda: db_int(
            "budget",
            f"""
            SELECT COUNT(*)
            FROM expenses
            WHERE id = {expense_id}
              AND shopping_item_id = {shopping_item_id};
            """,
        ) == 1,
        "Budget received Shopping item confirmation",
    )

    # 5. Buy the item.
    purchased = api_request(
        "PATCH",
        f"{SHOPPING_URL}/items/"
        f"{shopping_item_id}/buy",
        token=token,
        json={
            "actual_price": actual_amount,
        },
    )

    assert purchased["is_purchased"] is True
    assert float(purchased["actual_price"]) == actual_amount

    # 6. Wait for Budget update.
    wait_until(
        lambda: db_int(
            "budget",
            f"""
            SELECT COUNT(*)
            FROM expenses
            WHERE id = {expense_id}
              AND source_purchase_id = {shopping_item_id}
              AND is_planned = 0
              AND amount = {actual_amount};
            """,
        ) == 1,
        "Budget converted planned expense into actual",
    )

    # 7. Wait for Analytics.
    period = now.strftime("%Y-%m")

    wait_until(
        lambda: db_int(
            "analytics",
            f"""
            SELECT COUNT(*)
            FROM expense_facts
            WHERE family_id = {family_id}
              AND expense_id = {expense_id}
              AND amount = {actual_amount}
              AND is_planned = 0
              AND period = '{period}';
            """,
        ) == 1,
        "Analytics received actual expense",
    )

    # 8. Verify no duplicate expenses.
    assert db_int(
        "budget",
        f"""
        SELECT COUNT(*)
        FROM expenses
        WHERE budget_id = {int(budget["id"])}
          AND title = '{title}';
        """,
    ) == 1
