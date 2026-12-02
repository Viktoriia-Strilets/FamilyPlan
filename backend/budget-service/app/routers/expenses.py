import os
import httpx

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app import models, schemas
from app.auth import get_current_user
from app.database import get_db
from app.services.budget_service import normalize_dt
from app.messaging import publisher

router = APIRouter(
    prefix="/budgets/expenses",
    tags=["Expenses"]
)

@router.post("", response_model=schemas.ExpenseResponse)
def add_expense_or_plan(
    data: schemas.ExpenseCreate,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    if not current_user.family_id:
        raise HTTPException(
            status_code=400,
            detail="Користувач не належить до жодної родини"
        )

    if data.amount is None or data.amount <= 0:
        raise HTTPException(
            status_code=400,
            detail="Сума витрати повинна бути більшою за нуль"
        )

    if data.entry_type == "purchase" and data.is_planned != 1:
        raise HTTPException(
            status_code=400,
            detail="Запланована покупка повинна мати статус плану"
        )

    expense_date = normalize_dt(data.date or datetime.utcnow())

    budgets = db.query(
        models.FamilyBudgetModel
    ).filter(
        models.FamilyBudgetModel.family_id == current_user.family_id
    ).all()

    selected_budget = None

    for budget in budgets:
        start = normalize_dt(budget.start_date)
        end = normalize_dt(budget.end_date)

        if start and end and start <= expense_date <= end:
            selected_budget = budget
            break

    if not selected_budget:
        raise HTTPException(
            status_code=400,
            detail="Для цієї дати не знайдено бюджетного періоду"
        )

    expense = models.ExpenseModel(
        budget_id=selected_budget.id,
        user_id=current_user.id,
        username=current_user.username,
        user_email=current_user.email,
        title=data.title.strip(),
        amount=data.amount,
        category=(data.category or "Загальні").strip(),
        entry_type=data.entry_type,
        quantity=data.quantity,
        is_planned=data.is_planned,
        date=expense_date
    )

    try:
        db.add(expense)
        db.commit()
        db.refresh(expense)

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Не вдалося додати витрату або план"
        )

    if int(expense.is_planned or 0) == 1:
        publisher.publish_budget_plan(
            "budget.plan.created",
            expense,
            current_user.family_id,
        )
    else:
        publisher.publish_expense_created(
            expense,
            current_user.family_id,
        )
    return expense


@router.delete("/{expense_id}")
def delete_expense_or_plan(
    expense_id: int,
    db: Session = Depends(get_db),
    current_user = Depends(get_current_user)
):
    if not current_user.family_id:
        raise HTTPException(
            status_code=400,
            detail="Користувач не належить до жодної родини"
        )

    expense = db.query(
        models.ExpenseModel
    ).join(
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

    if expense.source_purchase_id is not None:
        raise HTTPException(
            status_code=409,
            detail=(
                "Цю витрату створено автоматично зі списку покупок. "
                "Змініть або видаліть відповідну покупку."
            )
        )
    was_planned = int(expense.is_planned or 0) == 1
    deleted_plan = {
        "expense_id": expense.id,
        "family_id": current_user.family_id,
        "user_id": expense.user_id,
        "username": expense.username,
        "email": expense.user_email,
        "title": expense.title,
        "amount": float(expense.amount),
        "category": expense.category or "Загальні",
        "date": expense.date.isoformat() if expense.date else None,
        "entry_type": expense.entry_type or "expense",
        "quantity": float(expense.quantity or 1),
        "shopping_item_id": expense.shopping_item_id,
    } if was_planned else None
    try:
        db.delete(expense)
        db.commit()

        if was_planned:
            publisher.publish_event(
                "budget.plan.deleted",
                deleted_plan,
            )
        else:
            publisher.publish_event(
                "budget.expense.deleted",
                {
                    "expense_id": expense_id,
                    "family_id": current_user.family_id,
                },
            )

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Не вдалося видалити витрату або план"
        )

    return {
        "message": "Витрату або план успішно видалено"
    }

@router.post("/{expense_id}/add-to-shopping")
async def add_planned_purchase_to_shopping(
    expense_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user)
):
    if not current_user.family_id:
        raise HTTPException(
            status_code=400,
            detail="Користувач не належить до жодної родини"
        )

    expense = (
        db.query(models.ExpenseModel)
        .join(
            models.FamilyBudgetModel,
            models.ExpenseModel.budget_id
            == models.FamilyBudgetModel.id
        )
        .filter(
            models.ExpenseModel.id == expense_id,
            models.FamilyBudgetModel.family_id
            == current_user.family_id
        )
        .first()
    )

    if not expense:
        raise HTTPException(
            status_code=404,
            detail="Бюджетний план не знайдено"
        )

    if int(expense.is_planned or 0) != 1:
        raise HTTPException(
            status_code=400,
            detail="До списку покупок можна додати лише заплановану покупку"
        )

    if expense.entry_type != "purchase":
        raise HTTPException(
            status_code=400,
            detail="Цей план не є покупкою товару"
        )

    if expense.shopping_item_id is not None:
        return {
            "message": "Цю покупку вже додано до списку",
            "shopping_item_id": expense.shopping_item_id,
            "expense": expense,
        }

    quantity = float(expense.quantity or 1)

    if quantity <= 0 or not quantity.is_integer():
        raise HTTPException(
            status_code=400,
            detail="Кількість товару повинна бути додатним цілим числом"
        )

    internal_api_key = os.getenv("INTERNAL_API_KEY")
    shopping_service_url = os.getenv(
        "SHOPPING_SERVICE_URL",
        "http://shopping-service:8000"
    )

    if not internal_api_key:
        raise HTTPException(
            status_code=500,
            detail="Не налаштовано внутрішній API-ключ"
        )

    payload = {
        "expense_id": expense.id,
        "family_id": current_user.family_id,
        "user_id": expense.user_id,
        "username": expense.username,
        "email": expense.user_email,
        "title": expense.title,
        "quantity": int(quantity),
        "amount": float(expense.amount),
        "category": expense.category or "Загальні",
        "planned_date": (
            expense.date.isoformat()
            if expense.date else None
        ),
    }

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{shopping_service_url}/internal/items/from-budget",
                json=payload,
                headers={
                    "X-Internal-Api-Key": internal_api_key
                }
            )

        if response.status_code >= 400:
            raise HTTPException(
                status_code=502,
                detail="Shopping Service не зміг додати товар до списку"
            )

        result = response.json()
        shopping_item_id = result.get("id")

        if not shopping_item_id:
            raise HTTPException(
                status_code=502,
                detail="Shopping Service повернув некоректну відповідь"
            )

    except httpx.RequestError:
        raise HTTPException(
            status_code=503,
            detail="Shopping Service тимчасово недоступний"
        )

    expense.shopping_item_id = shopping_item_id

    try:
        db.commit()
        db.refresh(expense)
    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail=(
                "Товар створено у Shopping, "
                "але не вдалося зберегти зв'язок із бюджетним планом. "
                "Повторний запит не повинен створити дублікат."
            )
        )

    return {
        "message": "Покупку успішно додано до списку покупок",
        "shopping_item_id": shopping_item_id,
        "expense": expense,
    }