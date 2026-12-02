import json


def test_shopping_purchase_event_creates_budget_expense(db_session, monkeypatch):
    from app import models
    from app.messaging import consumer

    budget = models.FamilyBudgetModel(
        family_id=77,
        total_planned_budget=1000,
        currency="UAH",
        start_date=__import__("datetime").datetime(2026, 1, 1),
        end_date=__import__("datetime").datetime(2026, 12, 31),
    )
    db_session.add(budget)
    db_session.commit()
    db_session.refresh(budget)

    monkeypatch.setattr(consumer, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(consumer, "publish_expense_created", lambda *args: True)

    event = {
        "event_id": "purchase-event-1",
        "event_type": "shopping.purchase.completed",
        "data": {
            "purchase_id": 501,
            "source_expense_id": None,
            "family_id": 77,
            "user_id": 9,
            "username": "Test User",
            "email": "test@example.com",
            "title": "Milk",
            "amount": 45.50,
            "category": "Groceries",
            "date": "2026-06-10T12:00:00+00:00",
        },
    }
    body = json.dumps(event).encode()

    assert consumer.process_purchase_event(body) is True
    assert consumer.process_purchase_event(body) is True

    expenses = db_session.query(models.ExpenseModel).filter_by(source_purchase_id=501).all()
    assert len(expenses) == 1
    assert float(expenses[0].amount) == 45.50
    assert expenses[0].is_planned == 0
