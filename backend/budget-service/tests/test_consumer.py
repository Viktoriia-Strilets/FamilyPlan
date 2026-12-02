import json

def test_shopping_purchase_deleted_removes_budget_expense(
    db_session, monkeypatch
):
    from datetime import datetime
    from app import models
    from app.messaging import consumer

    budget = models.FamilyBudgetModel(
        family_id=77,
        total_planned_budget=1000,
        currency="UAH",
        start_date=datetime(2026, 1, 1),
        end_date=datetime(2026, 12, 31),
    )
    db_session.add(budget)
    db_session.commit()
    db_session.refresh(budget)

    expense = models.ExpenseModel(
        budget_id=budget.id,
        user_id=9,
        title="Milk",
        amount=45.50,
        category="Groceries",
        entry_type="purchase",
        quantity=1,
        is_planned=0,
        date=datetime(2026, 6, 10),
        shopping_item_id=501,
        source_purchase_id=501,
    )
    db_session.add(expense)
    db_session.commit()
    expense_id = expense.id

    published = []

    monkeypatch.setattr(
        consumer,
        "SessionLocal",
        lambda: db_session,
    )
    monkeypatch.setattr(
        consumer,
        "publish_expense_deleted",
        lambda expense_id, family_id: published.append(
            (expense_id, family_id)
        ) or True,
    )

    event = {
        "event_id": "purchase-delete-1",
        "event_type": "shopping.purchase.deleted",
        "data": {
            "purchase_id": 501,
            "family_id": 77,
        },
    }

    body = json.dumps(event).encode()

    assert consumer.process_purchase_event(body) is True

    assert db_session.query(models.ExpenseModel).filter_by(
        id=expense_id
    ).first() is None

    assert published == [(expense_id, 77)]

    # Повторна доставка не повинна повторно видаляти витрату.
    assert consumer.process_purchase_event(body) is True
    assert published == [(expense_id, 77)]