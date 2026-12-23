
from datetime import datetime, timezone

from conftest import (
    BUDGET_URL,
    api_request,
    create_budget,
    create_expense,
    db_int,
    family,
    wait_until,
)


def test_analytics_expense_lifecycle(family):
    token = family["token"]
    family_id = family["family_id"]
    unique = family["unique"]

    now = datetime.now(timezone.utc)
    period = now.strftime("%Y-%m")

    create_budget(token)

    category = f"Analytics test {unique}"

    first = create_expense(
        token,
        title=f"First expense {unique}",
        amount=100.00,
        category=category,
    )

    second = create_expense(
        token,
        title=f"Second expense {unique}",
        amount=40.00,
        category=category,
    )

    first_id = int(first["id"])
    second_id = int(second["id"])

    # 1. Wait for both Analytics facts.
    wait_until(
        lambda: db_int(
            "analytics",
            f"""
            SELECT COUNT(*)
            FROM expense_facts
            WHERE family_id = {family_id}
              AND expense_id IN ({first_id}, {second_id});
            """,
        ) == 2,
        "Analytics received two actual expenses",
    )

    # 2. Verify total report.
    wait_until(
        lambda: db_int(
            "analytics",
            f"""
            SELECT COUNT(*)
            FROM expense_reports
            WHERE family_id = {family_id}
              AND period = '{period}'
              AND total_spent = 140.00;
            """,
        ) == 1,
        "Analytics monthly report calculated",
    )

    # 3. Delete first expense.
    api_request(
        "DELETE",
        f"{BUDGET_URL}/budgets/expenses/{first_id}",
        token=token,
    )

    wait_until(
        lambda: db_int(
            "analytics",
            f"""
            SELECT COUNT(*)
            FROM expense_facts
            WHERE family_id = {family_id}
              AND expense_id = {first_id};
            """,
        ) == 0,
        "Analytics processed expense.deleted",
    )

    # 4. Verify recalculated total.
    wait_until(
        lambda: db_int(
            "analytics",
            f"""
            SELECT COUNT(*)
            FROM expense_reports
            WHERE family_id = {family_id}
              AND period = '{period}'
              AND total_spent = 40.00;
            """,
        ) == 1,
        "Analytics recalculated monthly report",
    )

    # 5. Second expense must remain.
    assert db_int(
        "analytics",
        f"""
        SELECT COUNT(*)
        FROM expense_facts
        WHERE family_id = {family_id}
          AND expense_id = {second_id};
        """,
    ) == 1
