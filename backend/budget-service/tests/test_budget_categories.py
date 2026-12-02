
def test_new_budget_has_full_other_category(
    create_budget,
    auth_headers
):
    headers = auth_headers(
        "head@example.com",
        family_id=101,
        role="head"
    )

    budget = create_budget(headers, amount=20000)

    categories = {
        item["category"]: item
        for item in budget["category_budgets"]
    }

    assert categories["Інше"]["planned_amount"] == 20000
    assert categories["Інше"]["spent"] == 0


def test_update_category_limits_calculates_other(
    client,
    create_budget,
    auth_headers
):
    headers = auth_headers(
        "head@example.com",
        family_id=102,
        role="head"
    )

    budget = create_budget(headers, amount=20000)

    response = client.put(
        f"/budgets/{budget['id']}/categories",
        json={
            "categories": [
                {
                    "category": "Продукти",
                    "planned_amount": 5000
                },
                {
                    "category": "Комунальні послуги",
                    "planned_amount": 3000
                },
                {
                    "category": "Транспорт",
                    "planned_amount": 2000
                }
            ]
        },
        headers=headers
    )

    assert response.status_code == 200

    categories = {
        item["category"]: item
        for item in response.json()["category_budgets"]
    }

    assert categories["Продукти"]["planned_amount"] == 5000
    assert categories["Комунальні послуги"]["planned_amount"] == 3000
    assert categories["Транспорт"]["planned_amount"] == 2000
    assert categories["Інше"]["planned_amount"] == 10000


def test_category_limits_cannot_exceed_total_budget(
    client,
    create_budget,
    auth_headers
):
    headers = auth_headers(
        "head@example.com",
        family_id=103,
        role="head"
    )

    budget = create_budget(headers, amount=10000)

    response = client.put(
        f"/budgets/{budget['id']}/categories",
        json={
            "categories": [
                {
                    "category": "Продукти",
                    "planned_amount": 7000
                },
                {
                    "category": "Транспорт",
                    "planned_amount": 4000
                }
            ]
        },
        headers=headers
    )

    assert response.status_code == 400


def test_member_cannot_update_category_limits(
    client,
    create_budget,
    auth_headers
):
    head_headers = auth_headers(
        "head@example.com",
        family_id=104,
        role="head"
    )

    member_headers = auth_headers(
        "member@example.com",
        family_id=104,
        role="member"
    )

    budget = create_budget(head_headers, amount=10000)

    response = client.put(
        f"/budgets/{budget['id']}/categories",
        json={
            "categories": [
                {
                    "category": "Продукти",
                    "planned_amount": 5000
                }
            ]
        },
        headers=member_headers
    )

    assert response.status_code == 403


def test_actual_expenses_are_grouped_by_category(
    client,
    create_budget,
    create_expense,
    auth_headers
):
    headers = auth_headers(
        "head@example.com",
        family_id=105,
        role="head"
    )

    budget = create_budget(headers, amount=20000)

    create_expense(
        headers,
        title="Продукти",
        amount=1500,
        category="Продукти"
    )

    create_expense(
        headers,
        title="Старі покупки",
        amount=500,
        category="Покупки"
    )

    response = client.get(
        "/budgets",
        headers=headers
    )

    assert response.status_code == 200

    result = next(
        item for item in response.json()
        if item["id"] == budget["id"]
    )

    categories = {
        item["category"]: item
        for item in result["category_budgets"]
    }

    assert categories["Продукти"]["spent"] == 1500
    assert categories["Інше"]["spent"] == 500


def test_budget_cannot_be_reduced_below_allocated_limits(
    client,
    create_budget,
    auth_headers
):
    headers = auth_headers(
        "head@example.com",
        family_id=106,
        role="head"
    )

    budget = create_budget(headers, amount=20000)

    allocation_response = client.put(
        f"/budgets/{budget['id']}/categories",
        json={
            "categories": [
                {
                    "category": "Продукти",
                    "planned_amount": 8000
                },
                {
                    "category": "Транспорт",
                    "planned_amount": 5000
                }
            ]
        },
        headers=headers
    )

    assert allocation_response.status_code == 200

    response = client.put(
        f"/budgets/{budget['id']}",
        json={
            "total_planned_budget": 10000,
            "currency": "UAH",
            "start_date": "2026-06-01T00:00:00",
            "end_date": "2026-06-30T23:59:59"
        },
        headers=headers
    )

    assert response.status_code == 400
