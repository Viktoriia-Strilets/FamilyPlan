
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.auth import get_current_user
from app.database import get_db
from app.dependencies import check_family_head
from app.messaging import publisher
from app.services.budget_service import (
    normalize_dt,
    validate_budget_dates,
    check_budget_overlap,
    calculate_budget_summary,
    BUDGET_CATEGORIES,
)


router = APIRouter(
    prefix="/budgets",
    tags=["Budgets"]
)


@router.post("", response_model=schemas.BudgetSummaryResponse)
def create_budget(
    data: schemas.BudgetCreateUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    check_family_head(current_user)

    if data.total_planned_budget is None or data.total_planned_budget <= 0:
        raise HTTPException(
            status_code=400,
            detail="Сума бюджету повинна бути більшою за нуль"
        )

    start_new, end_new = validate_budget_dates(
        data.start_date,
        data.end_date
    )

    check_budget_overlap(
        db,
        current_user.family_id,
        start_new,
        end_new
    )

    new_budget = models.FamilyBudgetModel(
        family_id=current_user.family_id,
        total_planned_budget=data.total_planned_budget,
        currency=data.currency or "UAH",
        start_date=start_new,
        end_date=end_new
    )

    try:
        db.add(new_budget)
        db.commit()
        db.refresh(new_budget)

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Не вдалося створити бюджет"
        )

    return calculate_budget_summary(new_budget, db)


@router.get("", response_model=List[schemas.BudgetSummaryResponse])
def get_family_budgets(
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    if not current_user.family_id:
        raise HTTPException(
            status_code=400,
            detail="Користувач не належить до родини"
        )

    budgets = db.query(
        models.FamilyBudgetModel
    ).filter(
        models.FamilyBudgetModel.family_id == current_user.family_id
    ).order_by(
        models.FamilyBudgetModel.start_date.asc()
    ).all()

    return [
        calculate_budget_summary(budget, db)
        for budget in budgets
    ]

@router.put("/{budget_id}", response_model=schemas.BudgetSummaryResponse)
def update_specific_budget(
    budget_id: int,
    data: schemas.BudgetCreateUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    check_family_head(current_user)

    budget = db.query(
        models.FamilyBudgetModel
    ).filter(
        models.FamilyBudgetModel.id == budget_id,
        models.FamilyBudgetModel.family_id == current_user.family_id
    ).first()

    if not budget:
        raise HTTPException(
            status_code=404,
            detail="Бюджет не знайдено"
        )

    if data.total_planned_budget is None or data.total_planned_budget <= 0:
        raise HTTPException(
            status_code=400,
            detail="Сума бюджету повинна бути більшою за нуль"
        )

    start_new, end_new = validate_budget_dates(
        data.start_date,
        data.end_date
    )

    check_budget_overlap(
        db,
        current_user.family_id,
        start_new,
        end_new,
        exclude_budget_id=budget_id
    )

    allocated_amount = db.query(
        models.BudgetCategoryModel
    ).filter(
        models.BudgetCategoryModel.budget_id == budget_id
    ).with_entities(
        models.BudgetCategoryModel.planned_amount
    ).all()

    total_allocated = sum(
        (amount[0] for amount in allocated_amount),
        0
    )

    if total_allocated > data.total_planned_budget + 0.000001:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Новий бюджет ({data.total_planned_budget}) "
                f"менший за суму встановлених лімітів категорій "
                f"({total_allocated}). Спочатку зменште ліміти категорій."
            )
        )

    budget.total_planned_budget = data.total_planned_budget
    budget.currency = data.currency or budget.currency or "UAH"
    budget.start_date = start_new
    budget.end_date = end_new

    try:
        db.commit()
        db.refresh(budget)

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Не вдалося оновити бюджет"
        )

    return calculate_budget_summary(budget, db)


@router.put(
    "/{budget_id}/categories",
    response_model=schemas.BudgetSummaryResponse
)
def update_budget_categories(
    budget_id: int,
    data: schemas.CategoryBudgetUpdate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    check_family_head(current_user)

    budget = db.query(
        models.FamilyBudgetModel
    ).filter(
        models.FamilyBudgetModel.id == budget_id,
        models.FamilyBudgetModel.family_id == current_user.family_id
    ).first()

    if not budget:
        raise HTTPException(
            status_code=404,
            detail="Бюджет не знайдено"
        )

    categories = data.categories

    # Перевірка допустимих категорій.
    seen_categories = set()

    for item in categories:
        category = item.category.strip()

        if category == "Інше":
            raise HTTPException(
                status_code=400,
                detail=(
                    "Категорія 'Інше' формується автоматично "
                    "і не може мати ручний ліміт."
                )
            )

        if category not in BUDGET_CATEGORIES:
            raise HTTPException(
                status_code=400,
                detail=f"Невідома категорія: {category}"
            )

        if category in seen_categories:
            raise HTTPException(
                status_code=400,
                detail=f"Категорія '{category}' вказана декілька разів"
            )

        seen_categories.add(category)

    # Перевірка загальної суми лімітів.
    total_allocated = sum(
        (item.planned_amount for item in categories),
        0
    )

    if total_allocated > budget.total_planned_budget + 0.000001:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Сума лімітів категорій ({total_allocated}) "
                f"перевищує загальний бюджет "
                f"({budget.total_planned_budget})."
            )
        )

    try:
        # Замінюємо попередній розподіл новим.
        db.query(
            models.BudgetCategoryModel
        ).filter(
            models.BudgetCategoryModel.budget_id == budget_id
        ).delete(synchronize_session=False)

        for item in categories:
            if item.planned_amount > 0:
                db.add(
                    models.BudgetCategoryModel(
                        budget_id=budget_id,
                        category=item.category,
                        planned_amount=item.planned_amount
                    )
                )

        db.commit()
        db.refresh(budget)

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Не вдалося оновити ліміти категорій"
        )

    return calculate_budget_summary(budget, db)


