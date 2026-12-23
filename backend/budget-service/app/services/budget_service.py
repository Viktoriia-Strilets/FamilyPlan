
from collections import defaultdict
from datetime import timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app import models


BUDGET_CATEGORIES = [
    "Продукти",
    "Побутова хімія",
    "Дім",
    "Комунальні послуги",
    "Транспорт",
    "Здоров’я",
    "Освіта",
    "Розваги",
    "Одяг",
    "Техніка",
]

OTHER_CATEGORY = "Інше"


def normalize_dt(dt):
    if dt is None:
        return None

    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)

    return dt


def validate_budget_dates(start_date, end_date):
    start_new = normalize_dt(start_date)
    end_new = normalize_dt(end_date)

    if not start_new or not end_new:
        raise HTTPException(
            status_code=400,
            detail="Потрібно вказати початкову та кінцеву дату бюджету"
        )

    if start_new > end_new:
        raise HTTPException(
            status_code=400,
            detail="Початкова дата не може бути пізніше кінцевої"
        )

    return start_new, end_new


def check_budget_overlap(
    db: Session,
    family_id: int,
    start_new,
    end_new,
    exclude_budget_id=None
):
    query = db.query(models.FamilyBudgetModel).filter(
        models.FamilyBudgetModel.family_id == family_id
    )

    if exclude_budget_id is not None:
        query = query.filter(
            models.FamilyBudgetModel.id != exclude_budget_id
        )

    existing_budgets = query.all()

    for budget in existing_budgets:
        start_old = normalize_dt(budget.start_date)
        end_old = normalize_dt(budget.end_date)

        if start_old and end_old:
            if start_new <= end_old and end_new >= start_old:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"На цей період уже існує бюджет: "
                        f"{start_old:%Y-%m-%d} — "
                        f"{end_old:%Y-%m-%d}"
                    )
                )


def calculate_budget_summary(
    budget: models.FamilyBudgetModel,
    db: Session
):
    expenses = db.query(
        models.ExpenseModel
    ).filter(
        models.ExpenseModel.budget_id == budget.id
    ).order_by(
        models.ExpenseModel.date.desc()
    ).all()

    start = normalize_dt(budget.start_date)
    end = normalize_dt(budget.end_date)

    period_expenses = []

    for expense in expenses:
        expense_date = normalize_dt(expense.date)

        if start and end:
            if expense_date and start <= expense_date <= end:
                period_expenses.append(expense)
        else:
            period_expenses.append(expense)

    actual_expenses = [
        expense for expense in period_expenses
        if int(expense.is_planned) == 0
    ]

    planned_expenses = [
        expense for expense in period_expenses
        if int(expense.is_planned) == 1
    ]

    def expense_total_value(expense):
        """
        Повертає загальну суму операції.

        Для покупки amount — ціна за одиницю,
        тому враховуємо quantity.
        Для звичайної витрати amount — повна сума.
        """
        amount = float(expense.amount or 0)

        if expense.entry_type == "purchase":
            quantity = float(expense.quantity or 1)
            return amount * quantity

        return amount


    total_spent = sum(
        (expense_total_value(expense) for expense in actual_expenses),
        0
    )

    total_planned_expenses = sum(
        (expense_total_value(expense) for expense in planned_expenses),
        0
    )

    # Отримуємо встановлені користувачем ліміти категорій.
    category_limits = db.query(
        models.BudgetCategoryModel
    ).filter(
        models.BudgetCategoryModel.budget_id == budget.id
    ).all()

    limits_by_category = {
        item.category: item.planned_amount
        for item in category_limits
    }

    # Фактичні та заплановані витрати за категоріями.
    spent_by_category = defaultdict(float)
    planned_by_category = defaultdict(float)

    allowed_categories = set(BUDGET_CATEGORIES)

    for expense in period_expenses:
        category = expense.category

        # Старі або невідомі категорії враховуємо в "Інше".
        if category not in allowed_categories:
            category = OTHER_CATEGORY

        expense_value = expense_total_value(expense)

        if int(expense.is_planned) == 1:
            planned_by_category[category] += expense_value
        else:
            spent_by_category[category] += expense_value

    # Сума вручну встановлених лімітів.
    manually_allocated = sum(
        limits_by_category.values(),
        0
    )

    # Невикористаний розподіл автоматично переходить в "Інше".
    other_limit = (
        budget.total_planned_budget - manually_allocated
    )

    category_budgets = []

    for category in BUDGET_CATEGORIES + [OTHER_CATEGORY]:
        if category == OTHER_CATEGORY:
            planned_amount = other_limit
        else:
            planned_amount = limits_by_category.get(category, 0.0)

        spent = spent_by_category[category]
        planned_expenses_amount = planned_by_category[category]

        category_budgets.append({
            "category": category,
            "planned_amount": planned_amount,
            "spent": spent,
            "planned_expenses": planned_expenses_amount,
            "remaining_budget": (
                planned_amount
                - spent
                - planned_expenses_amount
            )
        })

    return {
        "id": budget.id,
        "family_id": budget.family_id,
        "total_planned_budget": budget.total_planned_budget,
        "total_spent": total_spent,
        "total_planned_expenses": total_planned_expenses,
        "remaining_budget": (
            budget.total_planned_budget
            - total_spent
            - total_planned_expenses
        ),
        "currency": budget.currency,
        "start_date": budget.start_date,
        "end_date": budget.end_date,
        "expenses": period_expenses,
        "category_budgets": category_budgets
    }
