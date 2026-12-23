from app import models
from app.messaging import consumer


def _planned_event(expense_id=10, **overrides):
    event = {
        "expense_id": expense_id,
        "family_id": 1,
        "title": "Пральна машина",
        "amount": 15000,
        "category": "Техніка",
        "entry_type": "purchase",
        "is_planned": 1,
        "quantity": 1,
        "date": "2026-06-20T12:00:00",
        "username": "Мама",
        "email": "mom@example.com",
    }
    event.update(overrides)
    return event


def _items(db):
    return db.query(models.ShoppingItemModel).all()


def _add_item(db, monkeypatch, expense_id=10, **overrides):
    monkeypatch.setattr(
        consumer.publisher,
        "publish_item_added_from_budget",
        lambda item: True,
    )

    result = consumer.add_purchase_to_shopping(
        db,
        _planned_event(expense_id, **overrides),
    )

    assert result is True

    return db.query(models.ShoppingItemModel).filter_by(
        source_expense_id=expense_id
    ).one()


def test_purchase_is_added_only_by_explicit_command(db, monkeypatch):
    item = _add_item(db, monkeypatch)

    assert item.name == "Пральна машина"
    assert item.source_expense_id == 10
    assert float(item.estimated_price) == 15000
    assert item.quantity == 1
    assert item.created_by == "Мама"
    assert item.created_by_email == "mom@example.com"
    assert not item.is_purchased


def test_repeated_command_does_not_create_duplicate(db, monkeypatch):
    _add_item(db, monkeypatch)

    item = consumer.add_purchase_to_shopping(
        db,
        _planned_event(title="Пральна машина LG", amount=17000),
    )

    assert item is True

    items = _items(db)
    assert len(items) == 1
    assert items[0].name == "Пральна машина"


def test_sync_updated_plan_updates_existing_item(db, monkeypatch):
    _add_item(db, monkeypatch)

    consumer.sync_planned_expense(
        db,
        _planned_event(
            title="Пральна машина LG",
            amount=17000,
            quantity=2,
        ),
    )

    item = _items(db)[0]

    assert len(_items(db)) == 1
    assert item.name == "Пральна машина LG"
    assert float(item.estimated_price) == 17000
    assert item.quantity == 2


def test_sync_updated_plan_does_not_create_item(db):
    consumer.sync_planned_expense(
        db,
        _planned_event(),
    )

    assert _items(db) == []


def test_actual_expense_is_not_synced(db):
    consumer.sync_planned_expense(
        db,
        _planned_event(is_planned=0),
    )

    assert _items(db) == []

 
def test_non_purchase_plan_is_not_added(db, monkeypatch):
    event = _planned_event(entry_type="expense")

    result = consumer.add_purchase_to_shopping(db, event)

    assert result is True
    assert _items(db) == []


def test_purchased_item_is_not_changed(db, monkeypatch):
    item = _add_item(db, monkeypatch)

    item.is_purchased = True
    db.commit()

    consumer.sync_planned_expense(
        db,
        _planned_event(title="Інша назва"),
    )

    assert _items(db)[0].name == "Пральна машина"


def test_deleted_plan_removes_unpurchased_item(db, monkeypatch):
    _add_item(db, monkeypatch)

    consumer.remove_planned_expense(
        db,
        {"expense_id": 10, "family_id": 1},
    )

    assert _items(db) == []


def test_deleted_plan_keeps_purchase_history(db, monkeypatch):
    item = _add_item(db, monkeypatch)

    item.is_purchased = True
    db.commit()

    consumer.remove_planned_expense(
        db,
        {"expense_id": 10, "family_id": 1},
    )

    assert len(_items(db)) == 1


def test_family_deleted_clears_only_that_family(db, monkeypatch):
    _add_item(db, monkeypatch, 10, family_id=1)
    _add_item(db, monkeypatch, 11, family_id=2)

    consumer.delete_family_data(db, 1)

    assert [item.family_id for item in _items(db)] == [2]


def test_planned_item_is_visible_via_api(
    client,
    db,
    family_headers,
    monkeypatch,
):
    _add_item(db, monkeypatch)

    response = client.get("/items", headers=family_headers)

    assert response.status_code == 200
    assert response.json()[0]["name"] == "Пральна машина"