@router.delete("/{budget_id}")
def delete_budget(
    budget_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    check_family_head(current_user)

    budget = db.query(
        models.FamilyBudgetModel
    ).filter(
        models.FamilyBudgetModel.id == budget_id,
        models.FamilyBudgetModel.family_id == current_user.family_id
    ).first()

    if not budget:
        raise HTTPException(
            status_code=404,
            detail="Бюджет не знайдено"
        )

    has_shopping_purchases = db.query(
        models.ExpenseModel
    ).filter(
        models.ExpenseModel.budget_id == budget_id,
        models.ExpenseModel.source_purchase_id.isnot(None)
    ).first()

    if has_shopping_purchases:
        raise HTTPException(
            status_code=409,
            detail=(
                "Неможливо видалити бюджетний період, "
                "оскільки він містить покупки зі списку Shopping."
            )
        )

    expenses = db.query(models.ExpenseModel).filter(
        models.ExpenseModel.budget_id == budget_id
    ).all()

    deleted_plans = []
    deleted_expenses = []

    for row in expenses:
        payload = {
            "expense_id": row.id,
            "family_id": current_user.family_id,
        }

        if int(row.is_planned or 0) == 1:
            payload.update({
                "user_id": row.user_id,
                "username": row.username,
                "email": row.user_email,
                "title": row.title,
                "amount": float(row.amount),
                "category": row.category or "Загальні",
                "date": row.date.isoformat() if row.date else None,
            })
            deleted_plans.append(payload)
        else:
            deleted_expenses.append(payload)

    try:
        db.query(models.ExpenseModel).filter(
            models.ExpenseModel.budget_id == budget_id
        ).delete(synchronize_session=False)

        db.delete(budget)
        db.commit()

        for payload in deleted_plans:
            publisher.publish_event(
                "budget.plan.deleted",
                payload,
            )

        for payload in deleted_expenses:
            publisher.publish_event(
                "budget.expense.deleted",
                payload,
            )

        return {
            "message": (
                "Бюджет та всі пов'язані витрати й плани "
                "успішно видалено"
            )
        }

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Помилка під час видалення бюджету"
        )



@router.put(
    "/expenses/{expense_id}",
    response_model=schemas.ExpenseResponse
)
def update_expense_or_plan(
    expense_id: int,
    data: schemas.ExpenseCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    if not current_user.family_id:
        raise HTTPException(
            status_code=400,
            detail="Користувач не належить до родини"
        )

    expense = db.query(models.ExpenseModel).join(
        models.FamilyBudgetModel,
        models.ExpenseModel.budget_id == models.FamilyBudgetModel.id
    ).filter(
        models.ExpenseModel.id == expense_id,
        models.FamilyBudgetModel.family_id == current_user.family_id
    ).first()

    if not expense:
        raise HTTPException(
            status_code=404,
            detail="Витрату не знайдено"
        )

    # Автоматичні фактичні витрати редагуються через Shopping.
    if expense.source_purchase_id is not None or int(expense.is_planned) == 0:
        raise HTTPException(
            status_code=409,
            detail=(
                "Фактичну витрату не можна редагувати окремо. "
                "Змініть відповідну покупку у списку Shopping."
            )
        )

    expense_date = normalize_dt(data.date or expense.date)

    if expense_date is None:
        raise HTTPException(
            status_code=400,
            detail="Потрібно вказати дату витрати"
        )

    matching_budget = db.query(
        models.FamilyBudgetModel
    ).filter(
        models.FamilyBudgetModel.family_id == current_user.family_id,
        models.FamilyBudgetModel.start_date <= expense_date,
        models.FamilyBudgetModel.end_date >= expense_date
    ).first()

    if not matching_budget:
        raise HTTPException(
            status_code=400,
            detail="На вибрану дату немає бюджетного періоду цієї родини"
        )

    expense.budget_id = matching_budget.id
    if data.entry_type == "purchase":
        quantity = float(data.quantity or 1)
        if quantity <= 0 or not quantity.is_integer():
            raise HTTPException(
                status_code=400,
                detail="Кількість товару повинна бути додатним цілим числом"
            )
    else:
        quantity = 1.0

    expense.title = data.title.strip()
    expense.amount = data.amount
    expense.category = data.category or "Загальні"
    expense.date = expense_date
    expense.entry_type = data.entry_type
    expense.quantity = quantity

    # Запис залишається запланованим.
    expense.is_planned = 1

    try:
        db.commit()
        db.refresh(expense)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Не вдалося оновити заплановану витрату"
        )

    publisher.publish_budget_plan(
        "budget.plan.updated",
        expense,
        current_user.family_id,
    )
    return expense