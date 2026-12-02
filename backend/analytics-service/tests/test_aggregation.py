from app import models
from app.services import aggregation_service as agg


def _event(expense_id, amount, category="Продукти", date="2026-06-10T12:00:00",
           is_planned=0, family_id=1):
    return {
        "expense_id": expense_id,
        "family_id": family_id,
        "amount": amount,
        "category": category,
        "is_planned": is_planned,
        "date": date,
    }


def _stats(db, family_id=1, period="2026-06"):
    rows = db.query(models.CategoryStatisticsModel).filter_by(
        family_id=family_id, period=period
    ).all()
    return {row.category: row.total_amount for row in rows}


def test_upsert_builds_statistics_and_report(db):
    agg.upsert_expense(db, _event(1, 300))
    agg.upsert_expense(db, _event(2, 200, category="Розваги"))
    agg.upsert_expense(db, _event(3, 100))

    assert _stats(db) == {"Продукти": 400, "Розваги": 200}

    report = db.query(models.ExpenseReportModel).one()
    assert report.period == "2026-06"
    assert report.total_spent == 600
    assert "Продукти" in report.recommendations_text


def test_planned_expenses_are_not_counted(db):
    agg.upsert_expense(db, _event(1, 500, is_planned=1))

    assert _stats(db) == {}
    assert db.query(models.ExpenseReportModel).count() == 0


def test_repeated_event_is_idempotent(db):
    agg.upsert_expense(db, _event(1, 300))
    agg.upsert_expense(db, _event(1, 300))

    assert _stats(db) == {"Продукти": 300}


def test_completed_plan_starts_counting(db):
    agg.upsert_expense(db, _event(1, 500, is_planned=1))
    agg.upsert_expense(db, _event(1, 450, is_planned=0))

    assert _stats(db) == {"Продукти": 450}


def test_moving_expense_to_another_month_recomputes_both(db):
    agg.upsert_expense(db, _event(1, 300))
    agg.upsert_expense(db, _event(1, 300, date="2026-07-02T09:00:00"))

    assert _stats(db, period="2026-06") == {}
    assert _stats(db, period="2026-07") == {"Продукти": 300}


def test_delete_expense_updates_statistics(db):
    agg.upsert_expense(db, _event(1, 300))
    agg.upsert_expense(db, _event(2, 100))

    agg.delete_expense(db, {"expense_id": 1, "family_id": 1})

    assert _stats(db) == {"Продукти": 100}
    assert db.query(models.ExpenseReportModel).one().total_spent == 100

    agg.delete_expense(db, {"expense_id": 2, "family_id": 1})

    assert db.query(models.ExpenseReportModel).count() == 0


def test_delete_unknown_expense_is_ignored(db):
    agg.delete_expense(db, {"expense_id": 999, "family_id": 1})


def test_families_are_isolated_and_can_be_deleted(db):
    agg.upsert_expense(db, _event(1, 300, family_id=1))
    agg.upsert_expense(db, _event(2, 700, family_id=2))

    agg.delete_family_data(db, 1)

    assert _stats(db, family_id=1) == {}
    assert _stats(db, family_id=2) == {"Продукти": 700}


def test_events_feed_forecast_and_categories_api(client, db, auth_headers):
    agg.upsert_expense(db, _event(1, 3000, category="Продукти", date="2026-05-10T10:00:00"))
    agg.upsert_expense(db, _event(2, 4000, category="Продукти", date="2026-06-10T10:00:00"))

    categories = client.get("/analytics/categories/2026-06", headers=auth_headers())
    assert categories.json()[0]["total_amount"] == 4000

    forecast = client.get("/analytics/forecast", headers=auth_headers())
    assert forecast.status_code == 200
    assert forecast.json()["predicted_amount"] > 0

def test_updating_expense_amount_and_category_rebuilds_statistics(db):
    # Початкова витрата
    agg.upsert_expense(
        db,
        _event(1, 300, category="Продукти")
    )

    # Та сама витрата після редагування
    agg.upsert_expense(
        db,
        _event(1, 450, category="Розваги")
    )

    # Стара категорія більше не повинна містити цю витрату
    assert _stats(db) == {"Розваги": 450}

    report = db.query(models.ExpenseReportModel).filter_by(
        family_id=1,
        period="2026-06"
    ).one()

    assert report.total_spent == 450

    # Оновлення не повинно створювати другу витрату
    facts = db.query(models.ExpenseFactModel).filter_by(
        family_id=1,
        expense_id=1
    ).all()

    assert len(facts) == 1
    assert facts[0].amount == 450
    assert facts[0].category == "Розваги"


def test_updating_expense_amount_category_and_month_recomputes_both_periods(db):
    # Дві витрати в червні
    agg.upsert_expense(
        db,
        _event(1, 300, category="Продукти")
    )
    agg.upsert_expense(
        db,
        _event(2, 100, category="Побут")
    )

    # Перша витрата змінює суму, категорію та місяць
    agg.upsert_expense(
        db,
        _event(
            1,
            450,
            category="Транспорт",
            date="2026-07-02T09:00:00"
        )
    )

    # У червні залишається тільки друга витрата
    assert _stats(db, period="2026-06") == {"Побут": 100}

    # У липні має з'явитися оновлена витрата
    assert _stats(db, period="2026-07") == {"Транспорт": 450}

    june_report = db.query(models.ExpenseReportModel).filter_by(
        family_id=1,
        period="2026-06"
    ).one()

    july_report = db.query(models.ExpenseReportModel).filter_by(
        family_id=1,
        period="2026-07"
    ).one()

    assert june_report.total_spent == 100
    assert july_report.total_spent == 450

    # У базі все ще лише два факти витрат, без дублювання
    assert db.query(models.ExpenseFactModel).filter_by(
        family_id=1
    ).count() == 2
