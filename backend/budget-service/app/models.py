
from datetime import datetime

from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    ForeignKey,
    DateTime,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.database import Base


class FamilyBudgetModel(Base):
    __tablename__ = "family_budgets"

    id = Column(Integer, primary_key=True, index=True)
    family_id = Column(Integer, index=True, nullable=False)
    total_planned_budget = Column(Float, default=0.0, nullable=False)
    currency = Column(String, default="UAH")
    start_date = Column(DateTime, nullable=True)
    end_date = Column(DateTime, nullable=True)
    updated_at = Column(
        DateTime,
        default=datetime.utcnow,
        onupdate=datetime.utcnow
    )

    expenses = relationship(
        "ExpenseModel",
        back_populates="budget",
        cascade="all, delete-orphan"
    )
    category_budgets = relationship(
        "BudgetCategoryModel",
        back_populates="budget",
        cascade="all, delete-orphan"
    )

class BudgetCategoryModel(Base):
    __tablename__ = "budget_categories"

    __table_args__ = (
        UniqueConstraint(
            "budget_id",
            "category",
            name="uq_budget_category"
        ),
    )

    id = Column(Integer, primary_key=True, index=True)

    budget_id = Column(
        Integer,
        ForeignKey("family_budgets.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    category = Column(String, nullable=False)

    planned_amount = Column(Float, nullable=False, default=0.0)

    budget = relationship(
        "FamilyBudgetModel",
        back_populates="category_budgets"
    )

class ExpenseModel(Base):
    __tablename__ = "expenses"

    id = Column(Integer, primary_key=True, index=True)

    budget_id = Column(
        Integer,
        ForeignKey("family_budgets.id"),
        nullable=False
    )

    user_id = Column(Integer, nullable=False)
    username = Column(String, nullable=True)
    user_email = Column(String, nullable=True)

    title = Column(String, nullable=False)
    amount = Column(Float, nullable=False)
    category = Column(String, default="Загальні")

    # expense — звичайна запланована витрата
    # purchase — запланована покупка товару
    entry_type = Column(
        String,
        default="expense",
        nullable=False
    )

    # Кількість товару (для звичайних витрат — 1)
    quantity = Column(
        Float,
        default=1.0,
        nullable=False
    )

    # Статус: 1 — заплановано, 0 — фактична витрата
    is_planned = Column(Integer, default=0)

    date = Column(DateTime, default=datetime.utcnow)

    # ID елемента у Shopping Service
    shopping_item_id = Column(
        Integer,
        nullable=True,
        unique=True,
        index=True
    )

    # ID здійсненої покупки з Shopping Service
    source_purchase_id = Column(
        Integer,
        nullable=True,
        unique=True,
        index=True
    )

    budget = relationship(
        "FamilyBudgetModel",
        back_populates="expenses"
    )

class ProcessedEventModel(Base):
    __tablename__ = "processed_events"

    event_id = Column(String, primary_key=True)
    event_type = Column(String, nullable=False)
    processed_at = Column(DateTime, default=datetime.utcnow, nullable=False)
