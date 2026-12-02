import json
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.messaging import consumer
from app import models

def test_expense_event_updates_category_statistics_once(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)
    monkeypatch.setattr(consumer, "SessionLocal", TestingSession)

    event = {
        "event_id": "event-001",
        "event_type": "budget.expense.created",
        "occurred_at": "2026-12-01T10:00:00Z",
        "data": {
            "expense_id": 10,
            "family_id": 7,
            "title": "Groceries",
            "category": "Food",
            "amount": 125.50,
            "date": "2026-12-01T10:00:00",
        },
    }
    body = json.dumps(event).encode("utf-8")

    assert consumer.process_event_message(body) is True
    assert consumer.process_event_message(body) is True

    db = TestingSession()
    try:
        rows = db.query(consumer.CategoryStatisticsModel).all()
        assert len(rows) == 1
        assert rows[0].family_id == 7
        assert rows[0].category == "Food"
        assert rows[0].period == "2026-12"
        assert rows[0].total_amount == 125.50
        assert db.query(consumer.ProcessedEventModel).count() == 1
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
        engine.dispose()


def test_consumer_rejects_invalid_message():
    assert consumer.process_event_message(b"not-json") is False


def test_expense_updated_event_rebuilds_statistics_without_duplicates(monkeypatch):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)
    monkeypatch.setattr(consumer, "SessionLocal", TestingSession)

    created_event = {
        "event_id": "event-created-001",
        "event_type": "budget.expense.created",
        "occurred_at": "2026-12-01T10:00:00Z",
        "data": {
            "expense_id": 10,
            "family_id": 7,
            "title": "Groceries",
            "category": "Food",
            "amount": 125.50,
            "date": "2026-12-01T10:00:00",
        },
    }

    updated_event = {
        "event_id": "event-updated-001",
        "event_type": "budget.expense.updated",
        "occurred_at": "2026-12-02T10:00:00Z",
        "data": {
            "expense_id": 10,
            "family_id": 7,
            "title": "Groceries",
            "category": "Household",
            "amount": 175.00,
            "date": "2026-12-02T10:00:00",
        },
    }

    try:
        assert consumer.process_event_message(
            json.dumps(created_event).encode("utf-8")
        ) is True

        assert consumer.process_event_message(
            json.dumps(updated_event).encode("utf-8")
        ) is True

        # Повтор тієї самої події оновлення не повинен змінити результат
        assert consumer.process_event_message(
            json.dumps(updated_event).encode("utf-8")
        ) is True

        db = TestingSession()
        try:
            rows = db.query(consumer.CategoryStatisticsModel).all()

            assert len(rows) == 1
            assert rows[0].family_id == 7
            assert rows[0].category == "Household"
            assert rows[0].period == "2026-12"
            assert rows[0].total_amount == 175.00

            facts = db.query(models.ExpenseFactModel).filter_by(
                family_id=7,
                expense_id=10
            ).all()

            assert len(facts) == 1
            assert facts[0].amount == 175.00
            assert facts[0].category == "Household"

            assert db.query(consumer.ProcessedEventModel).count() == 2
        finally:
            db.close()
    finally:
        Base.metadata.drop_all(bind=engine)
        engine.dispose()