"""Побудова статистики та звітів із подій витрат."""

from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm import Session

from app import models


def _period_of(iso_date: str | None) -> str:
    """Отримує місяць витрати у форматі YYYY-MM."""
    if not iso_date:
        return datetime.utcnow().strftime("%Y-%m")

    return datetime.fromisoformat(
        iso_date.replace("Z", "+00:00")
    ).strftime("%Y-%m")


def recompute_period(db: Session, family_id: int, period: str) -> None:
    """Перераховує статистику категорій і звіт сім'ї за місяць.

    Враховуються лише фактичні витрати (is_planned = 0).
    """
    facts = models.ExpenseFactModel

    rows = (
        db.query(
            facts.category,
            func.sum(facts.amount),
        )
        .filter(
            facts.family_id == family_id,
            facts.period == period,
            facts.is_planned == 0,
        )
        .group_by(facts.category)
        .all()
    )

    # Повністю перебудовуємо статистику за відповідний місяць.
    db.query(models.CategoryStatisticsModel).filter_by(
        family_id=family_id,
        period=period,
    ).delete(synchronize_session=False)

    for category, total in rows:
        db.add(
            models.CategoryStatisticsModel(
                family_id=family_id,
                category=category,
                total_amount=float(total),
                period=period,
            )
        )

    report = (
        db.query(models.ExpenseReportModel)
        .filter_by(
            family_id=family_id,
            period=period,
        )
        .first()
    )

    if not rows:
        if report is not None:
            db.delete(report)
    else:
        total_spent = float(sum(total for _, total in rows))

        top_category, top_total = max(
            rows,
            key=lambda row: row[1],
        )

        recommendations_text = (
            f"Найбільше витрачено на «{top_category}»: "
            f"{round(float(top_total) / total_spent * 100, 1)}% "
            f"від усіх витрат місяця."
        )

        if report is None:
            report = models.ExpenseReportModel(
                family_id=family_id,
                period=period,
            )
            db.add(report)

        report.total_spent = total_spent
        report.recommendations_text = recommendations_text

    db.commit()


def upsert_expense(db: Session, payload: dict) -> None:
    """Створює або оновлює факт витрати.

    Повторне отримання тієї самої витрати не збільшує суму повторно.
    """
    expense_id = int(payload["expense_id"])
    family_id = int(payload["family_id"])

    fact = (
        db.query(models.ExpenseFactModel)
        .filter_by(
            expense_id=expense_id,
            family_id=family_id,
        )
        .first()
    )

    old_period = fact.period if fact else None

    if fact is None:
        fact = models.ExpenseFactModel(
            expense_id=expense_id,
            family_id=family_id,
        )
        db.add(fact)

    fact.category = (payload.get("category") or "Загальні").strip()
    fact.amount = float(payload["amount"])
    fact.is_planned = int(payload.get("is_planned") or 0)
    fact.period = _period_of(payload.get("date"))

    db.commit()

    # Перераховуємо новий період.
    recompute_period(db, family_id, fact.period)

    # Якщо витрата перейшла в інший місяць,
    # оновлюємо також попередній місяць.
    if old_period and old_period != fact.period:
        recompute_period(db, family_id, old_period)


def delete_expense(db: Session, payload: dict) -> None:
    """Видаляє факт витрати та перераховує відповідний період."""
    expense_id = int(payload["expense_id"])
    family_id = int(payload["family_id"])

    fact = (
        db.query(models.ExpenseFactModel)
        .filter_by(
            expense_id=expense_id,
            family_id=family_id,
        )
        .first()
    )

    if fact is None:
        return

    period = fact.period

    db.delete(fact)
    db.commit()

    recompute_period(db, family_id, period)


def delete_family_data(db: Session, family_id: int) -> None:
    """Видаляє всі аналітичні дані сім'ї."""
    for model in (
        models.ExpenseFactModel,
        models.CategoryStatisticsModel,
        models.ExpenseReportModel,
    ):
        db.query(model).filter(
            model.family_id == family_id
        ).delete(synchronize_session=False)

    db.commit() 