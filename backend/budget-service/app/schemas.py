
from datetime import datetime
from typing import List, Optional, Literal

from pydantic import BaseModel, ConfigDict, Field


class BudgetCreateUpdate(BaseModel):
    total_planned_budget: float = Field(gt=0)
    currency: Optional[str] = "UAH"
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None


class ExpenseCreate(BaseModel):
    title: str = Field(min_length=1)
    amount: float = Field(gt=0)
    category: Optional[str] = "Загальні"

    # expense — звичайна витрата
    # purchase — запланована покупка товару
    entry_type: Literal["expense", "purchase"] = "expense"

    # Кількість товару
    quantity: float = Field(default=1.0, gt=0)

    is_planned: int = Field(default=0, ge=0, le=1)
    date: Optional[datetime] = None


class ExpenseResponse(ExpenseCreate):
    id: int
    budget_id: int
    user_id: int
    username: Optional[str] = None

    # Зв'язок із Shopping Service
    shopping_item_id: Optional[int] = None

    # ID здійсненої покупки
    source_purchase_id: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


# Категорія та встановлений для неї ліміт
class CategoryBudgetInput(BaseModel):
    category: str
    planned_amount: float = Field(ge=0)


# Запит на оновлення лімітів категорій
class CategoryBudgetUpdate(BaseModel):
    categories: List[CategoryBudgetInput]


# Інформація про витрати в категорії
class CategoryBudgetSummary(BaseModel):
    category: str
    planned_amount: float
    spent: float
    planned_expenses: float
    remaining_budget: float


class BudgetSummaryResponse(BaseModel):
    id: int
    family_id: int

    total_planned_budget: float
    total_spent: float
    total_planned_expenses: float
    remaining_budget: float

    currency: str

    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None

    expenses: List[ExpenseResponse]

    # Ліміти та фактичні витрати за категоріями
    category_budgets: List[CategoryBudgetSummary] = Field(
        default_factory=list
    )

    model_config = ConfigDict(from_attributes=True)
