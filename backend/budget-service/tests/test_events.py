
import pytest

from app import models
from app.messaging import consumer


@pytest.fixture
def published(monkeypatch):
    events = []

    monkeypatch.setattr(
        "app.messaging.publisher.publish_event",
        lambda routing_key, payload: events.append(
            (routing_key, payload)
        ),
    )

    return events


def test_creating_expense_publishes_event(
    client, create_budget, create_expense, auth_headers, published
):
    headers = auth_headers("mom@bud.com", 700, "head")
    create_budget(headers)

    expense = create_expense(
        headers, "Продукти", 500, is_planned=1
    )

    key, payload = published[-1]

    assert key == "budget.plan.created"
    assert payload["expense_id"] == expense["id"]
    assert payload["family_id"] == 700
    assert payload["amount"] == 500
    assert payload["email"] == "mom@bud.com"


def test_updating_plan_publishes_event(
    client, create_budget, create_expense, auth_headers, published
):
    headers = auth_headers("mom@bud.com", 701, "head")
    create_budget(headers)

    plan = create_expense(
        headers, "Телевізор", 8000, is_planned=1
    )

    response = client.put(
        f"/budgets/expenses/{plan['id']}",
        json={
            "title": "Телевізор",
            "amount": 9000,
            "category": "Техніка",
            "is_planned": 1,
            "date": "2026-06-16T12:00:00",
        },
        headers=headers,
    )

    assert response.status_code == 200

    key, payload = published[-1]

    assert key == "budget.plan.updated"
    assert payload["amount"] == 9000
    assert payload["expense_id"] == plan["id"]


def test_deleting_expense_publishes_event(
    client, create_budget, create_expense, auth_headers, published
):
    headers = auth_headers("mom@bud.com", 702, "head")
    create_budget(headers)

    expense = create_expense(
        headers, "Кава", 100, is_planned=0
    )

    response = client.delete(
        f"/budgets/expenses/{expense['id']}",
        headers=headers,
    )

    assert response.status_code == 200

    assert published[-1] == (
        "budget.expense.deleted",
        {
            "expense_id": expense["id"],
            "family_id": 702,
        },
    )


def test_deleting_budget_publishes_delete_for_each_expense(
    client, create_budget, create_expense, auth_headers, published
):
    headers = auth_headers("mom@bud.com", 703, "head")
    budget = create_budget(headers)

    first = create_expense(
        headers, "А", 10, is_planned=0
    )
    second = create_expense(
        headers, "Б", 20, is_planned=1
    )

    response = client.delete(
        f"/budgets/{budget['id']}",
        headers=headers,
    )

    assert response.status_code == 200

    deleted_actual = {
        payload["expense_id"]
        for key, payload in published
        if key == "budget.expense.deleted"
    }

    deleted_plans = {
        payload["expense_id"]
        for key, payload in published
        if key == "budget.plan.deleted"
    }

    assert deleted_actual == {first["id"]}
    assert deleted_plans == {second["id"]}


def test_family_deleted_removes_budget_data(
    client, db_session, create_budget, create_expense, auth_headers
):
    headers = auth_headers("mom@bud.com", 704, "head")

    create_budget(headers)
    create_expense(headers, "Кава", 100)

    consumer.delete_family_data(db_session, 704)

    assert (
        db_session.query(models.FamilyBudgetModel)
        .filter_by(family_id=704)
        .count()
        == 0
    )

    assert db_session.query(models.ExpenseModel).count() == 0
