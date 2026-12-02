import json

from app import models
from app.messaging import consumer


def _event(event_id, event_type, data):
    return {
        "event_id": event_id,
        "event_type": event_type,
        "data": data,
    }


def _purchase_data(expense_id=42, **overrides):
    data = {
        "expense_id": expense_id,
        "family_id": 7,
        "user_id": 3,
        "username": "Family Member",
        "email": "member@example.com",
        "title": "Bread",
        "amount": 30.0,
        "category": "Food",
        "entry_type": "purchase",
        "is_planned": 1,
        "quantity": 2,
        "date": "2026-06-15T09:00:00",
    }
    data.update(overrides)
    return data


def test_budget_plan_created_does_not_create_shopping_item(
    db,
    monkeypatch,
):
    monkeypatch.setattr(consumer, "SessionLocal", lambda: db)

    event = _event(
        "budget-plan-event-1",
        "budget.plan.created",
        _purchase_data(),
    )

    result = consumer.process_budget_event(
        json.dumps(event).encode()
    )

    assert result is True

    assert db.query(models.ShoppingItemModel).filter_by(
        source_expense_id=42
    ).count() == 0


def test_explicit_budget_command_creates_shopping_item(
    db,
    monkeypatch,
):
    monkeypatch.setattr(consumer, "SessionLocal", lambda: db)

    confirmations = []

    def fake_confirmation(item):
        confirmations.append(item.id)
        return True

    monkeypatch.setattr(
        consumer.publisher,
        "publish_item_added_from_budget",
        fake_confirmation,
    )

    event = _event(
        "budget-add-purchase-1",
        "budget.purchase.add_to_shopping",
        _purchase_data(),
    )

    result = consumer.process_budget_event(
        json.dumps(event).encode()
    )

    assert result is True

    item = db.query(models.ShoppingItemModel).filter_by(
        source_expense_id=42
    ).one()

    assert item.family_id == 7
    assert item.name == "Bread"
    assert item.quantity == 2
    assert float(item.estimated_price) == 30.0
    assert len(confirmations) == 1
    assert confirmations[0] == item.id


def test_budget_command_is_idempotent_and_reconfirms(
    db,
    monkeypatch,
):
    monkeypatch.setattr(consumer, "SessionLocal", lambda: db)

    confirmations = []

    def fake_confirmation(item):
        confirmations.append(item.id)
        return True

    monkeypatch.setattr(
        consumer.publisher,
        "publish_item_added_from_budget",
        fake_confirmation,
    )

    event = _event(
        "budget-add-purchase-2",
        "budget.purchase.add_to_shopping",
        _purchase_data(expense_id=43, title="Eggs", amount=80.0),
    )

    body = json.dumps(event).encode()

    assert consumer.process_budget_event(body) is True
    assert consumer.process_budget_event(body) is True

    items = db.query(models.ShoppingItemModel).filter_by(
        source_expense_id=43
    ).all()

    assert len(items) == 1

    # Підтвердження надсилається повторно при повторній доставці.
    assert len(confirmations) == 2
    assert confirmations[0] == confirmations[1] == items[0].id


def test_non_purchase_command_does_not_create_item(
    db,
    monkeypatch,
):
    monkeypatch.setattr(consumer, "SessionLocal", lambda: db)

    event = _event(
        "budget-add-expense-1",
        "budget.purchase.add_to_shopping",
        _purchase_data(
            expense_id=44,
            entry_type="expense",
        ),
    )

    assert consumer.process_budget_event(
        json.dumps(event).encode()
    ) is True

    assert db.query(models.ShoppingItemModel).filter_by(
        source_expense_id=44
    ).count() == 0